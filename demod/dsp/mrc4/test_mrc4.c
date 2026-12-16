/* SPDX-License-Identifier: AGPL-3.0-or-later
 * test_mrc4.c — host harness for the mrc4 module (issue #189), the port of the
 * tinkglass cp_mrc4.h weighted 4-antenna MRC. Synthetic 4-antenna 8-bit I/Q only:
 * no hardware and no data files are needed.
 *
 * The tests check the properties the port has to keep:
 *   - the reference antenna is the strongest one and the weights follow the running
 *     correlation with it (a correlated antenna outweighs a noise-only antenna);
 *   - the integer weight budget sum |W| <= MRC4_W_SUM is respected;
 *   - with the four antennas spread over 0/90/180/270 degrees an equal-gain sum
 *     cancels the signal, while the weighted MRC pulls every antenna onto the
 *     reference and keeps it — the weighted combiner must win by a wide margin;
 *   - degenerate inputs (pure noise, a single sample, all-clipped full scale) do not
 *     crash and report a sane peak.
 *
 * Build (from the repository root, zig as the C compiler):
 *   python -m ziglang cc -O2 -I demod/dsp/mrc4 -o test_mrc4 demod/dsp/mrc4/test_mrc4.c -lm
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "mrc4.h"

static int g_fail = 0;

#define CHECK(cond, ...)                                                        \
    do {                                                                        \
        if (!(cond)) {                                                          \
            printf("  FAIL: ");                                                 \
            printf(__VA_ARGS__);                                                \
            printf("\n");                                                       \
            g_fail++;                                                           \
        }                                                                       \
    } while (0)

static const double TWO_PI = 6.28318530717958647692;

/* ------------------------------------------------------------------ */
/* synthetic 4-antenna generator (stride 2: two uint32 words/sample)  */
/* ------------------------------------------------------------------ */

/* buf[2k], buf[2k+1] hold sample k as [I0,Q0,I1,Q1] and [I2,Q2,I3,Q3] (int8).
 * Antenna a carries gain[a]*e^{j(th+rot[a])} plus uniform noise of half-width noise[a]. */
static void gen(uint32_t *buf, int n, const double *rot, const int *gain, const int *noise, unsigned seed)
{
    srand(seed);
    for (int k = 0; k < n; k++) {
        double th = TWO_PI * k / 64.0;
        int8_t I[4], Q[4];
        for (int a = 0; a < 4; a++) {
            double ph = th + rot[a];
            int ni = noise[a] ? (rand() % (2 * noise[a] + 1)) - noise[a] : 0;
            int nq = noise[a] ? (rand() % (2 * noise[a] + 1)) - noise[a] : 0;
            int ii = (int)lround(gain[a] * cos(ph)) + ni;
            int qi = (int)lround(gain[a] * sin(ph)) + nq;
            if (ii > 127) ii = 127;
            if (ii < -128) ii = -128;
            if (qi > 127) qi = 127;
            if (qi < -128) qi = -128;
            I[a] = (int8_t)ii;
            Q[a] = (int8_t)qi;
        }
        buf[2 * k]     = (uint32_t)(uint8_t)I[0] | ((uint32_t)(uint8_t)Q[0] << 8) |
                         ((uint32_t)(uint8_t)I[1] << 16) | ((uint32_t)(uint8_t)Q[1] << 24);
        buf[2 * k + 1] = (uint32_t)(uint8_t)I[2] | ((uint32_t)(uint8_t)Q[2] << 8) |
                         ((uint32_t)(uint8_t)I[3] << 16) | ((uint32_t)(uint8_t)Q[3] << 24);
    }
}

static void unpack(const uint32_t *x, int8_t I[4], int8_t Q[4])
{
    I[0] = (int8_t)x[0];       Q[0] = (int8_t)(x[0] >> 8);
    I[1] = (int8_t)(x[0] >> 16); Q[1] = (int8_t)(x[0] >> 24);
    I[2] = (int8_t)x[1];       Q[2] = (int8_t)(x[1] >> 8);
    I[3] = (int8_t)(x[1] >> 16); Q[3] = (int8_t)(x[1] >> 24);
}

/* ------------------------------------------------------------------ */
/* SNR of a combiner output against the known clean signal shape      */
/* ------------------------------------------------------------------ */

/* Fits y ~= K*s (complex K, DC removed on both) by least squares and returns
 * 10*log10(signal power / residual power) in dB. The fit absorbs any constant
 * scale and phase, so only the combiner's noise handling is measured. */
static double fit_snr_db(const double *y_re, const double *y_im, int n,
                         const double *s_re, const double *s_im)
{
    double my_re = 0, my_im = 0, ms_re = 0, ms_im = 0;
    for (int k = 0; k < n; k++) { my_re += y_re[k]; my_im += y_im[k]; ms_re += s_re[k]; ms_im += s_im[k]; }
    my_re /= n; my_im /= n; ms_re /= n; ms_im /= n;
    double num_re = 0, num_im = 0, den = 0;
    for (int k = 0; k < n; k++) {
        double yr = y_re[k] - my_re, yi = y_im[k] - my_im;
        double sr = s_re[k] - ms_re, si = s_im[k] - ms_im;
        num_re += yr * sr + yi * si;
        num_im += yr * si - yi * sr;
        den += sr * sr + si * si;
    }
    if (den <= 0) return -999.0;
    double Kr = num_re / den, Ki = num_im / den;
    double sig = 0, res = 0;
    for (int k = 0; k < n; k++) {
        double yr = y_re[k] - my_re, yi = y_im[k] - my_im;
        double sr = s_re[k] - ms_re, si = s_im[k] - ms_im;
        double gr = Kr * sr - Ki * si, gi = Kr * si + Ki * sr;
        double dr = yr - gr, di = yi - gi;
        sig += gr * gr + gi * gi;
        res += dr * dr + di * di;
    }
    if (res <= 0) return 999.0;
    return 10.0 * log10(sig / res);
}

/* ------------------------------------------------------------------ */
/* test 1: the reference is the strongest antenna; weights follow correlation */
/* ------------------------------------------------------------------ */

static void test_weights_track_correlation(void)
{
    printf("test_weights_track_correlation\n");
    enum { N = 4096 };
    static uint32_t buf[2 * N];
    double rot[4] = { 0, 0, 0, 0 };
    int gain[4]  = { 100, 50, 0, 0 };   /* ant0 strong, ant1 half, ant2/3 no signal */
    int noise[4] = { 2, 2, 20, 20 };    /* ant2/3 noise only */
    gen(buf, N, rot, gain, noise, 1u);
    mrc4_t m;
    mrc4_reset(&m);
    int8_t W[8];
    int32_t b[2];
    mrc4_weights(&m, buf, N, 2, 0, W, b);
    int mag0 = abs(W[0]) + abs(W[1]);
    int mag1 = abs(W[2]) + abs(W[3]);
    int mag2 = abs(W[4]) + abs(W[5]);
    int mag3 = abs(W[6]) + abs(W[7]);
    int sum = 0;
    for (int j = 0; j < 8; j++) sum += abs(W[j]);
    printf("  ref=%d  |W| ant0=%d ant1=%d ant2=%d ant3=%d  sum|W|=%d\n", m.ref, mag0, mag1, mag2, mag3, sum);
    CHECK(m.ref == 0, "reference must be the strongest antenna 0, got %d", m.ref);
    CHECK(mag0 > mag1, "correlated antenna 0 must outweigh antenna 1 (%d vs %d)", mag0, mag1);
    CHECK(mag0 > mag2 && mag0 > mag3, "the correlated antenna must outweigh the noise-only antennas");
    CHECK(sum <= MRC4_W_SUM, "sum |W| = %d must respect the integer budget %d", sum, MRC4_W_SUM);
}

/* ------------------------------------------------------------------ */
/* test 2: weighted MRC beats an equal-gain sum when the phases are spread */
/* ------------------------------------------------------------------ */

static void test_weighted_beats_equalgain(void)
{
    printf("test_weighted_beats_equalgain\n");
    enum { N = 8192 };
    static uint32_t buf[2 * N];
    static uint8_t out[2 * N];
    static double s_re[N], s_im[N], y_re[N], y_im[N], e_re[N], e_im[N];
    double rot[4] = { 0.0, TWO_PI * 0.25, TWO_PI * 0.5, TWO_PI * 0.75 };  /* 0/90/180/270 deg */
    int gain[4]  = { 60, 60, 60, 60 };
    int noise[4] = { 4, 4, 4, 4 };
    gen(buf, N, rot, gain, noise, 7u);

    mrc4_t m;
    mrc4_reset(&m);
    uint32_t peak = mrc4_run(&m, buf, N, 2, 0 /*dc*/, 0 /*up*/, 100 /*fg_top4*/, out, NULL, NULL);

    for (int k = 0; k < N; k++) {
        s_re[k] = cos(TWO_PI * k / 64.0);
        s_im[k] = sin(TWO_PI * k / 64.0);
        y_re[k] = (int8_t)out[2 * k];
        y_im[k] = (int8_t)out[2 * k + 1];
        int8_t I[4], Q[4];
        unpack(buf + 2 * k, I, Q);
        e_re[k] = (double)(I[0] + I[1] + I[2] + I[3]);   /* equal-gain: plain sum */
        e_im[k] = (double)(Q[0] + Q[1] + Q[2] + Q[3]);
    }
    double snr_w = fit_snr_db(y_re, y_im, N, s_re, s_im);
    double snr_e = fit_snr_db(e_re, e_im, N, s_re, s_im);
    printf("  peak=%u  SNR weighted=%.1f dB  equal-gain=%.1f dB\n", peak, snr_w, snr_e);
    CHECK(snr_w > snr_e + 6.0,
          "weighted MRC (%.1f dB) must beat the equal-gain sum (%.1f dB) by >6 dB with spread phases",
          snr_w, snr_e);
}

/* ------------------------------------------------------------------ */
/* test 3: degenerate inputs do not crash and report a sane peak       */
/* ------------------------------------------------------------------ */

static void test_edge_cases(void)
{
    printf("test_edge_cases\n");
    enum { N = 1024 };
    static uint32_t buf[2 * N];
    static uint8_t out[2 * N];
    double rot[4] = { 0, 0, 0, 0 };
    int gain[4]  = { 0, 0, 0, 0 };
    int noise[4] = { 30, 30, 30, 30 };

    gen(buf, N, rot, gain, noise, 3u);   /* pure noise, no signal */
    mrc4_t m;
    mrc4_reset(&m);
    uint32_t peak = mrc4_run(&m, buf, N, 2, 0, 0, 100, out, NULL, NULL);
    printf("  pure noise: peak=%u (no crash)\n", peak);
    CHECK(peak <= (127u << 4), "pure-noise peak=%u out of the 127<<4 range", peak);

    gen(buf, 1, rot, gain, noise, 4u);   /* a single sample */
    mrc4_reset(&m);
    peak = mrc4_run(&m, buf, 1, 2, 0, 0, 100, out, NULL, NULL);
    printf("  single sample: peak=%u (no crash)\n", peak);
    CHECK(peak <= (127u << 4), "single-sample peak=%u out of range", peak);

    for (int k = 0; k < N; k++) {        /* all-clipped full scale */
        int8_t I[4] = { 127, -128, 127, -128 }, Q[4] = { -128, 127, -128, 127 };
        buf[2 * k]     = (uint32_t)(uint8_t)I[0] | ((uint32_t)(uint8_t)Q[0] << 8) |
                         ((uint32_t)(uint8_t)I[1] << 16) | ((uint32_t)(uint8_t)Q[1] << 24);
        buf[2 * k + 1] = (uint32_t)(uint8_t)I[2] | ((uint32_t)(uint8_t)Q[2] << 8) |
                         ((uint32_t)(uint8_t)I[3] << 16) | ((uint32_t)(uint8_t)Q[3] << 24);
    }
    mrc4_reset(&m);
    peak = mrc4_run(&m, buf, N, 2, 0, 0, 100, out, NULL, NULL);
    printf("  all-clipped: peak=%u (no crash)\n", peak);
    /* the pattern contains -128, whose magnitude is 128, so the peak is 128<<4 */
    CHECK(peak == (128u << 4), "all-clipped peak must be 128<<4=%u (|-128|), got %u", 128u << 4, peak);
}

/* ------------------------------------------------------------------ */

int main(void)
{
    test_weights_track_correlation();
    test_weighted_beats_equalgain();
    test_edge_cases();
    if (g_fail == 0) {
        printf("all mrc4 tests passed\n");
        return 0;
    }
    printf("%d check(s) failed\n", g_fail);
    return 1;
}