/* SPDX-License-Identifier: AGPL-3.0-or-later
 * Offline bench for issue #92: synthetic NTSC 75 % colour bars (SMPTE 170M levels, 20 IRE burst on -U) at 15.36 MS/s,
 * prefix-summed as the daemon keeps them; the burst phasor is measured as colour_burst does (a locked PLL), then
 * every row is rendered by the reference (PR #93), half-rate (PR #114) and fast variants and compared.
 *
 *   bench [--iters N] [--ppm P] [--noise CODES] [--seed S]
 *
 * Prints: byte differences fast vs reference, per-bar hue error of each variant against BT.601, ns per row
 * (whole render and per section). Pure PC code; nothing here talks to a device.
 */
#include "colour_kernel.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define FS 15360000u
static const double FSC = 3579545.45;

typedef struct { double y_ire, c_pp_ire, ph_deg; double r, g, b; } bar_t;
/* SMPTE 75 % bars (7.5 IRE setup): luma IRE, chroma p-p IRE, chroma phase relative to +U (burst at 180 deg) */
static const bar_t BARS[7] = {
    {76.9,  0.0,   0.0, .75, .75, .75},   /* grey   */
    {69.0, 62.1, 167.1, .75, .75, 0.0},   /* yellow */
    {56.1, 87.7, 283.5, 0.0, .75, .75},   /* cyan   */
    {48.2, 81.9, 240.7, 0.0, .75, 0.0},   /* green  */
    {36.2, 81.9,  60.7, .75, 0.0, .75},   /* magenta*/
    {28.2, 87.7, 103.5, .75, 0.0, 0.0},   /* red    */
    {15.4, 62.1, 347.1, 0.0, 0.0, .75},   /* blue   */
};
static const char *BAR_NAME[7] = {"grey", "yellow", "cyan", "green", "magenta", "red", "blue"};

static double now_ns(void)
{
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec * 1e9 + (double)t.tv_nsec;
}
static uint32_t rng = 1u;
static double gauss(void)
{
    double s = 0; for (int i = 0; i < 12; i++) { rng = rng * 1664525u + 1013904223u; s += (double)(rng >> 8) / 16777216.0; }
    return s - 6.0;
}

int main(int argc, char **argv)
{
    int iters = 200, one = -1; double ppm = 20.0, noise = 0.0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--iters") && i + 1 < argc) iters = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--ppm") && i + 1 < argc) ppm = atof(argv[++i]);
        else if (!strcmp(argv[i], "--noise") && i + 1 < argc) noise = atof(argv[++i]);
        else if (!strcmp(argv[i], "--seed") && i + 1 < argc) rng = (uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i], "--one") && i + 1 < argc) one = atoi(argv[++i]);   /* 0 ref, 1 half, 2 fast */
        else { fprintf(stderr, "usage: bench [--iters N] [--ppm P] [--noise CODES] [--seed S]\n"); return 2; }
    }
    static ck_state_t st;
    ck_geometry(&st, FS);
    st.base = 0;

    /* signal: codes per IRE so a 40 IRE sync is 48 codes; blank at 0. VTX subcarrier off by ppm (free crystal). */
    const double cpi = 1.2, blank = 0.0, us = st.us;
    const double Lsamp = st.Ln;                     /* samples per line (non-integer) */
    const int lines = one >= 0 ? 40 : 262;   /* --one: render a single row once (instruction traces) */
    const uint32_t N = (uint32_t)(Lsamp * (lines + 2)) + 4096;
    if (N >= CK_RING) { fprintf(stderr, "ring too small\n"); return 1; }
    uint32_t *pre = calloc(CK_RING, sizeof *pre);
    const double e_off = 100.37;                    /* first sync edge, a non-integer sample position */
    const double wsc = 2.0 * M_PI * FSC * (1.0 + ppm * 1e-6) / (double)FS;
    uint32_t acc = 0;
    for (uint32_t k = 0; k < N; k++) {
        double lpos = ((double)k - e_off) / Lsamp;
        int ln = (int)floor(lpos);
        double t = ((double)k - e_off - (double)ln * Lsamp) / us;   /* us from this line's sync edge */
        double ire = 0.0;
        if (ln >= 0) {
            if (t < 4.7) ire = -40.0;
            else if (t >= 5.3 && t < 7.8) ire = 10.0 * sin(wsc * (double)k + M_PI);         /* burst on -U */
            else if (t >= 9.5 && t < 62.1) {
                int bi = (int)((t - 9.5) / (52.6 / 7.0)); if (bi > 6) bi = 6;
                const bar_t *b = &BARS[bi];
                ire = b->y_ire + 0.5 * b->c_pp_ire * sin(wsc * (double)k + b->ph_deg * M_PI / 180.0);
            }
        }
        double v = blank + cpi * ire + (noise > 0 ? noise * gauss() : 0.0);
        int32_t code = (int32_t)lrint(v);
        acc += (uint32_t)code;
        pre[k & CK_MASK] = acc;
    }
    st.pre = pre;

    /* one locked burst phasor per line (what colour_burst's PLL converges to on a clean signal) */
    const float sh = (float)(40.0 * cpi), inv_span = 1.0f / (2.5f * sh);
    static uint8_t out_ref[262][CK_W], out_fast[262][CK_W], out_half[262][CK_W], out_true[262][CK_W];
    double e_line[262];
    float pc[262], ps[262];
    for (int l = 0; l < lines; l++) {
        double e = e_off + l * Lsamp;
        uint64_t fe = (uint64_t)floor(e);
        uint64_t k0 = fe + (uint64_t)(int32_t)(5.3 * us), k1 = fe + (uint64_t)(int32_t)(7.8 * us);
        double ac = 0, as = 0; int cn = 0;
        for (uint64_t k = k0; k < k1; k++) {
            double ph = 2.0 * M_PI * (double)(((k % st.sc_q) * st.sc_p) % st.sc_q) / (double)st.sc_q;
            float v = ((float)(int32_t)(pre[k & CK_MASK] - pre[(k - 1) & CK_MASK]) - (float)blank) * inv_span;
            ac += v * cos(ph); as += v * sin(ph); cn++;
        }
        pc[l] = (float)(2.0 * ac / cn); ps[l] = (float)(-2.0 * as / cn);
        e_line[l] = e;
    }
    st.c_sat = 1.0f; st.c_inv_span = inv_span; st.fsc_dphi = 0.0f;
    if (one >= 0) {
        const int l = 30;
        st.pll_c = pc[l]; st.pll_s = ps[l];
        float a = sqrtf(pc[l] * pc[l] + ps[l] * ps[l]);
        st.ref_c = -pc[l] / a; st.ref_s = -ps[l] / a;
        if (one == 0) ck_render_ref(&st, e_line[l]);
        else if (one == 1) ck_render_half(&st, e_line[l]);
        else ck_render_fast(&st, e_line[l]);
        unsigned h = 0; for (int x = 0; x < CK_W; x++) h = h * 31u + st.uv[x];
        printf("one row, variant %d, uv hash %08x\n", one, h);
        free(pre);
        return 0;
    }
    const int r0 = 20, r1 = 260;                      /* rows rendered: NTSC field lines 21..260 */
#define SETLINE(l) do { st.pll_c = pc[l]; st.pll_s = ps[l]; float a_ = sqrtf(pc[l]*pc[l] + ps[l]*ps[l]); \
                        st.ref_c = -pc[l] / a_; st.ref_s = -ps[l] / a_; } while (0)

    for (int l = r0; l < r1; l++) {
        SETLINE(l);
        ck_render_ref(&st, e_line[l]);  memcpy(out_ref[l], st.uv, CK_W);
        ck_render_fast(&st, e_line[l]); memcpy(out_fast[l], st.uv, CK_W);
        ck_render_half(&st, e_line[l]); memcpy(out_half[l], st.uv, CK_W);
        ck_render_truth(&st, e_line[l]); memcpy(out_true[l], st.uv, CK_W);
    }
    /* 1. equivalence */
    long ndiff = 0, ntot = 0; int maxd = 0;
    for (int l = r0; l < r1; l++)
        for (int x = 0; x < CK_W; x++) {
            int d = abs((int)out_ref[l][x] - (int)out_fast[l][x]);
            ndiff += d != 0; ntot++; if (d > maxd) maxd = d;
        }
    printf("fast vs ref (PR #93 order): %ld of %ld bytes differ (%.4f %%), max |diff| %d code\n",
           ndiff, ntot, 100.0 * ndiff / ntot, maxd);
    long dt[3] = {0, 0, 0}, sa[3] = {0, 0, 0}; int mt[3] = {0, 0, 0};
    for (int l = r0; l < r1; l++)
        for (int x = 0; x < CK_W; x++) {
            int d0 = abs((int)out_ref[l][x] - (int)out_true[l][x]), d1 = abs((int)out_fast[l][x] - (int)out_true[l][x]);
            int d2 = abs((int)out_half[l][x] - (int)out_true[l][x]);
            dt[0] += d0 != 0; dt[1] += d1 != 0; dt[2] += d2 != 0;
            if (d0 > mt[0]) mt[0] = d0;
            if (d1 > mt[1]) mt[1] = d1;
            if (d2 > mt[2]) mt[2] = d2;
            sa[0] += d0; sa[1] += d1; sa[2] += d2;
        }
    printf("vs double-precision truth: ref %.3f %% bytes off (max %d) | fast %.3f %% (max %d) | half %.3f %% (max %d)\n",
           100.0 * dt[0] / ntot, mt[0], 100.0 * dt[1] / ntot, mt[1], 100.0 * dt[2] / ntot, mt[2]);
    printf("mean |diff| vs truth (codes): ref %.4f, fast %.4f, half %.4f\n",
           (double)sa[0] / ntot, (double)sa[1] / ntot, (double)sa[2] / ntot);
    ndiff = dt[1]; maxd = mt[1];

    /* 2. per-bar hue / saturation against BT.601 (full-range Cb/Cr from the bar's RGB), bar centres only */
    printf("%-8s %9s | %8s %8s | %8s %8s\n", "bar", "want hue", "ref err", "ref sat", "half err", "half sat");
    double worst_ref = 0, worst_half = 0, sum_ref = 0, sum_half = 0; int nb = 0;
    for (int bi = 1; bi < 7; bi++) {
        const bar_t *b = &BARS[bi];
        double Y = 0.299 * b->r + 0.587 * b->g + 0.114 * b->b;
        double wcb = 0.564 * (b->b - Y) * 255.0, wcr = 0.713 * (b->r - Y) * 255.0;
        double wh = atan2(wcr, wcb) * 180.0 / M_PI, wm = hypot(wcb, wcr);
        int xa = (int)((bi + 0.25) * CK_W / 7.0) & ~1, xb = (int)((bi + 0.75) * CK_W / 7.0) & ~1;
        double cr[2] = {0, 0}, cb[2] = {0, 0}; int cnt = 0;
        for (int l = r0; l < r1; l++)
            for (int x = xa; x < xb; x += 2) {
                cb[0] += out_ref[l][x] - 128.0; cr[0] += out_ref[l][x + 1] - 128.0;
                cb[1] += out_half[l][x] - 128.0; cr[1] += out_half[l][x + 1] - 128.0; cnt++;
            }
        double he[2], sat[2];
        for (int v = 0; v < 2; v++) {
            double h = atan2(cr[v] / cnt, cb[v] / cnt) * 180.0 / M_PI;
            he[v] = remainder(h - wh, 360.0);
            sat[v] = hypot(cb[v] / cnt, cr[v] / cnt) / wm;
        }
        printf("%-8s %8.1f° | %+7.2f° %8.3f | %+7.2f° %8.3f\n", BAR_NAME[bi], wh, he[0], sat[0], he[1], sat[1]);
        if (fabs(he[0]) > worst_ref) worst_ref = fabs(he[0]);
        if (fabs(he[1]) > worst_half) worst_half = fabs(he[1]);
        sum_ref += fabs(he[0]); sum_half += fabs(he[1]); nb++;
    }
    printf("hue |err|: ref mean %.2f° worst %.2f°, half mean %.2f° worst %.2f°\n",
           sum_ref / nb, worst_ref, sum_half / nb, worst_half);

    /* 3. timing: whole render, then per section */
    double best[3] = {1e30, 1e30, 1e30};
    for (int rep = 0; rep < 5; rep++) {
        for (int v = 0; v < 3; v++) {
            double t0 = now_ns();
            for (int it = 0; it < iters; it++)
                for (int l = r0; l < r1; l++) {
                    SETLINE(l);
                    if (v == 0) ck_render_ref(&st, e_line[l]);
                    else if (v == 1) ck_render_half(&st, e_line[l]);
                    else ck_render_fast(&st, e_line[l]);
                }
            double ns = (now_ns() - t0) / ((double)iters * (r1 - r0));
            if (ns < best[v]) best[v] = ns;
        }
    }
    printf("ns per row (best of 5): ref %.0f, half %.0f (%+.1f %%), fast %.0f (%+.1f %%)\n",
           best[0], best[1], 100.0 * (best[1] / best[0] - 1.0), best[2], 100.0 * (best[2] / best[0] - 1.0));
    ck_prof_t pr = {0, 0, 0}, pf = {0, 0, 0};
    for (int it = 0; it < iters; it++)
        for (int l = r0; l < r1; l++) { SETLINE(l); ck_render_ref_prof(&st, e_line[l], &pr); ck_render_fast_prof(&st, e_line[l], &pf); }
    double nr = (double)iters * (r1 - r0);
    printf("sections ns/row  ref: gather %.0f pixel %.0f box %.0f | fast: gather %.0f pixel %.0f box %.0f\n",
           pr.gather / nr, pr.pixel / nr, pr.box / nr, pf.gather / nr, pf.pixel / nr, pf.box / nr);
    free(pre);
    return ndiff * 100 > ntot || maxd > 1;    /* fail if the fast render is off the double-precision truth in more
                                                  than 1 % of the bytes, or anywhere by more than 1 code */
}
