/*
 * fm_mrc_lut.h -- reference FM discriminator kernel for the Sparrow2 AP Cortex-M7 (proposal, not yet on hardware).
 *
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Written for shramko-analog-fpv-link (sdr-transport-mcu-dsp lane, 2026-12-08). Clean-room; ideas credited below.
 *
 * What it does, per ring step (two packed int16 words a = Ia | Qa<<16, b = Ib | Qb<<16):
 *   z   = a1*conj(a0) + b1*conj(b0)            post-detection MRC, 4 DSP instructions on ARMv7E-M:
 *         dot   = SMLAD (b0, b1, SMUAD (a0, a1))   = Re z
 *         cross = SMLSDX(b0, b1, SMUSDX(a0, a1))   = Im z
 *   out = LUT[cross>>sh][dot>>sh]               four-quadrant atan2 by one table load, no division:
 *         sh = max(0, msb(|dot| | |cross|) - 5) so both components land in [-64, 63] (CLZ, 1 instruction)
 *         LUT is 128 x 128 int8 = 16 KiB, 127 codes == pi rad (same contract as fm_s8_ap.h / FM-S8).
 *
 * Ideas and where they come from (no code copied):
 *   - Arctangent-then-differentiate / atan2 of the conjugate product as the best feed-forward FM demodulator:
 *     Rice, Padilla, Nelson, "On FM demodulators in software defined radios using FPGAs", MILCOM 2009.
 *   - Direct 2-D table lookup indexed by quantized I/Q instead of atan arithmetic: mutability/dump978
 *     (iqphase[65536] in dump978.c, GPL-2.0-or-later); magnitude tables in dump1090 work the same way.
 *   - Polynomial / octant atan2 alternatives measured against: CMSIS-DSP arm_atan2_q15 (Apache-2.0),
 *     rtl_fm polar_disc_fast / polar_disc_lut (GPL-2.0-or-later), GNU Radio fast_atan2f (GPL-3.0-or-later).
 *   - SMUAD / SMUSDX semantics: Arm ACLE (__smuad, __smusdx, __smlad, __smlsdx).
 *
 * Input range: the RXDFE gives 12-bit values in int16 (|x| <= 2048). The four products then sum to < 2^25,
 * so SMUAD/SMLAD cannot overflow. Do not feed full-scale 16-bit data without a pre-shift.
 */
#ifndef FM_MRC_LUT_H
#define FM_MRC_LUT_H

#include <stdint.h>

#ifndef FMK_LUT_BITS
#define FMK_LUT_BITS 7u                       /* signed component bits after normalisation: 7 -> 16 KiB, 8 -> 64 KiB */
#endif
#define FMK_LUT_SIDE (1u << FMK_LUT_BITS)
#define FMK_LUT_HALF (FMK_LUT_SIDE >> 1)
#define FMK_LUT_MASK (FMK_LUT_SIDE - 1u)
#define FMK_LUT_SIZE (FMK_LUT_SIDE * FMK_LUT_SIDE)

/* ---------- DSP primitives: ACLE on the M7, plain C elsewhere (host tests) ---------- */
#if defined(__ARM_FEATURE_DSP) && defined(__ARM_ACLE)
#include <arm_acle.h>
#define FMK_SMUAD(a, b)        __smuad((int16x2_t)(a), (int16x2_t)(b))
#define FMK_SMLAD(a, b, acc)   __smlad((int16x2_t)(a), (int16x2_t)(b), (acc))
#define FMK_SMUSDX(a, b)       __smusdx((int16x2_t)(a), (int16x2_t)(b))
#define FMK_SMLSDX(a, b, acc)  __smlsdx((int16x2_t)(a), (int16x2_t)(b), (acc))
#define FMK_CLZ(x)             __clz(x)
#else
static inline int32_t fmk_lo(uint32_t w) { return (int32_t)(int16_t)(w & 0xffffu); }
static inline int32_t fmk_hi(uint32_t w) { return (int32_t)(int16_t)(w >> 16); }
/* SMUAD:  a.lo*b.lo + a.hi*b.hi                       (Re of b*conj(a) when a=prev, b=cur) */
static inline int32_t FMK_SMUAD(uint32_t a, uint32_t b) { return fmk_lo(a) * fmk_lo(b) + fmk_hi(a) * fmk_hi(b); }
static inline int32_t FMK_SMLAD(uint32_t a, uint32_t b, int32_t acc) { return acc + FMK_SMUAD(a, b); }
/* SMUSDX: a.lo*b.hi - a.hi*b.lo                       (Im of b*conj(a) when a=prev, b=cur) */
static inline int32_t FMK_SMUSDX(uint32_t a, uint32_t b) { return fmk_lo(a) * fmk_hi(b) - fmk_hi(a) * fmk_lo(b); }
static inline int32_t FMK_SMLSDX(uint32_t a, uint32_t b, int32_t acc) { return acc + FMK_SMUSDX(a, b); }
#if defined(_MSC_VER)
#include <intrin.h>
static inline uint32_t FMK_CLZ(uint32_t x) { unsigned long i; if (!_BitScanReverse(&i, x)) return 32u; return 31u - (uint32_t)i; }
#else
static inline uint32_t FMK_CLZ(uint32_t x) { return x ? (uint32_t)__builtin_clz(x) : 32u; }
#endif
#endif

/* ---------- table: int8 phase of (dot, cross), index = (cross_n & mask) << bits | (dot_n & mask) ---------- */

/* atan(2^-i) in units where 32768 == pi.  Integer CORDIC so the table can be built on the M7 (no libm). */
static const int32_t fmk_cordic_tab[15] = { 8192, 4836, 2555, 1297, 651, 326, 163, 81, 41, 20, 10, 5, 3, 1, 1 };

/* Angle of (x + jy) in units where 32768 == pi; result in [-32768, 32768]. */
static inline int32_t fmk_cordic_angle(int32_t y, int32_t x)
{
    int32_t ang = 0, t;
    if (x == 0 && y == 0) return 0;
    if (x < 0) {                         /* rotate into the right half-plane */
        if (y >= 0) { ang = 16384;  t = x; x = y;  y = -t; }
        else        { ang = -16384; t = x; x = -y; y = t;  }
    }
    x <<= 16; y <<= 16;                  /* |x|,|y| <= 128 -> < 2^24 after gain 1.65, fits int32 */
    for (uint32_t i = 0; i < 15u; i++) {
        int32_t xs = x >> i, ys = y >> i;
        if (y > 0) { x += ys; y -= xs; ang += fmk_cordic_tab[i]; }
        else       { x -= ys; y += xs; ang -= fmk_cordic_tab[i]; }
    }
    return ang;
}

/*
 * Fill the table (16 KiB for 7 bits; place it in DTCM/ITCM or the fastest RAM the AP has). Done once.
 * full_scale: the phase step that maps to code 127, in units where 32768 == pi. 32768 keeps the FM-S8 contract
 * (127 == pi). A smaller value (e.g. 16689 == 1.6 rad) gives finer luma steps; larger steps (FM clicks) saturate.
 */
static inline void fmk_lut_build(int8_t *lut, int32_t full_scale)
{
    for (int32_t ci = 0; ci < (int32_t)FMK_LUT_SIDE; ci++) {
        int32_t c = (ci >= (int32_t)FMK_LUT_HALF) ? ci - (int32_t)FMK_LUT_SIDE : ci;   /* signed cross */
        for (int32_t di = 0; di < (int32_t)FMK_LUT_SIDE; di++) {
            int32_t d = (di >= (int32_t)FMK_LUT_HALF) ? di - (int32_t)FMK_LUT_SIDE : di; /* signed dot */
            int32_t a = fmk_cordic_angle(c, d);          /* 32768 == pi */
            int32_t h = full_scale / 2;
            int32_t code = (a * 127 + (a >= 0 ? h : -h)) / full_scale;
            if (code > 127) code = 127;
            if (code < -127) code = -127;
            lut[((uint32_t)ci << FMK_LUT_BITS) | (uint32_t)di] = (int8_t)code;
        }
    }
}

/* Normalise (dot, cross) with one CLZ and look the angle up. ~12 Thumb-2 instructions, no division. */
static inline int8_t fmk_angle(int32_t dot, int32_t cross, const int8_t *lut)
{
    uint32_t m = (uint32_t)(dot ^ (dot >> 31)) | (uint32_t)(cross ^ (cross >> 31)); /* EOR ..., ASR #31 */
    int32_t sh = (int32_t)(33u - FMK_LUT_BITS) - (int32_t)FMK_CLZ(m | 1u);  /* msb - (bits - 2) */
    sh &= ~(sh >> 31);                                  /* max(0, sh): BIC sh, sh, sh, ASR #31 */
    uint32_t idx = (((uint32_t)(cross >> sh) & FMK_LUT_MASK) << FMK_LUT_BITS) | ((uint32_t)(dot >> sh) & FMK_LUT_MASK);
    return lut[idx];
}

/*
 * Folded table (lane B speed round, 2026-12-09): the 16 KiB table above folds exactly by quadrant symmetry.
 * With c = cross >> sh, d = dot >> sh in [-64, 63] and u = Q(|c|, |d|):
 *   T(c, d) = u (c >= 0, d >= 0), 127 - u (c >= 0, d < 0), -u (c < 0, d >= 0), u - 127 (c < 0, d < 0)
 *   Q(0, *) = 0 (angle 0 or pi), Q(|c| >= 1, 0) = 64 (+-pi/2).
 * fmk_fold_tab holds Q(|c|, |d|) for |c|, |d| in [1, 64] (|64| only from c or d == -64): 64 x 64 = 4096 bytes,
 * const, so it links into .rodata in ITCM (zero wait, no run-time build). Generated by stream/ap_fold_gen.c from
 * fmk_lut_build(.., 32768) into stream/fm_lut_fold.h; host test T6 checks every 7-bit (dot, cross) pair, the
 * normalisation path and random full-range inputs against the 16 KiB table (stream/ap_ph_kernel_test.c).
 * Only for FMK_LUT_BITS 7 and full scale 32768 (127 codes == pi). Callers pick it by passing lut == NULL.
 */
#if FMK_LUT_BITS == 7 && !defined(FMK_NO_FOLD)
#include "fm_lut_fold.h"

static inline int8_t fmk_angle_fold(int32_t dot, int32_t cross)
{
    const uint32_t sd = (uint32_t)(dot >> 31), sc = (uint32_t)(cross >> 31);
    const uint32_t m = ((uint32_t)dot ^ sd) | ((uint32_t)cross ^ sc);
    int32_t sh = (int32_t)(33u - FMK_LUT_BITS) - (int32_t)FMK_CLZ(m | 1u);   /* same normalisation as fmk_angle */
    sh &= ~(sh >> 31);
    const uint32_t c = (uint32_t)(cross >> sh), d = (uint32_t)(dot >> sh);  /* sign(c) == sign(cross) */
    const uint32_t ac = (c ^ sc) - sc, ad = (d ^ sd) - sd;                  /* |c|, |d| in [0, 64] */
    int32_t i = (int32_t)((ac << 6) + ad) - 65;                             /* cell (|c| - 1, |d| - 1) */
    i &= ~(i >> 31);                                                        /* |c| == 0: any cell, replaced below */
    uint32_t v = (uint8_t)fmk_fold_tab[i];
    if (ad == 0u) v = 64u;                                                  /* d == 0: +-pi/2 */
    if (ac == 0u) v = 0u;                                                   /* c == 0: 0 or pi */
    v = (v ^ sd) + (sd & 128u);                                             /* d < 0: 127 - v */
#ifdef FMK_NEG_FOLD
    return (int8_t)(v ^ sc);                       /* negative control: c < 0 gives -v - 1 (one fixup broken) */
#else
    return (int8_t)((v ^ sc) - sc);                                         /* c < 0: -v */
#endif
}
#define FMK_HAVE_FOLD 1
#endif

/* Either table: lut == NULL selects the folded const table (if built in). */
static inline int8_t fmk_angle_sel(int32_t dot, int32_t cross, const int8_t *lut)
{
#ifdef FMK_HAVE_FOLD
    if (!lut) return fmk_angle_fold(dot, cross);
#endif
    return fmk_angle(dot, cross, lut);
}

#if defined(__GNUC__) || defined(__clang__)
#define FMK_AINLINE static inline __attribute__((always_inline))
#elif defined(_MSC_VER)
#define FMK_AINLINE static __forceinline
#else
#define FMK_AINLINE static inline
#endif

/* Discriminator state across chunk boundaries (the previous step's words). */
typedef struct {
    uint32_t pa, pb;
    uint32_t have_prev;
} fmk_state_t;

/* Block loops with the table kind as a compile-time constant (fold != 0: folded table), so each caller below gets
 * two specialised loops and the choice costs one branch per block, not per sample. */
FMK_AINLINE uint32_t fmk_mrc_block_k(fmk_state_t *st, const uint32_t *in, uint32_t n, int8_t *out,
                                     const int8_t *lut, const uint32_t fold)
{
    uint32_t pa = st->pa, pb = st->pb;
    uint32_t k = 0;
    if (!st->have_prev && n) { pa = in[0]; pb = in[1]; out[0] = 0; k = 1; st->have_prev = 1u; }
    for (; k < n; k++) {
        uint32_t a = in[2u * k], b = in[2u * k + 1u];   /* one LDRD */
        int32_t dot   = FMK_SMLAD (pb, b, FMK_SMUAD (pa, a));
        int32_t cross = FMK_SMLSDX(pb, b, FMK_SMUSDX(pa, a));
#ifdef FMK_HAVE_FOLD
        out[k] = fold ? fmk_angle_fold(dot, cross) : fmk_angle(dot, cross, lut);
#else
        (void)fold; out[k] = fmk_angle(dot, cross, lut);
#endif
        pa = a; pb = b;
    }
    st->pa = pa; st->pb = pb;
    return n;
}

FMK_AINLINE uint32_t fmk_one_block_k(fmk_state_t *st, const uint32_t *in, uint32_t n, uint32_t stride_words,
                                     int8_t *out, const int8_t *lut, const uint32_t fold)
{
    uint32_t pa = st->pa;
    uint32_t k = 0;
    if (!st->have_prev && n) { pa = in[0]; out[0] = 0; k = 1; st->have_prev = 1u; }
    for (; k < n; k++) {
        uint32_t a = in[k * stride_words];
#ifdef FMK_HAVE_FOLD
        out[k] = fold ? fmk_angle_fold(FMK_SMUAD(pa, a), FMK_SMUSDX(pa, a))
                      : fmk_angle(FMK_SMUAD(pa, a), FMK_SMUSDX(pa, a), lut);
#else
        (void)fold; out[k] = fmk_angle(FMK_SMUAD(pa, a), FMK_SMUSDX(pa, a), lut);
#endif
        pa = a;
    }
    st->pa = pa;
    return n;
}

/*
 * Two-antenna MRC discriminator over n ring steps.
 * ring words: in[2k] = antenna a, in[2k+1] = antenna b (the RXDFE pair layout [Ia,Qa,Ib,Qb]).
 * out[k] = int8 phase step, 127 == pi.  Returns n.  lut == NULL: folded const table.
 */
static inline uint32_t fmk_mrc_block(fmk_state_t *st, const uint32_t *in, uint32_t n, int8_t *out, const int8_t *lut)
{
#ifdef FMK_HAVE_FOLD
    if (!lut) return fmk_mrc_block_k(st, in, n, out, lut, 1u);
#endif
    return fmk_mrc_block_k(st, in, n, out, lut, 0u);
}

/* Single antenna, any stride (in words) and word offset; same table rule. */
static inline uint32_t fmk_one_block(fmk_state_t *st, const uint32_t *in, uint32_t n, uint32_t stride_words,
                                     int8_t *out, const int8_t *lut)
{
#ifdef FMK_HAVE_FOLD
    if (!lut) return fmk_one_block_k(st, in, n, stride_words, out, lut, 1u);
#endif
    return fmk_one_block_k(st, in, n, stride_words, out, lut, 0u);
}

/*
 * Optional 2:1 output decimation AFTER the discriminator (never before: decimating I/Q would fold the FM signal).
 * Plain pair average = phase change over two samples / 2. A proper half-band belongs on the E3T if the USB budget
 * allows the full 15.36 MS/s int8 stream (15.4 MB/s).
 */
static inline uint32_t fmk_decim2(const int8_t *in, uint32_t n, int8_t *out)
{
    uint32_t m = n / 2u;
    for (uint32_t k = 0; k < m; k++) {
        int32_t s = (int32_t)in[2u * k] + (int32_t)in[2u * k + 1u];
        out[k] = (int8_t)((s + (s >= 0 ? 1 : -1)) / 2);   /* round half away from zero */
    }
    return m;
}

/*
 * Optional per-antenna I/Q imbalance correction (herringbone lead: per-line improperness, image beat).
 * Model as libosmo-dsp osmo_iqbal_fix (GPL-2.0-or-later, idea only): I' = I*(1+mag), Q' = Q + phase*I.
 * mag_q15, phase_q15 in Q15, estimated on the E3T from raw snapshots and sent down with a command.
 * Costs ~6 instructions per antenna per step; only enable if the estimate shows a real image.
 */
static inline uint32_t fmk_iqfix(uint32_t w, int32_t mag_q15, int32_t phase_q15)
{
    int32_t i = (int32_t)(int16_t)(w & 0xffffu), q = (int32_t)(int16_t)(w >> 16);
    int32_t i2 = i + ((i * mag_q15) >> 15);
    int32_t q2 = q + ((i * phase_q15) >> 15);
    return ((uint32_t)(uint16_t)(int16_t)i2) | ((uint32_t)(uint16_t)(int16_t)q2 << 16);
}

/*
 * Chunk header for the USB stream (16 bytes). Payload 8192 B + 16 B header = 8208 B, which is not a multiple of
 * the 1024 B SuperSpeed packet, so every chunk ends with a short packet and the host URB completes at the chunk
 * boundary whatever its buffer size (see report, section "transport").
 */
typedef struct {
    uint32_t magic;      /* 'ODJS' */
    uint32_t seq;        /* chunk counter: gaps = lost data */
    uint32_t ring_pos;   /* ring step index of out[0] (free-running), for gap and lag accounting */
    uint16_t ap_us;      /* AP time stamp (DWT cycles >> k or tick), for transport-latency measurement */
    uint8_t  peak_a;     /* max |I|,|Q| of antenna a in this chunk >> 4 (clip detector: 127 == 2032) */
    uint8_t  peak_b;
} fmk_chunk_hdr_t;

#endif /* FM_MRC_LUT_H */
