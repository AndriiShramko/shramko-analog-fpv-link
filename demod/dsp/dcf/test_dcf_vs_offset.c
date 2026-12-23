/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* test_dcf_vs_offset.c -- side-by-side of the two DC-offset trackers this repo now carries:
 *
 *   s2_dcf   (vendored from OpenN3Display, GPL-3.0-or-later) -- a complex DC tracker by chord fit
 *             that runs on the raw I/Q in the radio hook's I/Q domain. It is built to follow the
 *             radio's DC, which jumps twice per 1 ms subframe.
 *   offset.c (ours, AGPL-3.0-or-later, release/v0.4 tinkerglass-analog view) -- the receiver's
 *             residual DC offset measured out of the *phase* bytes by a third-difference least
 *             squares fit, at the view stage after the radio's own correction. It follows a slowly
 *             varying residual, not the radio's fast steps.
 *
 * Both follow the same physical quantity -- the receiver's DC offset -- but they sit at different
 * stages and in different domains, so this host test runs each over the synthetic signal it is
 * built for and prints the comparison; see README.md in this directory.
 *
 * Build (zig cc, from the repo root):
 *   python -m ziglang cc -O2 -I demod/dsp/dcf -I release/v0.4/source/tinkerglass-analog/view \
 *       -o build_dcf_vs_offset.exe demod/dsp/dcf/test_dcf_vs_offset.c \
 *       release/v0.4/source/tinkerglass-analog/view/offset.c -lm
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "offset.h"
#include "s2_dcf.h"

#define TWO_PI 6.283185307179586
#define N      122880          /* ~8 ms at 15.36 MSPS */
#define AMP    860.0           /* carrier radius, LSB */
#define SEG    512
/* constant DC for the offset.c scenario, as a fraction of the carrier radius */
#define DCFR   0.0465          /* 40 / 860 */
#define DCFI  (-0.0349)        /* -30 / 860 */

static uint32_t iq[N];         /* scenario A: DC centre stepping 2x/ms (the radio's DC) */
static uint8_t  ph[N];         /* scenario A phase bytes */
static uint8_t  phc[N];        /* scenario B phase bytes: constant DC, same phase rotation */
static double   dcx[N], dcy[N];
static uint32_t rs = 99u;

static double uni(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs / 4294967296.0; }

static void gen(void)
{
    double phi = 0.0, hx = 20.0, hy = -15.0, sx = 0.0, sy = 0.0;
    const double bci = DCFR * AMP, bci_q = DCFI * AMP;   /* constant DC for scenario B */
    rs = 99u;
    for (int k = 0; k < N; k++) {
        const int ms = k % 15360;
        if (ms == 32 || ms == 4685) {                 /* the radio's two DC steps per ms */
            const double a = uni() * TWO_PI, s = 0.5 * 0.5 * AMP;
            sx = 0.5 * s * cos(a); sy = 0.5 * s * sin(a);
            hx = 20.0 + sx; hy = -15.0 + sy;
        }
        sx *= 1.0 - 1.0 / 700.0; sy *= 1.0 - 1.0 / 700.0;
        dcx[k] = hx + sx; dcy[k] = hy + sy;
        phi += 0.25 + 0.30 * sin(k * 0.0007);         /* ~0.25 rad/sample, as measured on s8_1.iq */
        const double I = dcx[k] + AMP * cos(phi), Q = dcy[k] + AMP * sin(phi);
        iq[k] = (uint32_t)(uint16_t)(int16_t)lround(I) | ((uint32_t)(uint16_t)(int16_t)lround(Q) << 16);
        ph[k] = (uint8_t)((int)lround(atan2(Q, I) * 256.0 / TWO_PI) & 0xff);
        const double Ic = bci + AMP * cos(phi), Qc = bci_q + AMP * sin(phi);
        phc[k] = (uint8_t)((int)lround(atan2(Qc, Ic) * 256.0 / TWO_PI) & 0xff);
    }
}

static int cmp_d(const void *a, const void *b) { double x = *(const double *)a, y = *(const double *)b; return (x > y) - (x < y); }

int main(void)
{
    gen();

    /* ---- scenario A, s2_dcf: I/Q-domain chord-fit DC tracker on the stepping radio DC ---- */
    int32_t i10 = 20 << 10, q10 = -(15 << 10);
    uint32_t ma = 0u, idle = 0u;
    double *err = malloc(sizeof(double) * (N / SEG));
    int ne = 0;
    for (int k = 0; k < N; k += SEG) {
        const uint32_t d = dcf_update(iq + k, 1u, SEG, DCF_LONG, &i10, &q10, &ma, &idle);
        if (k < 2048) continue;                       /* let it settle first */
        err[ne++] = hypot((int16_t)(d & 0xffffu) - dcx[k], (int16_t)(d >> 16) - dcy[k]) / AMP;
    }
    qsort(err, (size_t)ne, sizeof(err[0]), cmp_d);
    const double dcf_med = err[ne / 2], dcf_p90 = err[(int)(0.90 * (ne - 1))];

    /* ---- scenario A, naive mean over the same I/Q: the estimator a chord fit replaces ---- */
    double *merr = malloc(sizeof(double) * (N / SEG));
    int mn = 0;
    for (int k = 2048; k + SEG <= N; k += SEG) {
        double si = 0, sq = 0;
        for (int j = 0; j < SEG; j++) { si += (int16_t)(iq[k + j] & 0xffffu); sq += (int16_t)(iq[k + j] >> 16); }
        merr[mn++] = hypot(si / SEG - dcx[k], sq / SEG - dcy[k]) / AMP;
    }
    qsort(merr, (size_t)mn, sizeof(merr[0]), cmp_d);
    const double mean_med = merr[mn / 2], mean_p90 = merr[(int)(0.90 * (mn - 1))];

    /* ---- scenario B, offset.c: phase-domain third-difference LSQ on a constant DC ---- */
    float od[2] = {0.0f, 0.0f};
    for (int k = 0; k < N; k += OFFSET_BLOCK) {
        const int n = (N - k < OFFSET_BLOCK) ? N - k : OFFSET_BLOCK;
        offset_remove(phc + k, n, 0, 1, od);
    }
    const double off_err = hypot(od[0] - DCFR, od[1] - DCFI);

    printf("== s2_dcf (I/Q chord fit) vs offset.c (phase third-difference LSQ) ==\n");
    printf("scenario A: synthetic FM carrier, radius %.0f LSB, DC centre stepping 2x/ms, phase ~0.25 rad/sample\n", AMP);
    printf("  s2_dcf   DC-tracking error: median %.4f R, p90 %.4f R\n", dcf_med, dcf_p90);
    printf("  naive mean DC error:        median %.4f R, p90 %.4f R\n", mean_med, mean_p90);
    printf("scenario B: same carrier, constant DC offset c/A = (%.4f, %.4f)\n", DCFR, DCFI);
    printf("  offset.c estimated offset:  re=%.4f im=%.4f  (err %.4f of the radius)\n", od[0], od[1], off_err);
    printf("domains: s2_dcf follows the radio's fast I/Q DC at the hook; offset.c removes the slow\n");
    printf("         residual from the phase bytes at the view stage. Complementary, not interchangeable.\n");

    int fails = 0;
    if (!(dcf_med < 0.05)) { printf("FAIL: s2_dcf median error %.4f R >= 0.05\n", dcf_med); fails++; }
    if (!(mean_med > dcf_med)) { printf("FAIL: naive mean (%.4f) not worse than chord fit (%.4f)\n", mean_med, dcf_med); fails++; }
    if (!(off_err < 0.05)) { printf("FAIL: offset.c offset error %.4f >= 0.05\n", off_err); fails++; }
    if (fails) return 1;
    printf("dcf_vs_offset: all checks passed\n");
    free(err); free(merr);
    return 0;
}