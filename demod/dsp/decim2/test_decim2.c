/* SPDX-License-Identifier: AGPL-3.0-or-later
 * test_decim2.c — host harness for the decim2 module (issue #18).
 *
 * The tests need no hardware and no data files: they check the four candidates against known signals
 * (pick-one and the pair average on a known pattern, the half-band on tones in its pass- and stop-band,
 * the two-sample discriminator on a constant-frequency tone) and that every function is deterministic.
 *
 * Build (from the repository root, zig as the C compiler):
 *   python -m ziglang cc -O2 -I demod/dsp/decim2 -o test_decim2 \
 *       demod/dsp/decim2/test_decim2.c demod/dsp/decim2/decim2.c -lm
 * Run: test_decim2
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "decim2.h"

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

#define N 4096   /* complex input samples */

static double amp(const int16_t *v, int m, int skip)
{
    double peak = 0;
    for (int k = skip; k < m; k++) {
        double a = hypot((double)v[2 * k], (double)v[2 * k + 1]);
        if (a > peak) peak = a;
    }
    return peak;
}

static void test_pick1(void)
{
    printf("pick1\n");
    static int16_t in[2 * N], out[2 * N], out2[2 * N];
    for (int k = 0; k < 2 * N; k++) in[k] = (int16_t)((k * 37) % 4096 - 2048);
    int m = decim2_pick1(in, N, out);
    CHECK(m == N / 2, "pick1 returned %d, want %d", m, N / 2);
    for (int k = 0; k < m; k++) {
        CHECK(out[2 * k] == in[4 * k] && out[2 * k + 1] == in[4 * k + 1],
              "pick1 sample %d: got %d,%d want %d,%d", k, out[2 * k], out[2 * k + 1], in[4 * k], in[4 * k + 1]);
    }
    memset(out2, 0, sizeof(out2));
    decim2_pick1(in, N, out2);
    CHECK(memcmp(out, out2, sizeof(out)) == 0, "pick1 is not deterministic");
}

static void test_avg2(void)
{
    printf("avg2\n");
    static int16_t in[2 * N], out[2 * N];
    for (int k = 0; k < 2 * N; k++) in[k] = (int16_t)((k * 53) % 4096 - 2048);
    int m = decim2_avg2(in, N, out);
    CHECK(m == N / 2, "avg2 returned %d, want %d", m, N / 2);
    for (int k = 0; k < m; k++) {
        int s;
        s = in[4 * k] + in[4 * k + 2];
        CHECK(out[2 * k] == (int16_t)((s >= 0) ? (s + 1) / 2 : (s - 1) / 2), "avg2 I sample %d", k);
        s = in[4 * k + 1] + in[4 * k + 3];
        CHECK(out[2 * k + 1] == (int16_t)((s >= 0) ? (s + 1) / 2 : (s - 1) / 2), "avg2 Q sample %d", k);
    }
}

static void test_halfband_coeffs(void)
{
    printf("halfband coefficients\n");
    int sizes[3] = {7, 11, 15};
    for (int s = 0; s < 3; s++) {
        int nt = sizes[s];
        const int16_t *h = decim2_halfband_coeffs(nt);
        CHECK(h != 0, "no coefficients for %d taps", nt);
        if (!h) continue;
        int32_t sum = 0;
        for (int j = 0; j < nt; j++) {
            sum += h[j];
            if (j != (nt - 1) / 2) CHECK(h[j] == h[nt - 1 - j], "%d taps asymmetric at %d", nt, j);
            if (j % 2 == 1 && j != (nt - 1) / 2) CHECK(h[j] == 0, "%d taps: tap %d is not zero (half-band)", nt, j);
        }
        double dc = sum / 32768.0;
        CHECK(dc > 0.96 && dc < 1.04, "%d taps DC gain %.4f outside 1 +- 0.04", nt, dc);
    }
    CHECK(decim2_halfband_coeffs(9) == 0, "coeffs for 9 taps should be 0");
}

static void test_halfband_tones(void)
{
    printf("halfband tones (15 taps)\n");
    static int16_t in[2 * N], out[2 * N];
    const double A = 1500.0;
    /* pass-band tone at 0.1 of the input rate (1.536 MHz at 30.72): must pass */
    for (int k = 0; k < N; k++) {
        double th = 2.0 * 3.14159265358979323846 * 0.1 * k;
        in[2 * k] = (int16_t)lround(A * cos(th));
        in[2 * k + 1] = (int16_t)lround(A * sin(th));
    }
    int m = decim2_halfband(in, N, 15, out);
    double ap = amp(out, m, 16);
    CHECK(ap > A * 0.9 && ap < A * 1.05, "pass-band tone: output peak %.1f, want %.0f..%.0f", ap, A * 0.9, A * 1.05);
    /* stop-band tone at 0.45 of the input rate (13.824 MHz): must be attenuated by 20 dB or more */
    for (int k = 0; k < N; k++) {
        double th = 2.0 * 3.14159265358979323846 * 0.45 * k;
        in[2 * k] = (int16_t)lround(A * cos(th));
        in[2 * k + 1] = (int16_t)lround(A * sin(th));
    }
    decim2_halfband(in, N, 15, out);
    double as = amp(out, m, 16);
    double db = 20.0 * log10((as + 1e-9) / (ap + 1e-9));
    CHECK(db < -20.0, "stop-band tone: attenuation %.1f dB, want below -20 dB", db);
    printf("  pass peak %.1f, stop peak %.1f (%.1f dB)\n", ap, as, db);
}

static void test_disc2(void)
{
    printf("disc2\n");
    static int16_t in[2 * N];
    static int8_t out[N], out2[N];
    const double A = 1500.0, w = 3.14159265358979323846 / 10.0;   /* phase step pi/10 per input sample */
    for (int k = 0; k < N; k++) {
        double th = w * k;
        in[2 * k] = (int16_t)lround(A * cos(th));
        in[2 * k + 1] = (int16_t)lround(A * sin(th));
    }
    int m = decim2_disc2(in, N, out, 127);
    CHECK(m == N / 2 - 1, "disc2 returned %d, want %d", m, N / 2 - 1);
    /* the phase step across two samples is 2w = pi/5 -> 127/5 = 25.4 -> code 25 +- 1 */
    for (int k = 4; k < m - 4; k++) {
        CHECK(out[k] >= 24 && out[k] <= 26, "disc2 sample %d: code %d, want 25 +- 1", k, out[k]);
    }
    memset(out2, 0, sizeof(out2));
    decim2_disc2(in, N, out2, 127);
    CHECK(memcmp(out, out2, sizeof(out)) == 0, "disc2 is not deterministic");
}

int main(void)
{
    test_pick1();
    test_avg2();
    test_halfband_coeffs();
    test_halfband_tones();
    test_disc2();
    printf("test_decim2: %s (%d failed)\n", g_fail ? "FAIL" : "PASS", g_fail);
    return g_fail ? 1 : 0;
}