/*
 * test_fm_mrc_lut.c -- host accuracy/speed test of fm_mrc_lut.h against float atan2 and our current fm_s8_ap.h.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 *
 * Synthetic NTSC-like FM at 15.36 MS/s (phase steps from the measured t_a0c levels: sync tip -1.25,
 * porch -0.27 rad/sample, white about +1.3), two antennas with different gain and phase, complex Gaussian
 * noise, 12-bit quantisation with clipping at +-2047. Prints error against the float reference and video SNR.
 *
 * Build (MSVC):  cl /O2 /nologo test_fm_mrc_lut.c /I <opendji>
 */
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <time.h>
#include "fm_mrc_lut.h"
#include "fm_s8_ap.h"   /* current on-AP discriminator from the OpenDJI tree (not in this repo; see the build line above) */

#define FS        15360000.0
#define NSTEP     (976 * 262)            /* 262 NTSC lines at 976 samples/line, ~16.6 ms */
#define PI_F      3.14159265358979323846

static uint32_t g_rng = 12345u;
static double urand(void) { g_rng = g_rng * 1664525u + 1013904223u; return ((g_rng >> 8) + 0.5) / 16777216.0; }
static double grand(void) { double u1 = urand(), u2 = urand(); return sqrt(-2.0 * log(u1)) * cos(2.0 * PI_F * u2); }

static double  g_dphi[NSTEP];          /* clean phase step, rad/sample */
static uint8_t g_active[NSTEP];        /* 1 = active video sample (SNR is measured there) */
static uint32_t g_ring[2 * NSTEP];     /* [a, b] words */
static int8_t  o_lut[NSTEP], o_one[NSTEP], o_s8[NSTEP], o_fq[NSTEP];
static double  o_ff[NSTEP];
static int8_t  g_lut[FMK_LUT_SIZE];
static double  g_scale = 3.14159265358979323846;   /* phase step mapped to code 127 (LUT outputs) */
static int8_t q8(double ang) { long c = lround(ang * 127.0 / g_scale); if (c > 127) c = 127; if (c < -127) c = -127; return (int8_t)c; }

static uint32_t pack(double i, double q)
{
    long li = lround(i), lq = lround(q);
    if (li > 2047) li = 2047; if (li < -2048) li = -2048;
    if (lq > 2047) lq = 2047; if (lq < -2048) lq = -2048;
    return (uint32_t)(uint16_t)(int16_t)li | ((uint32_t)(uint16_t)(int16_t)lq << 16);
}

static void make_video(void)
{
    for (int n = 0; n < NSTEP; n++) {
        int s = n % 976;                         /* sample within line */
        double y;
        g_active[n] = 0;
        if (s < 72) y = -1.25;                   /* 4.7 us sync tip */
        else if (s < 145) y = -0.27;             /* back porch / blanking */
        else if (s < 950) {                      /* active: ramp + multiburst 0.5..4 MHz */
            double t = (s - 145) / 805.0;
            double luma;
            if (t < 0.4) luma = t / 0.4;
            else {
                double f = 0.5e6 + 3.5e6 * (t - 0.4) / 0.6;
                luma = 0.5 + 0.4 * sin(2.0 * PI_F * f * n / FS);
            }
            y = -0.27 + 1.57 * luma;
            g_active[n] = (s > 160 && s < 940);
        } else y = -0.27;
        g_dphi[n] = y;
    }
}

static void make_ring(double amp_a, double amp_b, double theta, double snr_db, double cfo_hz)
{
    double sig = 0.5 * (amp_a * amp_a + amp_b * amp_b) / 2.0;
    double sigma = sqrt(sig / pow(10.0, snr_db / 10.0) / 2.0); /* per real component */
    double ph = 0.0;
    for (int n = 0; n < NSTEP; n++) {
        ph += g_dphi[n] + 2.0 * PI_F * cfo_hz / FS;
        double ia = amp_a * cos(ph) + sigma * grand(), qa = amp_a * sin(ph) + sigma * grand();
        double ib = amp_b * cos(ph + theta) + sigma * grand(), qb = amp_b * sin(ph + theta) + sigma * grand();
        g_ring[2 * n] = pack(ia, qa);
        g_ring[2 * n + 1] = pack(ib, qb);
    }
}

static double lo_d(uint32_t w) { return (double)(int16_t)(w & 0xffffu); }
static double hi_d(uint32_t w) { return (double)(int16_t)(w >> 16); }

static void ref_float(void)    /* float MRC atan2 and its int8 quantisation */
{
    o_ff[0] = 0.0; o_fq[0] = 0;
    for (int n = 1; n < NSTEP; n++) {
        uint32_t a0 = g_ring[2 * n - 2], b0 = g_ring[2 * n - 1], a1 = g_ring[2 * n], b1 = g_ring[2 * n + 1];
        double re = lo_d(a1) * lo_d(a0) + hi_d(a1) * hi_d(a0) + lo_d(b1) * lo_d(b0) + hi_d(b1) * hi_d(b0);
        double im = hi_d(a1) * lo_d(a0) - lo_d(a1) * hi_d(a0) + hi_d(b1) * lo_d(b0) - lo_d(b1) * hi_d(b0);
        double ang = atan2(im, re);
        o_ff[n] = ang;
        o_fq[n] = q8(ang);
    }
}

static double snr_db(const double *est)   /* video SNR vs clean phase step, active samples, mean error removed */
{
    double sp = 0.0, np = 0.0, mean = 0.0, me = 0.0; int cnt = 0;
    for (int n = 1; n < NSTEP; n++) if (g_active[n]) { mean += g_dphi[n]; me += est[n] - g_dphi[n]; cnt++; }
    mean /= cnt; me /= cnt;
    for (int n = 1; n < NSTEP; n++) if (g_active[n]) {
        double e = est[n] - g_dphi[n] - me;
        sp += (g_dphi[n] - mean) * (g_dphi[n] - mean); np += e * e;
    }
    return 10.0 * log10(sp / np);
}

static double tmp[NSTEP];
static double snr_i8s(const int8_t *o, double sc) { for (int n = 0; n < NSTEP; n++) tmp[n] = o[n] * sc / 127.0; return snr_db(tmp); }
static double snr_i8(const int8_t *o) { return snr_i8s(o, g_scale); }

static void err_stats(const int8_t *o, const int8_t *ref, double *rms, int *mx, double *ge2)
{
    double s = 0.0; int m = 0, c2 = 0;
    for (int n = 1; n < NSTEP; n++) {
        int e = (int)o[n] - (int)ref[n];
        if (e > 127) e -= 254; if (e < -127) e += 254;  /* +-pi wrap */
        s += (double)e * e; if (abs(e) > m) m = abs(e); if (abs(e) >= 2) c2++;
    }
    *rms = sqrt(s / (NSTEP - 1)); *mx = m; *ge2 = 100.0 * c2 / (NSTEP - 1);
}

static void run_case(const char *name, double amp_a, double amp_b, double theta, double snr, double cfo)
{
    make_ring(amp_a, amp_b, theta, snr, cfo);
    ref_float();
    fmk_state_t st = { 0, 0, 0 };
    fmk_mrc_block(&st, g_ring, NSTEP, o_lut, g_lut);
    fmk_state_t s1 = { 0, 0, 0 };
    fmk_one_block(&s1, g_ring, NSTEP, 2u, o_one, g_lut);      /* antenna a only */
    o_s8[0] = 0;
    for (int n = 1; n < NSTEP; n++) {
        uint32_t p = g_ring[2 * n - 2], c = g_ring[2 * n];
        o_s8[n] = odji_fm_s8_phase((int16_t)(p & 0xffff), (int16_t)(p >> 16), (int16_t)(c & 0xffff), (int16_t)(c >> 16));
    }
    double rms; int mx; double ge2;
    printf("\n== %s: amp_a=%.0f amp_b=%.0f theta=%.2f SNR=%.0f dB cfo=%.0f kHz\n", name, amp_a, amp_b, theta, snr, cfo / 1e3);
    err_stats(o_lut, o_fq, &rms, &mx, &ge2);
    printf("  LUT-MRC vs float-MRC int8 : rms %.3f codes, max %d, |err|>=2 on %.3f %% of samples\n", rms, mx, ge2);
    printf("  video SNR (dB): float MRC %.2f | float MRC int8 %.2f | LUT-MRC int8 %.2f | LUT ant-a %.2f | fm_s8_ap ant-a %.2f\n",
           snr_db(o_ff), snr_i8(o_fq), snr_i8(o_lut), snr_i8(o_one), snr_i8s(o_s8, PI_F));
}

int main(int argc, char **argv)
{
    /* argv[1] = phase step mapped to code 127, in rad (default pi = FM-S8 contract) */
    if (argc > 1) g_scale = atof(argv[1]);
    int32_t fs_units = (int32_t)lround(g_scale / PI_F * 32768.0);
    printf("LUT bits %u (%u KiB), code 127 == %.3f rad\n", FMK_LUT_BITS, FMK_LUT_SIZE / 1024u, g_scale);
    /* 1. table built with integer CORDIC (what the M7 would run) vs libm atan2 */
    fmk_lut_build(g_lut, fs_units);
    int worst = 0; long diffs = 0;
    int S = (int)FMK_LUT_SIDE, H = S / 2;
    for (int ci = 0; ci < S; ci++) for (int di = 0; di < S; di++) {
        int c = ci >= H ? ci - S : ci, d = di >= H ? di - S : di;
        int ref = (c == 0 && d == 0) ? 0 : q8(atan2((double)c, (double)d));
        int e = abs(g_lut[(ci << FMK_LUT_BITS) | di] - ref);
        if (e == 254) e = 0;     /* -pi vs +pi */
        if (e > worst) worst = e; if (e) diffs++;
    }
    printf("CORDIC-built LUT vs libm: worst |diff| %d code, %ld of %u entries differ\n", worst, diffs, FMK_LUT_SIZE);

    make_video();
    run_case("strong, both antennas equal", 1500, 1500, 1.0, 35, 0);
    run_case("strong, antenna b 3x weaker", 1500, 500, 2.5, 30, 150e3);
    run_case("medium", 300, 250, -1.2, 20, 0);
    run_case("weak (clicks expected)", 40, 30, 0.4, 12, 0);
    run_case("near threshold", 120, 100, 0.0, 9, 0);

    /* 2. host speed, relative only (x64, not the M7) */
    make_ring(1500, 1500, 1.0, 30, 0);
    int reps = 40; clock_t t0 = clock();
    for (int r = 0; r < reps; r++) { fmk_state_t st = { 0, 0, 0 }; fmk_mrc_block(&st, g_ring, NSTEP, o_lut, g_lut); }
    double t_lut = (double)(clock() - t0) / CLOCKS_PER_SEC;
    t0 = clock();
    volatile int sink = 0;
    for (int r = 0; r < reps; r++) {
        for (int n = 1; n < NSTEP; n++) {
            uint32_t p = g_ring[2 * n - 2], c = g_ring[2 * n];
            o_s8[n] = odji_fm_s8_phase((int16_t)(p & 0xffff), (int16_t)(p >> 16), (int16_t)(c & 0xffff), (int16_t)(c >> 16));
        }
        sink += o_s8[reps];
    }
    double t_s8 = (double)(clock() - t0) / CLOCKS_PER_SEC;
    double ns_lut = 1e9 * t_lut / ((double)reps * NSTEP), ns_s8 = 1e9 * t_s8 / ((double)reps * NSTEP);
    printf("\nhost x64 speed (relative only): LUT-MRC two antennas %.2f ns/step, fm_s8_ap one antenna %.2f ns/step\n",
           ns_lut, ns_s8);
    return 0;
}
