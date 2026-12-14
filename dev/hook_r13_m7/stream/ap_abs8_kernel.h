/*
 * ap_abs8_kernel.h -- lane B round 4 (2026-12-09): the ABS8 / ABS8-D2 M7 kernel (PLAN step 3), host-testable.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link. Reference: lane A stream/iq2ph.c --abs8 [--d2] (commit dfe90af); host proof
 * stream/test_abs8.c (exhaustive table, kernel and D2 bit-exact against that definition).
 *
 * ABS8: per ring step one byte of ABSOLUTE phase, 128 codes per pi:
 *   idx = (I>>4)&0xff | ((Q>>4)&0xff)<<8   (I = low, Q = high int16 of the ring word; only bits 4..11 are used,
 *                                           so |I| > 2047 wraps exactly as lane A defines it)
 *   ph  = abs8_tab[idx],  abs8_tab[x] = (uint8_t)lround(atan2(q + 0.5, i + 0.5) * 128/pi), i = (int8)(x & 0xff),
 *         q = (int8)(x >> 8)   (the centre of the truncated cell; the plain atan2(q, i) table is 8 dB worse)
 *   The A55 differences: d[k] = (int8)(ph[k] - ph[k-1]), ph[-1] = 0.
 * ABS8-D2: the M7 sends o[j] = (d[2j] + d[2j+1]) >> 1 (floor; USUB8 lag-1 + SHADD8 semantics), 7.68 MS/s int8,
 *   pairs aligned to even sample indexes, ph[-1] carried across blocks and records.
 * Request flags (CMD_IQ_STREAM_PH a3): AP_PH_FLAG_ABS8 0x2000, + AP_PH_FLAG_ABS8_D2 0x4000; header flags
 * AP_PH_HF_ABS8 0x40, AP_PH_HF_D2 0x80 (free: stream_ph.h uses 0x01-0x08, ap_bench.h 0x10/0x20; a3 bits 0-2 and
 * 0x100-0x1000 are taken). NOT WIRED into apk_run yet: the 64 KiB table needs 64 KiB of zero-wait memory, and the
 * only DTCM range known to look free is 56 KiB (stream/ap_STATUS.md round 4).
 *
 * The table is built on the M7 without libm: a 32-bit CORDIC on (2i+1, 2q+1) << 21 in binary angle units
 * (2^32 per turn, 2^24 per code); code = (angle + 2^23) >> 24. No entry can be an exact half code (tan of an odd
 * multiple of pi/256 is irrational), so floor(+1/2) equals lround; test_abs8.c checks all 65536 entries.
 */
#ifndef AP_ABS8_KERNEL_H
#define AP_ABS8_KERNEL_H

#include <stdint.h>

#define ABS8_TAB_SIZE        65536u
#define AP_PH_FLAG_ABS8      0x2000u
#define AP_PH_FLAG_ABS8_D2   0x4000u
#define AP_PH_HF_ABS8        0x40u
#define AP_PH_HF_D2          0x80u
#define ABS8_CODES_PER_PI    128u

static const uint32_t abs8_cordic_tab[31] = {
    0x20000000u, 0x12e4051eu, 0x09fb385bu, 0x051111d4u, 0x028b0d43u, 0x0145d7e1u, 0x00a2f61eu, 0x00517c55u,
    0x0028be53u, 0x00145f2fu, 0x000a2f98u, 0x000517ccu, 0x00028be6u, 0x000145f3u, 0x0000a2fau, 0x0000517du,
    0x000028beu, 0x0000145fu, 0x00000a30u, 0x00000518u, 0x0000028cu, 0x00000146u, 0x000000a3u, 0x00000051u,
    0x00000029u, 0x00000014u, 0x0000000au, 0x00000005u, 0x00000003u, 0x00000001u, 0x00000001u
};

/* atan2(y, x) in binary angle units (2^32 per turn), |x|, |y| < 2^29, (x, y) != (0, 0) */
static inline uint32_t abs8_cordic(int32_t y, int32_t x)
{
    uint32_t ang = 0u;
    if (x < 0) {                                   /* rotate by -+90 degrees into the right half-plane */
        int32_t t = x;
        if (y >= 0) { ang = 0x40000000u; x = y; y = -t; }
        else        { ang = 0xc0000000u; x = -y; y = t; }
    }
    for (uint32_t k = 0; k < 31u; k++) {
        int32_t xs = x >> k, ys = y >> k;
        if (y > 0) { x += ys; y -= xs; ang += abs8_cordic_tab[k]; }
        else       { x -= ys; y += xs; ang -= abs8_cordic_tab[k]; }
    }
    return ang;
}

static inline uint8_t abs8_code(uint32_t x)
{
    int32_t i = (int8_t)(uint8_t)(x & 0xffu), q = (int8_t)(uint8_t)(x >> 8);
#ifdef ABS8_NEG_HALF
    if (i == 0 && q == 0) return 0u;
    return (uint8_t)((abs8_cordic(q * 4194304, i * 4194304) + 0x00800000u) >> 24);   /* mutation: no half step */
#else
    return (uint8_t)((abs8_cordic((2 * q + 1) * 2097152, (2 * i + 1) * 2097152) + 0x00800000u) >> 24);
#endif
}

/* 64 KiB table, built once per command (time it: ~65536 x 31 CORDIC steps) */
static inline void abs8_table_build(uint8_t *tab)
{
    for (uint32_t x = 0; x < ABS8_TAB_SIZE; x++) tab[x] = abs8_code(x);
}

static inline uint32_t abs8_idx(uint32_t w) { return ((w >> 4) & 0xffu) | ((w >> 12) & 0xff00u); }

/* ABS8: n ring words at in[0], in[stride], ... -> n phase bytes. out must be 4-byte aligned; 4 outputs per store. */
static inline void abs8_block(const uint32_t *in, uint32_t stride, uint32_t n, uint8_t *out, const uint8_t *tab)
{
    uint32_t k = 0;
    for (; k + 4u <= n; k += 4u, in += 4u * stride) {
        uint32_t w0 = in[0], w1 = in[stride], w2 = in[2u * stride], w3 = in[3u * stride];
        *(uint32_t *)(void *)(out + k) = (uint32_t)tab[abs8_idx(w0)] | ((uint32_t)tab[abs8_idx(w1)] << 8)
                                       | ((uint32_t)tab[abs8_idx(w2)] << 16) | ((uint32_t)tab[abs8_idx(w3)] << 24);
    }
    for (; k < n; k++, in += stride) out[k] = tab[abs8_idx(in[0])];
}

/* ABS8-D2: n (even) ring words -> n/2 int8 pair averages of the lag-1 steps; *prev = last absolute phase. */
static inline void abs8_d2_block(const uint32_t *in, uint32_t stride, uint32_t n, int8_t *out, const uint8_t *tab,
                                 uint32_t *prev)
{
    uint32_t p = *prev & 0xffu;
    for (uint32_t j = 0; j + 1u < n; j += 2u, in += 2u * stride) {
        uint32_t a = tab[abs8_idx(in[0])], b = tab[abs8_idx(in[stride])];
        int32_t d0 = (int8_t)(uint8_t)(a - p), d1 = (int8_t)(uint8_t)(b - a);
#ifdef ABS8_NEG_D2
        out[j >> 1] = (int8_t)((d0 + d1 + 1) >> 1);   /* mutation: rounded instead of SHADD8 floor */
#else
        out[j >> 1] = (int8_t)((d0 + d1) >> 1);
#endif
        p = b;
    }
    *prev = p;
}

/*
 * Round 6: the q-folded 32 KiB table (fits the ITCM fast window next to the staging; stream/ap_fast.h).
 * For q < 0 let q' = ~q = -q - 1 (0..127): atan2(q + 0.5, i + 0.5) = -atan2(q' + 0.5, i + 0.5) exactly, lround is odd
 * (no entry is an exact half code) and 256 codes wrap, so code(i, q) = -code(i, q') mod 256. Table index
 * x15 = i8 | q' << 8 (q' = q8 when q8 >= 0); in the 16-bit index that is idx16 ^ 0xff00 when the q sign bit is set
 * (the XOR also clears bit 15). Branch-free per sample: m = sign mask of q8, v = tab[idx16 ^ (m & 0xff00)],
 * code = (v ^ m) - m. test_abs8.c T4 checks all 65536 indexes against lane A's definition.
 */
#define ABS8_FOLD_SIZE 32768u

static inline void abs8_fold_build(uint8_t *tab)
{
    for (uint32_t x = 0; x < ABS8_FOLD_SIZE; x++) tab[x] = abs8_code(x);
}

static inline uint32_t abs8f_code(uint32_t w, const uint8_t *tab)
{
    uint32_t idx = abs8_idx(w), m = (uint32_t)((int32_t)(w << 4) >> 31);    /* bit 27 = sign of q8 */
#ifdef ABS8_NEG_FOLD
    uint32_t v = tab[((idx ^ (m & 0xff00u)) + (m & 0x100u)) & 0x7fffu];      /* mutation: q' = -q (off by one) */
#else
    uint32_t v = tab[idx ^ (m & 0xff00u)];
#endif
    return ((v ^ m) - m) & 0xffu;
}

/* as abs8_block with the folded table */
static inline void abs8f_block(const uint32_t *in, uint32_t stride, uint32_t n, uint8_t *out, const uint8_t *tab)
{
    uint32_t k = 0;
    for (; k + 4u <= n; k += 4u, in += 4u * stride) {
        uint32_t c0 = abs8f_code(in[0], tab), c1 = abs8f_code(in[stride], tab);
        uint32_t c2 = abs8f_code(in[2u * stride], tab), c3 = abs8f_code(in[3u * stride], tab);
        *(uint32_t *)(void *)(out + k) = c0 | (c1 << 8) | (c2 << 16) | (c3 << 24);
    }
    for (; k < n; k++, in += stride) out[k] = (uint8_t)abs8f_code(in[0], tab);
}

/* as abs8_d2_block with the folded table; n even */
static inline void abs8f_d2_block(const uint32_t *in, uint32_t stride, uint32_t n, int8_t *out, const uint8_t *tab,
                                  uint32_t *prev)
{
    uint32_t p = *prev & 0xffu;
    for (uint32_t j = 0; j + 1u < n; j += 2u, in += 2u * stride) {
        uint32_t a = abs8f_code(in[0], tab), b = abs8f_code(in[stride], tab);
        int32_t d0 = (int8_t)(uint8_t)(a - p), d1 = (int8_t)(uint8_t)(b - a);
        out[j >> 1] = (int8_t)((d0 + d1) >> 1);
        p = b;
    }
    *prev = p;
}

/*
 * Opt-in D2 variants (2026-12-14, DSP review ranks 3 and 6). Off unless the hook is built with -DABS8_D2_HB=1
 * and/or -DABS8_DCTRK=1; the default build does not compile this block, so the shipped hook stays byte-equal.
 *
 * ABS8_D2_HB: instead of the pair average (d[2j] + d[2j+1]) >> 1, the 7-tap half-band [-1 0 9 16 9 0 -1]/32 over the
 *   15.36 MS/s steps, output at every even index i = 2j from d[i], d[i-2], d[i-3], d[i-4], d[i-6] (causal; centre
 *   i - 3, i.e. 3.5 steps = 0.23 us more delay than the pair), round half away from zero, saturated to +-127. The
 *   pair average passes |cos(pi f / fs)| = 0.40 at 5.7 MHz, so the strongest FM noise (3.84-7.68 MHz) folds into
 *   the luma band; this filter stops it (review F2: D2 noise 10.24 -> 7.99 codes, sparkles 4.50 % -> 1.22 % at
 *   8 dB, measured with the same rule on 127-code LUT steps). History: abs8_hb_t, zeroed with a8p on a gap.
 *   Colour cost: against the pair average it takes 2.17 dB more off the NTSC subcarrier (3.58 MHz: 0.579 vs 0.744;
 *   PAL 4.43 MHz alias 5.61 dB, 3.0 MHz 0.83 dB). colour-live's decoder runs no colour at D2 (cvbs_stream.c
 *   colour_init: fs >= 10 MS/s), so on the shipped path the D2 picture is luma only and the HB costs no colour. With
 *   the colour gate forced down to 7 MS/s (a what-if build, tools/colour_d2_check.sh) ACC makes up the burst loss
 *   (mean ACC gain +2.0..+2.3 dB, saturation of 75 % bars 0.56 -> 0.55) but the bars hue error grows 2.0 -> 2.9 deg
 *   (1.7 -> 3.0 with the camera burst shape) and the grey ramp's false chroma 6.3 -> 19.4 codes. Luma-only D2 option:
 *   colour wants the 15.36 MS/s stream without D2 (colour-live/README.md), not this filter.
 * ABS8_DCTRK: causal gated I/Q DC tracker before the ABS8 table, for the ring word sent. Both words of a pair are
 *   corrected with SSUB16 by the estimate dcw (packed dc_i | dc_q << 16, 12-bit units) and clamped to 12 bits (SSAT16). While the gate is open the
 *   estimate follows the RAW words: e += x - (e >> 7) per word (alpha 1/128, e in Q7); dcw is repacked after the
 *   pair, so the next pair uses it; the estimate in use is bounded to +-ABS8_DC_MAX (128). Gate: m += (d0 + d1) - (m >> 3)
 *   (m ~ 16 x mean step), open for the next pair when m <= -392 codes (-0.6 rad/sample; 0.6 x 16 x 128 / pi =
 *   391.15). One-sided because the sync tip is the negative step in every capture here (-0.80..-1.24 rad/sample);
 *   with an inverted spectrum the gate never opens and the kernel is the plain one. The two-sided unbounded gate
 *   ran the estimate away on the near-full-scale captures s4_3 / t_a0c (-2.9 / -5.0 dB). The sync tip
 *   opens it, so the estimate is the carrier-cancelled mean over the tips: the per-line receiver DC that beats with
 *   the carrier in the tip. Sync-tip error rms of the D2 outputs (tools/eval_dc.py, s8_1 / s8_6 / s4_3 / t_a0c lane 0
 *   / lane 1), against the shipped pair kernel on the RAW words (no DC removal): tracker +3.78 / +3.69 / +0.49 /
 *   +1.11 / +0.96 dB; a static correction (the whole-file I/Q mean removed) gives only +0.48 / +0.67 / -0.19 / +0.07
 *   / +0.04 dB, so against that baseline the tracker adds +3.30 / +3.02 / +0.69 / +1.04 / +0.92 dB. The review's
 *   +4.6 / +5.2 dB (B4) is a different metric: a float model at full rate against a disc that already has the
 *   whole-file mean removed; it is not the number of this kernel.
 *   One tracker only, for the ring word being sent. Its state is not advanced while the other word is sent, so on a
 *   lane switch it is zeroed (abs8_dc_lane): the new lane starts as the plain kernel and re-converges with a time
 *   constant of 128 gate-open words, about 0.5-1.6 lines at the measured gate duty 0.08-0.26 of the pairs. The previous lane's word for a8p is coded RAW, which
 *   matches the zeroed estimate, so the first step after a switch is continuous. An earlier draft kept dc[2] and let
 *   the unsent lane's estimate and gate go stale (a lane could restart with a seconds-old estimate and an open gate).
 *   On t_a0c the two differ by -0.6..+0.5 dB of tip error depending on the switch rate (test_m7_d2x runsw, policy
 *   1); zeroing is kept because its worst case is bounded (the plain kernel) while a stale estimate's is not.
 * Development copy (not part of release v0.3.1): dev/hook_r13_m7/build.sh overlays these two headers on
 * release/v0.3.1/source/hook_r13 in a temporary folder. Host model and test: dev/hook_r13_m7/tools/.
 */
#if defined(ABS8_D2_HB) || defined(ABS8_DCTRK)
#define ABS8_D2X 1

/* HB in transposed form over the pairs (e, o) = (d[2j], d[2j+1]): y = A - e; A' = B + 9e; B' = 9e + 16o - e_prev.
   Exactly y_j = -d[2j] + 9 d[2j-2] + 16 d[2j-3] + 9 d[2j-4] - d[2j-6]; three words of state. */
typedef struct { int32_t a, b, ep; } abs8_hb_t;
/* DC tracker of one ring word: e = Q7 estimate of I and Q, m = gate IIR, dcw = packed estimate in use */
typedef struct { int32_t ei, eq, m; uint32_t dcw; } abs8_dc_t;

#ifndef ABS8_DC_THR
#define ABS8_DC_THR 392              /* m <= -392: mean step over ~16 steps below -0.6 rad (391.15 codes) */
#endif
#ifndef ABS8_DC_MAX
#define ABS8_DC_MAX 128              /* |dc| bound, 12-bit units: keeps a run-away estimate off near-full-scale lanes */
#endif

/* corrected word: SSUB16 then SSAT16 #12, so I - dc and Q - dc stay in the ADC's 12-bit range (-2048..2047). Without
   the clamp a near-full-scale sample minus the DC passes 2047 and the ABS8 index (bits 4..11) wraps by pi. */
#if defined(__ARM_FEATURE_DSP) && defined(__ARM_ACLE)
#include <arm_acle.h>
#define ABS8_SSUB16(a, b) ((uint32_t)__ssat16(__ssub16((int16x2_t)(a), (int16x2_t)(b)), 12))
#else
static inline uint32_t abs8_sat12(int32_t v) { return (uint32_t)(uint16_t)(v > 2047 ? 2047 : (v < -2048 ? -2048 : v)); }
static inline uint32_t ABS8_SSUB16(uint32_t a, uint32_t b)
{
    return abs8_sat12((int16_t)(uint16_t)((a & 0xffffu) - (b & 0xffffu)))
         | (abs8_sat12((int16_t)(uint16_t)((a >> 16) - (b >> 16))) << 16);
}
#endif

/* abs8f_code with a cheaper index (bit-equal, checked for all 65536 (i8, q8) by
   dev/hook_r13_m7/tools/test_m7_d2x.c):
   t = q8 sign-extended (SBFX), q' = t ^ (t >> 31) = ~q8 for q8 < 0 (0..127), index i8 | q' << 8; no 0xff00 mask
   register, 7 instructions with the load instead of 9 */
static inline uint32_t abs8x_code(uint32_t w, const uint8_t *tab)
{
    const int32_t t = (int32_t)(w << 4) >> 24, s = t >> 31;
    const uint32_t v = tab[((w >> 4) & 0xffu) + ((uint32_t)(t ^ s) << 8)];
    return ((v ^ (uint32_t)s) - (uint32_t)s) & 0xffu;
}

/* round(acc / 32) half away from zero, saturated to +-127 (the rule of the review's rows.c --d2 hb) */
static inline int32_t abs8_hb_out(int32_t acc)
{
    int32_t y = (acc + 16 + (acc >> 31)) >> 5;     /* acc >= 0: floor((acc + 16) / 32); acc < 0: -floor((16 - acc) / 32) */
#if defined(__ARM_FEATURE_SAT) && defined(__ARM_ACLE)
    y = __ssat(y, 8);                               /* -128..127, then -128 -> -127 */
    return y + (y == -128);
#else
    if (y > 127) y = 127;
    if (y < -127) y = -127;
    return y;
#endif
}

#ifdef ABS8_DCTRK
#if defined(__GNUC__) || defined(__clang__)
#define ABS8_COLD __attribute__((always_inline)) inline   /* inline: a call would pin the loop state in r4-r11 */
#else
#define ABS8_COLD inline
#endif
#if defined(__GNUC__) || defined(__clang__)
#define ABS8_RELOAD() __asm__ volatile("" ::: "memory")
#else
#define ABS8_RELOAD() ((void)0)
#endif
/* gate open: the raw words of the pair move the estimate (alpha 1/128 each), dcw is repacked for the next pair */
static ABS8_COLD uint32_t abs8_dc_upd(abs8_dc_t *dc, uint32_t w0, uint32_t w1)
{
    int32_t ei = dc->ei, eq = dc->eq;
    ei += (int32_t)(int16_t)(w0 & 0xffffu) - (ei >> 7); eq += (int32_t)(int16_t)(w0 >> 16) - (eq >> 7);
    ei += (int32_t)(int16_t)(w1 & 0xffffu) - (ei >> 7); eq += (int32_t)(int16_t)(w1 >> 16) - (eq >> 7);
    dc->ei = ei; dc->eq = eq;
    ei >>= 7; eq >>= 7;
    ei = ei > ABS8_DC_MAX ? ABS8_DC_MAX : (ei < -ABS8_DC_MAX ? -ABS8_DC_MAX : ei);
    eq = eq > ABS8_DC_MAX ? ABS8_DC_MAX : (eq < -ABS8_DC_MAX ? -ABS8_DC_MAX : eq);
    return (uint32_t)(uint16_t)ei | ((uint32_t)(uint16_t)eq << 16);
}
/* the tracker belongs to ring word *dcl; a chunk of the other word zeroes it (estimate, gate and dcw) first */
static inline void abs8_dc_lane(abs8_dc_t *dc, uint32_t *dcl, uint32_t w)
{
    if (w != *dcl) { dc->ei = 0; dc->eq = 0; dc->m = 0; dc->dcw = 0u; *dcl = w; }
}
#endif

/* as abs8f_d2_block (n even), with the opt-ins built in; hb / dc are ignored when that opt-in is not built.
   noinline: its own register file, so most of the loop state stays in registers (inlined into apk_chunk_x it
   spilled ~9 words per pair, and the task stack is not known to be zero-wait). Stack use inside the pair loop of
   the zig 0.17.1 -Os builds (dev/hook_r13_m7/build.sh, llvm-objdump of abs8f_d2x_block):
     ABS8_D2_HB only:                none (the stack is touched only in the prologue and epilogue);
     ABS8_DCTRK + NO_PLAIN:          one load per GATE-OPEN pair (the gated branch reloads the dc pointer argument,
                                     ldr.w r10, [sp, #0x28]); none on a gate-closed pair;
     ABS8_D2_HB + DCTRK + NO_PLAIN:  4 loads + 1 store on every pair (table, dcw, out and end pointer spilled),
                                     plus 1 load + 1 store on a gate-open pair (dc pointer reloaded, new dcw).
   Re-check this list after any change to this function or the compiler. */
#if defined(__GNUC__) || defined(__clang__)
#define ABS8_NOINLINE __attribute__((noinline))
#else
#define ABS8_NOINLINE
#endif
static ABS8_NOINLINE void abs8f_d2x_block(const uint32_t *in, uint32_t stride, uint32_t n, int8_t *out, const uint8_t *tab,
                                   uint32_t *prev, abs8_hb_t *hb, abs8_dc_t *dc)
{
    uint32_t p = *prev & 0xffu;
#ifdef ABS8_D2_HB
    int32_t ha = hb->a, hbb = hb->b, ep = hb->ep;
#else
    (void)hb;
#endif
#ifdef ABS8_DCTRK
    int32_t m = dc->m;
    uint32_t dcw = dc->dcw;
#else
    (void)dc;
#endif
    const uint32_t *const end = in + (n & ~1u) * stride;          /* pointer loop: fewer live registers */
    for (; in < end; in += 2u * stride) {
        const uint32_t w0 = in[0], w1 = in[stride];
#ifdef ABS8_DCTRK
        const uint32_t a = abs8x_code(ABS8_SSUB16(w0, dcw), tab), b = abs8x_code(ABS8_SSUB16(w1, dcw), tab);
#else
        const uint32_t a = abs8x_code(w0, tab), b = abs8x_code(w1, tab);
#endif
        const int32_t d0 = (int8_t)(uint8_t)(a - p), d1 = (int8_t)(uint8_t)(b - a);
#ifdef ABS8_D2_HB
        const int32_t t = 9 * d0;
        *out++ = (int8_t)abs8_hb_out(ha - d0);
        ha = hbb + t; hbb = t + 16 * d1 - ep; ep = d0;
#else
        *out++ = (int8_t)((d0 + d1) >> 1);
#endif
#ifdef ABS8_DCTRK
        if (m <= -ABS8_DC_THR) {               /* gate of the pairs before: sync-tip side only (negative steps) */
            ABS8_RELOAD();                     /* re-read the two words here, so w0 / w1 need no registers in the hot path */
            dcw = abs8_dc_upd(dc, in[0], in[stride]);
        }
        m += (d0 + d1) - (m >> 3);
#endif
        p = b;
    }
    *prev = p;
#ifdef ABS8_D2_HB
    hb->a = ha; hb->b = hbb; hb->ep = ep;
#endif
#ifdef ABS8_DCTRK
    dc->m = m; dc->dcw = dcw;
#endif
}
#endif /* ABS8_D2_HB || ABS8_DCTRK */

#endif /* AP_ABS8_KERNEL_H */
