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

#endif /* AP_ABS8_KERNEL_H */
