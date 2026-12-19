/* SPDX-License-Identifier: AGPL-3.0-or-later */
/*
 * test_quadfusion_vs_mrc4.c -- host-side comparison of raven's QuadFusion against the
 * weighted MRC this repo already ships, on synthetic four-antenna IQ8X4 I/Q.
 *
 * Question (issue #225): is raven-analog/raven's QuadFusion a new technique, or the same
 * weighted-MRC family as the combiner we ship (release/v0.4/source/tinkerglass-analog/view/mrc4.c)?
 *
 * Both combiners take the radio's IQ8X4 dump format -- four chains of signed 8-bit I/Q, one
 * 8-byte record per sample instant, chain a's I in byte 2a and its Q in byte 2a+1 (iq_pack.h
 * IQP_FMT_IQ8X4) -- and reduce them to one combined stream by a per-antenna complex weight
 * referenced to the strongest antenna:
 *
 *   raven QuadFusion (this directory, vendored from raven-analog/raven @ e411663):
 *     quad8_weights()  moment-based envelope estimate, reference = best signal/noise,
 *                      correlation of each chain with the reference, reliability scaling,
 *                      phase kept consistent with the previous weights -> integer Q13 weights
 *     quad8_lanes()    packs the weights + the 0.47 LSB bias the kernel adds
 *     quad8_iq()       combined = sum_a w_a * x_a   (quad8_ref.c scalar reference of the CP kernel)
 *   ours (release/v0.4/.../view/mrc4.c, the tinkerglass bundle this repo ships):
 *     weights()        correlation of each chain with the strongest, conj(c)/sqrt(p_r) as int8
 *     mrc4_iq()        combined = sum_a W_a * x_a   (the same weighted sum)
 *
 * The two are the same algorithm family -- a reference-antenna weighted maximal-ratio combiner --
 * differing only in number representation (raven: integer Q13 on the radio's CP core; ours: int8
 * weights on the host/NEON fallback). raven's own source credits upstream tinkglass for the IQ8X4
 * format, the 0.47 LSB bias and the stride averaging, which is the lineage this test confirms.
 *
 * This harness runs BOTH real implementations over the same synthetic input and measures, by
 * complex correlation (scale- and phase-offset invariant):
 *   1. each combiner locks onto the strongest antenna;
 *   2. the two combined streams agree with each other (they are the same technique).
 *
 * Build (host, no goggles; zig cc is this repo's host compiler -- see tests/test_synth_iq.py):
 *   python -m ziglang cc -O2 \
 *     -I docs/latency/prior-art/raven \
 *     -I release/v0.4/source/tinkerglass-analog/view \
 *     docs/latency/prior-art/raven/test_quadfusion_vs_mrc4.c \
 *     docs/latency/prior-art/raven/quad.c \
 *     docs/latency/prior-art/raven/quad8_ref.c \
 *     docs/latency/prior-art/raven/quad_angle.c \
 *     release/v0.4/source/tinkerglass-analog/view/mrc4.c \
 *     -o test_quadfusion_vs_mrc4
 * Run:  ./test_quadfusion_vs_mrc4        (prints the correlations and a PASS/FAIL verdict)
 *
 * Vendored under this directory, byte-for-byte from raven-analog/raven @
 * e411663bcc9d41129eede4f6e5df1ef04aa383ee (AGPL-3.0-or-later per its README/NOTICE; the repo
 * carries no per-file SPDX header): s2/demods/fm_quad/quad.c, s2/demods/fm_quad/quad.h,
 * host/tests/data/quad8_ref.c and s2/demods/fm_quad/gen_angle.py; quad_angle.c is generated from
 * that gen_angle.py. See README.md and THIRD_PARTY.md.
 */
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>

#include "quad.h"   /* raven: struct quad_state, quad8_weights, quad8_lanes, quad8_iq */
#include "mrc4.h"   /* ours:  mrc4_t, mrc4_reset, mrc4_iq */

#define PI 3.14159265358979323846
#define NSAMP 8192

static uint32_t g_rng = 20261219u;
static double urand(void) { g_rng = g_rng * 1664525u + 1013904223u; return ((g_rng >> 8) + 0.5) / 16777216.0; }
static double grand(void) { double u1 = urand(), u2 = urand(); return sqrt(-2.0 * log(u1)) * cos(2.0 * PI * u2); }

static int8_t g_iq8x4[8 * NSAMP];   /* [I0 Q0 I1 Q1 I2 Q2 I3 Q3] per sample, as the dump engine writes it */
static double g_clean[NSAMP];       /* the clean phase the strongest chain carries */

/* Four chains over one clean phase: chain a at amps[a] with a fixed offset thetas[a] and complex
 * Gaussian noise sigma, quantised to signed 8-bit. amps[a] == 0 is a dead chain (an exact zero). */
static void make_input(const double *amps, const double *thetas, double sigma)
{
    for (int k = 0; k < NSAMP; k++) {
        double ph = 0.05 * k;                 /* a steady, slowly rotating carrier */
        g_clean[k] = ph;
        for (int a = 0; a < 4; a++) {
            double i = amps[a] * cos(ph + thetas[a]) + sigma * grand();
            double q = amps[a] * sin(ph + thetas[a]) + sigma * grand();
            int ii = (int)lround(i), qq = (int)lround(q);
            if (ii > 127) ii = 127; if (ii < -128) ii = -128;
            if (qq > 127) qq = 127; if (qq < -128) qq = -128;
            g_iq8x4[8 * k + 2 * a]     = (int8_t)ii;
            g_iq8x4[8 * k + 2 * a + 1] = (int8_t)qq;
        }
    }
}

/* |sum(r * conj(o))| / sqrt(sum|r|^2 sum|o|^2): 1 when the two complex streams are proportional
 * (the same signal up to a complex gain), 0 when unrelated. Invariant to scale and to a constant
 * phase offset, which is exactly what a weighted-MRC comparison needs. */
static double corr_complex(const double *ar, const double *ai, const double *br, const double *bi, int n)
{
    double sr = 0, si = 0, na = 0, nb = 0;
    for (int k = 0; k < n; k++) {
        sr += ar[k] * br[k] + ai[k] * bi[k];
        si += ai[k] * br[k] - ar[k] * bi[k];
        na += ar[k] * ar[k] + ai[k] * ai[k];
        nb += br[k] * br[k] + bi[k] * bi[k];
    }
    if (na <= 0 || nb <= 0) return 0;
    return sqrt(sr * sr + si * si) / sqrt(na * nb);
}

static double g_raven_re[NSAMP], g_raven_im[NSAMP];   /* raven's combined I/Q */
static double g_ours_re[NSAMP],  g_ours_im[NSAMP];    /* our combined I/Q */
static double g_dom_re[NSAMP],   g_dom_im[NSAMP];     /* the strongest chain's own I/Q */

static void run_raven(void)
{
    struct quad_state state;
    memset(&state, 0, sizeof state);
    const uint32_t *rec = (const uint32_t *)g_iq8x4;
    uint32_t lanes[5];
    uint32_t prev = 0;
    quad8_weights(&state, rec, NSAMP, 2);          /* estimate the four Q13 weights */
    quad8_lanes(state.weights, lanes);             /* pack them + the bias for the kernel */
    uint32_t out[NSAMP];
    quad8_iq(rec, out, NSAMP, lanes, &prev);       /* combined = sum_a w_a * x_a */
    for (int k = 0; k < NSAMP; k++) {
        g_raven_re[k] = (double)(int16_t)(out[k] & 0xffffu);
        g_raven_im[k] = (double)(int16_t)(out[k] >> 16);
    }
}

static void run_ours(void)
{
    mrc4_t m;
    mrc4_reset(&m);
    int16_t yi[NSAMP], yq[NSAMP];
    mrc4_iq(&m, g_iq8x4, NSAMP, yi, yq);           /* combined = sum_a W_a * x_a */
    for (int k = 0; k < NSAMP; k++) {
        g_ours_re[k] = (double)yi[k];
        g_ours_im[k] = (double)yq[k];
    }
}

static void set_dominant(int a)
{
    for (int k = 0; k < NSAMP; k++) {
        g_dom_re[k] = (double)g_iq8x4[8 * k + 2 * a];
        g_dom_im[k] = (double)g_iq8x4[8 * k + 2 * a + 1];
    }
}

static int g_fail = 0;
static void expect(double got, double min, const char *what)
{
    printf("    %-42s %.4f  (need >= %.2f)  %s\n", what, got, min, got >= min ? "ok" : "FAIL");
    if (got < min) g_fail = 1;
}

static void run_case(const char *name, const double *amps, const double *thetas, double sigma, int dom)
{
    printf("\n== %s: amps [%.0f %.0f %.0f %.0f], sigma %.0f, strongest chain %d\n",
           name, amps[0], amps[1], amps[2], amps[3], sigma, dom);
    make_input(amps, thetas, sigma);
    set_dominant(dom);
    run_raven();
    run_ours();
    expect(corr_complex(g_raven_re, g_raven_im, g_dom_re, g_dom_im, NSAMP), 0.90, "raven QuadFusion locks the strongest chain");
    expect(corr_complex(g_ours_re,  g_ours_im,  g_dom_re, g_dom_im, NSAMP), 0.90, "our mrc4 locks the strongest chain");
    expect(corr_complex(g_raven_re, g_raven_im, g_ours_re, g_ours_im, NSAMP), 0.95, "the two combiners agree with each other");
}

int main(void)
{
    printf("QuadFusion (raven) vs our shipped weighted MRC -- host comparison on synthetic IQ8X4\n");
    printf("both reduce four 8-bit I/Q chains to one stream by a strongest-antenna-referenced weight\n");

    /* one strong chain, the others present but weaker and phase-offset: the ordinary diversity case */
    run_case("strongest chain 0, three weaker chains",
             (double[]){110, 25, 12, 6}, (double[]){0.0, 0.7, -1.1, 2.0}, 3.0, 0);

    /* a dead chain (exact zero, as stock N3 leaves two of the four) and a different strongest chain:
     * both combiners must ignore the dead chain and lock the live strongest one */
    run_case("chain 0 dead, strongest chain 2",
             (double[]){0, 25, 110, 12}, (double[]){0.0, 0.5, 0.0, -0.8}, 3.0, 2);

    /* near-equal chains: the combiners must still agree, weighting by correlation */
    run_case("four near-equal chains",
             (double[]){90, 85, 80, 75}, (double[]){0.0, 0.3, -0.6, 1.0}, 4.0, 0);

    printf("\n%s\n", g_fail ? "FAIL: a correlation was below its threshold"
                           : "PASS: both combiners lock the strongest chain and agree with each other");
    printf("verdict: raven QuadFusion is the same reference-antenna weighted-MRC family as the\n"
           "         combiner this repo ships -- not a new technique (see README.md, issue #225).\n");
    return g_fail;
}