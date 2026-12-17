// Copyright (c) 2026 LAP87 and contributors (https://github.com/LAP87/OpenDJI, sdr/)
/* iq_pack.h — 1 byte per sample I/Q transport for the continuous analog video stream.
 *
 * This is the subset demod/dsp/pair needs, carried unchanged from OpenDJI's sdr/iq_pack.h
 * (MIT): the PHASE8 phase-table lookup (iqp_phase_byte and its builders), the per-frame
 * shift picker (iqp_pick_shift with IQP_PEAK_UPDATE), and the IQP_FMT_PH8X2 prelude
 * constants. The full transport lives in OpenDJI; see demod/dsp/iqlp for the same
 * lookup as carried for the channel filter. */
#ifndef ODJI_IQ_PACK_H
#define ODJI_IQ_PACK_H

#include <stdint.h>

#define IQP_FMT_PHASE8   1u
#define IQP_FMT_IQ44     2u
#define IQP_LUT_SIZE     8192u         /* 7 + 7 bit phase table, the half with Q >= 0 */
#define IQP_SHIFT_MAX_PHASE8  9u    /* bits [15:9]: the largest shift that stays inside 16 bits */
#define IQP_SHIFT_MAX_IQ44    12u   /* bits [15:12] */

/* Angle of the vector (x, y) in 1/65536 turn. |x|, |y| < 65536. Error below 2 units. */
static inline uint32_t iqp_angle16(int32_t y, int32_t x)
{
    const uint32_t ax = (uint32_t)(x < 0 ? -x : x), ay = (uint32_t)(y < 0 ? -y : y);
    const uint32_t mx = ax > ay ? ax : ay, mn = ax > ay ? ay : ax;
    uint32_t a = 0u;                                /* first octant, 0 .. 8192 */
    if (mx != 0u) {
        const int32_t q  = (int32_t)((mn << 15) / mx);          /* Q15 */
        const int32_t q2 = (q * q) >> 15;
        /* atan(q) = q (a1 + a3 q^2 + a5 q^4 + a7 q^6 + a9 q^8), |error| <= 1e-5 rad
         * (Abramowitz & Stegun 4.4.49), coefficients in Q15 */
        int32_t p = 683;
        p = -2790  + ((p * q2) >> 15);
        p = 5903   + ((p * q2) >> 15);
        p = -10823 + ((p * q2) >> 15);
        p = 32764  + ((p * q2) >> 15);
        const uint32_t rad_q15 = (uint32_t)((p * q) >> 15);     /* 0 .. 25736 */
        a = (rad_q15 * 10430u + 16384u) >> 15;                  /* * 65536 / (2 pi) / 32768 */
    }
    if (ay > ax) a = 16384u - a;
    if (x < 0)   a = 32768u - a;
    if (y < 0)   a = 65536u - a;
    return a & 0xffffu;
}

/* Phase byte of the truncation cell (i, q), i and q being signed cell indices */
static inline uint8_t iqp_cell_phase(int32_t i, int32_t q)
{
    return (uint8_t)((iqp_angle16(2 * q + 1, 2 * i + 1) + 128u) >> 8);
}

/* lut[(I7 << 6) | Q6]: I7 a 7-bit two's complement cell index, Q6 the cell index of a Q >= 0. A
 * sample with Q < 0 is looked up as its opposite, half a turn away: complementing every bit of
 * both indices gives exactly the opposite cell. */
static inline void iqp_build_phase_lut(uint8_t lut[IQP_LUT_SIZE])
{
    for (uint32_t idx = 0; idx < IQP_LUT_SIZE; idx++) {
        const int32_t i = (int32_t)((idx >> 6) ^ 64u) - 64;
        const int32_t q = (int32_t)(idx & 63u);
        lut[idx] = iqp_cell_phase(i, q);
    }
}

/* Phase byte of a ring word (I in the low half, Q in the high half) */
static inline __attribute__((always_inline)) uint32_t
iqp_phase_byte(uint32_t w, const uint32_t shift, const uint8_t *lut)
{
    const uint32_t s = (uint32_t)((int32_t)w >> 31);    /* all ones for Q < 0 */
    const uint32_t v = (w ^ s) >> shift;
    return lut[((v & 127u) << 6) | ((v >> 16) & 63u)] ^ (s & 128u);
}

/* Shift for the next frame from the level of the last one. PHASE8 wants the peak within
 * 40 of its 63 steps (the rest is headroom for fades and noise bursts), IQ44 within 3 bits. The current
 * shift is kept while the level stays in a 3:1 window around the target. */
static inline uint32_t iqp_pick_shift(uint32_t fmt, uint32_t peak, uint32_t cur)
{
    const uint32_t hi  = (fmt == IQP_FMT_IQ44) ? 6u : 40u;
    const uint32_t max = (fmt == IQP_FMT_IQ44) ? IQP_SHIFT_MAX_IQ44 : IQP_SHIFT_MAX_PHASE8;
    if (cur <= max) {
        const uint32_t v = peak >> cur;
        if (v <= hi + hi / 4u && v >= hi / 3u) return cur;
    }
    uint32_t s = 0u;
    while ((peak >> s) > hi && s < max) s++;
    return s;
}

/* The packers read one 32-bit word per sample (I in the low half, Q in the high half)
 * every `stride` words, straight from the capture ring. Returns max(|I|, |Q|) over every
 * 16th sample. `shift` is a constant in each instance below, so the bit-field extracts
 * compile to single instructions. */
#define IQP_PEAK_UPDATE(pk, w)                                          \
    do {                                                                \
        int32_t i_ = (int16_t)((w) & 0xffffu), q_ = (int16_t)((w) >> 16); \
        if (i_ < 0) i_ = -i_;                                           \
        if (q_ < 0) q_ = -q_;                                           \
        if ((uint32_t)i_ > (pk)) (pk) = (uint32_t)i_;                   \
        if ((uint32_t)q_ > (pk)) (pk) = (uint32_t)q_;                   \
    } while (0)

/* ---- IQP_FMT_PH8X2: two antennas, each one's phase byte ----
 * The payload starts with a prelude: [antenna b, b's shift, IQP_PH8X2_PAIR if b is there (else every b byte is 0), 0], then
 * a sample is [phase of a, phase of b], a the antenna in the header's fmt (the lower one; the ring's first word) with the
 * header's shift. Each antenna has its own shift: their levels differ. */
#define IQP_PH8X2_PRELUDE    4u
#define IQP_PH8X2_PAIR       1u

#endif