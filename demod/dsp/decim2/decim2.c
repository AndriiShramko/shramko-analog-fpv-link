/* SPDX-License-Identifier: AGPL-3.0-or-later
 * decim2.c -- 2x decimation candidates for the radio core (issue #18). See decim2.h.
 * Freestanding C99: no libc, no malloc, integer only. The integer CORDIC angle below is the same algorithm as
 * fmk_cordic_angle in docs/latency/prior-art/kernel/fm_mrc_lut.h (credited there); on the M7 the LUT variant of
 * that header (16 KiB, about 12 instructions) is the cheaper way to get the same angle, and the cycle estimate
 * in README.md says so.
 *
 * The half-band taps are windowed-sinc designs (cutoff fs/4, Hamming window, every second tap zero by the
 * half-band property), quantised to Q15; make_synth.py in this folder prints them and the comparison table.
 */
#include "decim2.h"

static const int16_t k_hb7[7] = { -278, 0, 8031, 16384, 8031, 0, -278 };
static const int16_t k_hb11[11] = { 167, 0, -1383, 0, 9514, 16384, 9514, 0, -1383, 0, 167 };
static const int16_t k_hb15[15] = { -119, 0, 528, 0, -2233, 0, 9955, 16384, 9955, 0, -2233, 0, 528, 0, -119 };

const int16_t *decim2_halfband_coeffs(int ntaps)
{
    if (ntaps == 7) return k_hb7;
    if (ntaps == 11) return k_hb11;
    if (ntaps == 15) return k_hb15;
    return 0;
}

int decim2_pick1(const int16_t *in, int n_in, int16_t *out)
{
    int m = n_in / 2;
    for (int k = 0; k < m; k++) {
        out[2 * k] = in[4 * k];         /* I of the even sample */
        out[2 * k + 1] = in[4 * k + 1]; /* Q of the even sample */
    }
    return m;
}

static int16_t avg2_round(int a, int b)
{
    int s = a + b;
    return (int16_t)((s >= 0) ? (s + 1) / 2 : (s - 1) / 2);   /* round half away from zero */
}

int decim2_avg2(const int16_t *in, int n_in, int16_t *out)
{
    int m = n_in / 2;
    for (int k = 0; k < m; k++) {
        out[2 * k] = avg2_round(in[4 * k], in[4 * k + 2]);
        out[2 * k + 1] = avg2_round(in[4 * k + 1], in[4 * k + 3]);
    }
    return m;
}

int decim2_halfband(const int16_t *in, int n_in, int ntaps, int16_t *out)
{
    const int16_t *h = decim2_halfband_coeffs(ntaps);
    if (!h) return 0;
    int c = (ntaps - 1) / 2;
    int m = n_in / 2;
    for (int k = 0; k < m; k++) {
        for (int comp = 0; comp < 2; comp++) {
            int32_t acc = 0;
            for (int j = 0; j < ntaps; j++) {
                int idx = 2 * k + (c - j);              /* the centre tap sits on the even sample 2k */
                int32_t xv = 0;
                if (idx >= 0 && idx < n_in) xv = in[2 * idx + comp];
                acc += (int32_t)h[j] * xv;
            }
            int32_t y = (acc >= 0) ? ((acc + 16384) >> 15) : -(((-acc) + 16384) >> 15);
            if (y > 32767) y = 32767;
            if (y < -32768) y = -32768;
            out[2 * k + comp] = (int16_t)y;
        }
    }
    return m;
}

/* Integer CORDIC angle of (y, x), in units where 32768 == pi, result in [-32768, 32768].
 * Same algorithm and table as fmk_cordic_angle in docs/latency/prior-art/kernel/fm_mrc_lut.h. */
static const int32_t k_atan[15] = { 8192, 4836, 2555, 1297, 651, 326, 163, 81, 41, 20, 10, 5, 3, 1, 1 };

static int32_t decim2_angle(int32_t y, int32_t x)
{
    int32_t ang = 0, t;
    if (x == 0 && y == 0) return 0;
    if (x < 0) {                              /* rotate into the right half-plane */
        if (y >= 0) { ang = 16384; t = x; x = y; y = -t; }
        else { ang = -16384; t = x; x = -y; y = t; }
    }
    x <<= 16; y <<= 16;                       /* components <= 8191 -> < 2^29 after the 1.65 gain, fits int32 */
    for (uint32_t i = 0; i < 15u; i++) {
        int32_t xs = x >> i, ys = y >> i;
        if (y > 0) { x += ys; y -= xs; ang += k_atan[i]; }
        else { x -= ys; y += xs; ang -= k_atan[i]; }
    }
    return ang;
}

int decim2_disc2(const int16_t *in, int n_in, int8_t *out, int codes_per_pi)
{
    int m = n_in / 2;
    if (codes_per_pi <= 0) codes_per_pi = 127;
    for (int k = 0; k + 1 < m; k++) {      /* out[k] pairs z[2k] with z[2k+2]; the last sample has no pair */
        /* z[2k+2] * conj(z[2k]): dot = Re, cross = Im, both from the RXDFE 12-bit range (|x| <= 2048) */
        int32_t i0 = in[4 * k], q0 = in[4 * k + 1];
        int32_t i2 = in[4 * k + 4], q2 = in[4 * k + 5];
        int32_t dot = i0 * i2 + q0 * q2;
        int32_t cross = i0 * q2 - q0 * i2;
        int32_t mx = (dot >= 0 ? dot : -dot);
        int32_t my = (cross >= 0 ? cross : -cross);
        if (my > mx) mx = my;
        int32_t sh = 0;
        while (mx > 8191) { mx >>= 1; sh++; }             /* the angle does not change under a common shift */
        int32_t a = decim2_angle(cross >> sh, dot >> sh); /* 32768 == pi */
        int32_t code = (a * codes_per_pi + (a >= 0 ? codes_per_pi / 2 : -codes_per_pi / 2)) / 32768;
        if (code > 127) code = 127;
        if (code < -127) code = -127;
        out[k] = (int8_t)code;
    }
    return m - 1;
}