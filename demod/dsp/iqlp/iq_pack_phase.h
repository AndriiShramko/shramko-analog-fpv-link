// SPDX-License-Identifier: MIT
// Copyright (c) 2026 LAP87 and contributors (https://github.com/LAP87/OpenDJI, sdr/)
/* iq_pack_phase.h — the phase-LUT lookup demod/dsp/iqlp needs, carried from OpenDJI's iq_pack.h
 * (the 1-byte-per-sample I/Q transport). iqlp turns one combined I/Q sample into one phase byte
 * with iqp_phase_byte, and its caller builds the table with iqp_build_phase_lut; those two and the
 * helpers they call (iqp_angle16, iqp_cell_phase) and IQP_LUT_SIZE are all the channel filter takes
 * from iq_pack.h, carried unchanged here so the port links against nothing else of it. The rest of
 * iq_pack.h — the IQP_FMT packers, the frame header, the hook commands — is not used by the filter.
 *
 * The phase byte is atan2(Q, I) in 1/256 turn, looked up from the top bits of I and Q: iqp_angle16
 * is an integer atan (Abramowitz & Stegun 4.4.49), iqp_cell_phase the angle of a truncation cell's
 * centre, iqp_build_phase_lut the 7+7-bit table (the half with Q >= 0), and iqp_phase_byte the
 * lookup a ring word (I in the low half, Q in the high half) makes into it. Integer only, no libc.
 */
#ifndef ODJI_IQ_PACK_PHASE_H
#define ODJI_IQ_PACK_PHASE_H
#include <stdint.h>

#define IQP_LUT_SIZE     8192u         /* 7 + 7 bit phase table, the half with Q >= 0 */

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

#endif