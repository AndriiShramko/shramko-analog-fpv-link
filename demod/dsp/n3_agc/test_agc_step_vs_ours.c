/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* test_agc_step_vs_ours.c — side-by-side host comparison of the vendored n3_agc_step.h
 * (OpenN3Display, GPL-3.0-or-later) against the two receive-gain components this repo
 * already carries: the slow outer loop agc.c (demod/dsp/agc) and the fast per-frame
 * fastgain.h (release/v0.4/source/tinkerglass-analog/view).
 *
 * All three run closed loop over the same synthetic scenario — a 5.8 GHz analog VTX
 * close (overloaded at stock gain), then picture locked, then the drone departing — and
 * each controller only ever sees the statistics its own gain choice produces.
 *
 * Signal model (synthetic; every constant is documented here so the numbers below can be
 * reproduced and argued with):
 *  - FM carrier on a reduced-rate model: 4096 samples per 1 ms, phase advancing 1.875
 *    rad/sample (= 0.25 rad/sample at the radio's 30.72 MS/s), plus 0.3 rad of FM
 *    deviation on a 256-sample audio period.
 *  - a fixed additive noise floor (deterministic LCG, ~Gaussian, sigma 8 on the 1800 scale);
 *  - per-component hard clip at +/-1800 — the ADC limit of OpenN3Display's own level
 *    model in test_n3_agc_step.c;
 *  - post-tap quadrature collapse (#32, demod/data/raw-2026-12-11/README.md): overdriven
 *    samples are blended toward the measured ~42 deg axis, the collapse fraction
 *    saturating at 0.95. This is what lifts rho into the documented overloaded range;
 *    hard limiting alone leaves the samples going round (circularity ~0.03 there).
 *  - statistics derived from the same samples for all three controllers:
 *      n3_agc_step   pk = mean |z| per NTSC epoch (67 chunks ~ 66.7 ms), reported one
 *                    epoch late — the radio's lag, the same convention as OpenN3Display's
 *                    own test;
 *      agc.c         rho_q16 per 1 ms chunk, antsel's formula |sum z^2| / sum|z|^2;
 *      fastgain.h    the frame peak scaled to its documented 2032 full scale plus the
 *                    count of components at FG_TOP or above, one frame per 1 ms chunk
 *                    (its native frame is 0.26 ms; its sample-count timers then apply
 *                    proportionally — a documented approximation).
 *  - gain model: the two index controllers (n3_agc_step, agc.c) share the DJI 0..13 index
 *    space, 12 = stock, ~3.4 dB per notch (OpenN3Display's own monotonic model);
 *    fastgain steps 2 dB and its window opens at stock (d >= 0), so its step-up recovers
 *    toward stock but never passes it — a documented asymmetry vs the index controllers,
 *    which can reach index 13, one notch above stock.
 *
 * Build (from the repository root, zig as the C compiler):
 *   python -m ziglang cc -O2 -I demod/dsp/n3_agc -I demod/dsp/agc \
 *       -I release/v0.4/source/tinkerglass-analog/view \
 *       -o build_agc_cmp.exe demod/dsp/n3_agc/test_agc_step_vs_ours.c demod/dsp/agc/agc.c -lm
 *   build_agc_cmp.exe
 *
 * Both print "all checks passed" / "agc_cmp: all checks passed" and exit 0.
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>

#include "n3_agc_step.h"  /* vendored from OpenN3Display: GPL-3.0-or-later */
#include "agc.h"          /* ours: AGPL-3.0-or-later */
#include "fastgain.h"     /* ours (view bundle): AGPL-3.0-or-later */

static int g_fail = 0;
#define CHECK(c, ...)                                                        \
    do {                                                                      \
        if (!(c)) {                                                           \
            printf("  FAIL: ");                                               \
            printf(__VA_ARGS__);                                              \
            printf("\n");                                                     \
            g_fail++;                                                         \
        }                                                                     \
    } while (0)

#define PI 3.14159265358979

/* ---- scenario ---- */
#define CHUNKS          8000   /* 8 s, one 1 ms chunk at a time */
#define PHASE1_END      2000   /* 0-2 s: close VTX, unlocked (acquisition) */
#define PHASE2_END      5000   /* 2-5 s: close VTX, locked */
/* 5-8 s: the drone departs, weak signal. A_ant is the signal amplitude at stock gain. */
#define A_ANT_CLOSE     6000.0
#define A_ANT_FAR       400.0

/* ---- signal model ---- */
#define SAMP_PER_MS     4096
#define OMEGA0          1.875          /* rad/sample = 0.25 rad/sample at 30.72 MS/s */
#define FM_DEV          0.3            /* rad of FM deviation */
#define AUDIO_PERIOD    256            /* samples per audio cycle of the deviation */
#define CLIP            1800.0         /* ADC limit, OpenN3Display's own level model */
#define AXIS42          (42.0 * PI / 180.0)
#define COLLAPSE_K      1.5
#define NOISE_SIGMA     8.0
#define FG_SCALE        (2032.0 / 1800.0)  /* fastgain's documented 16-bit peak scale */
#define EPOCH_CHUNKS    67             /* NTSC epoch 66.733 ms ~ 67 chunks */
#define EPOCH_US        67000ull

static double g_phase_re = 1.0, g_phase_im = 0.0;  /* the carrier phasor, unit length */
static uint32_t g_lcg = 20261219u;
static double g_rot_re[AUDIO_PERIOD], g_rot_im[AUDIO_PERIOD];

static void build_rot_table(void)
{
    for (int k = 0; k < AUDIO_PERIOD; k++) {
        double dw = OMEGA0 + FM_DEV * sin(2.0 * PI * (double)k / (double)AUDIO_PERIOD);
        g_rot_re[k] = cos(dw);
        g_rot_im[k] = sin(dw);
    }
}

static double lcg01(void)
{
    g_lcg = g_lcg * 1664525u + 1013904223u;
    return (double)(g_lcg >> 8) * (1.0 / 16777216.0);
}

static double noise(void)  /* ~Gaussian, bounded, deterministic */
{
    return (lcg01() + lcg01() + lcg01() - 1.5) * (1.1547 * NOISE_SIGMA);
}

typedef struct {
    double sr, siq, sa2, sa;  /* sum(I^2-Q^2), sum(I*Q), sum|z|^2, sum|z| */
    double peak;              /* max(|I|,|Q|) on the 1800 scale */
    int full;                 /* components at FG_TOP or above, on the 2032 scale */
} chunk_stats_t;

/* Generate one 1 ms chunk at pre-clip amplitude A and accumulate the statistics the
 * three controllers consume. The carrier phasor and the noise stream run continuously
 * across chunks and passes, so every number below is reproducible from the constants. */
static void run_chunk(double A, chunk_stats_t *st)
{
    const double m = A <= CLIP ? 0.0
                    : 0.95 * (1.0 - 1.0 / (1.0 + (A / CLIP - 1.0) * COLLAPSE_K));
    const double cm = 1.0 - m;
    const double c42 = cos(AXIS42), s42 = sin(AXIS42);
    st->sr = st->siq = st->sa2 = st->sa = 0.0;
    st->peak = 0.0;
    for (uint32_t n = 0; n < SAMP_PER_MS; n++) {
        int k = (int)(n & (AUDIO_PERIOD - 1));
        double pr = g_phase_re, pq = g_phase_im;
        g_phase_re = pr * g_rot_re[k] - pq * g_rot_im[k];
        g_phase_im = pr * g_rot_im[k] + pq * g_rot_re[k];
        double I = A * g_phase_re + noise();
        double Q = A * g_phase_im + noise();
        if (I > CLIP) I = CLIP;
        else if (I < -CLIP) I = -CLIP;
        if (Q > CLIP) Q = CLIP;
        else if (Q < -CLIP) Q = -CLIP;
        if (m > 0.0) {
            double proj = I * c42 + Q * s42;
            I = cm * I + m * proj * c42;
            Q = cm * Q + m * proj * s42;
        }
        st->sr += I * I - Q * Q;
        st->siq += I * Q;
        st->sa2 += I * I + Q * Q;
        st->sa += sqrt(I * I + Q * Q);
        double ai = fabs(I), aq = fabs(Q);
        double pk = ai > aq ? ai : aq;
        if (pk > st->peak) st->peak = pk;
    }
    st->full = (st->peak * FG_SCALE >= (double)FG_TOP) ? 1 : 0;
}

static int rho_q16_of(const chunk_stats_t *st)  /* antsel's formula, in double */
{
    if (st->sa2 <= 0.0) return 0;
    double re = st->sr, im = st->siq;
    return (int)(65536.0 * sqrt(re * re + 4.0 * im * im) / st->sa2);
}

/* The two index controllers share this gain model (OpenN3Display's own monotonic model:
 * ~3.4 dB per notch, 12 = stock). */
static double gain_lin_idx(int idx) { return pow(10.0, 0.17 * (double)(idx - 12)); }

static double a_ant_at(double t_s)
{
    return t_s < 5.0 ? A_ANT_CLOSE : A_ANT_FAR;
}

typedef struct {
    int steps_down, steps_up, reversals;
    double t_first_step_s;
    int val_p1, val_p2, val_end;  /* index (or fastgain d) at 2 s / 5 s / 8 s */
} run_stats_t;

/* ------------------------------------------------------------------ */
/* pass 1: the vendored n3_agc_step (epoch-based, lock-aware)          */
/* ------------------------------------------------------------------ */
static void pass_n3(run_stats_t *rs)
{
    struct n3_agc a = {0};
    unsigned long long t = 100000000ull;
    a.last_step_us = t; /* just tuned, as in OpenN3Display's own strong-signal test */
    int idx = 12;
    unsigned pk_prev = 0;
    int have_prev = 0;
    int last_dir = 0;
    double epoch_sa = 0.0;
    int epoch_n = 0;
    rs->steps_down = rs->steps_up = rs->reversals = 0;
    rs->t_first_step_s = -1.0;
    rs->val_p1 = rs->val_p2 = rs->val_end = idx;
    for (int c = 0; c < CHUNKS; c++) {
        double t_s = (double)c / 1000.0;
        double A = a_ant_at(t_s) * gain_lin_idx(idx);
        chunk_stats_t st;
        run_chunk(A, &st);
        epoch_sa += st.sa;
        epoch_n++;
        if ((c + 1) % EPOCH_CHUNKS == 0 || c == CHUNKS - 1) {
            unsigned pk_e = (unsigned)(epoch_sa / epoch_n / SAMP_PER_MS);
            epoch_sa = 0.0;
            epoch_n = 0;
            t += EPOCH_US;
            int locked = t_s >= 2.0;
            if (have_prev) {
                int next = n3_agc_step(&a, t, pk_prev, idx, locked);
                if (next != idx) {
                    int d = next > idx ? 1 : -1;
                    if (last_dir && d != last_dir) rs->reversals++;
                    last_dir = d;
                    if (rs->t_first_step_s < 0.0) rs->t_first_step_s = t_s;
                    if (d < 0) rs->steps_down++;
                    else rs->steps_up++;
                    idx = next;
                }
            }
            pk_prev = pk_e;
            have_prev = 1;
        }
        if (c == PHASE1_END - 1) rs->val_p1 = idx;
        if (c == PHASE2_END - 1) rs->val_p2 = idx;
    }
    rs->val_end = idx;
    (void)a;
}

/* ------------------------------------------------------------------ */
/* pass 2: our slow outer loop agc.c (1 ms chunks, 1 Hz, step-down)    */
/* ------------------------------------------------------------------ */
static void pass_agc(run_stats_t *rs)
{
    agc_state_t s;
    agc_init(&s, 12);
    int idx = 12;
    int last_dir = 0;
    rs->steps_down = rs->steps_up = rs->reversals = 0;
    rs->t_first_step_s = -1.0;
    rs->val_p1 = rs->val_p2 = rs->val_end = idx;
    for (int c = 0; c < CHUNKS; c++) {
        double t_s = (double)c / 1000.0;
        double A = a_ant_at(t_s) * gain_lin_idx(idx);
        chunk_stats_t st;
        run_chunk(A, &st);
        int rho = rho_q16_of(&st);
        int next = agc_update(&s, rho, 0xffff, 0xffff, 0, 0);
        if (next != idx) {
            int d = next > idx ? 1 : -1;
            if (last_dir && d != last_dir) rs->reversals++;
            last_dir = d;
            if (rs->t_first_step_s < 0.0) rs->t_first_step_s = t_s;
            if (d < 0) rs->steps_down++;
            else rs->steps_up++;
            idx = next;
        }
        if (c == PHASE1_END - 1) rs->val_p1 = idx;
        if (c == PHASE2_END - 1) rs->val_p2 = idx;
    }
    rs->val_end = idx;
}

/* ------------------------------------------------------------------ */
/* pass 3: our fast per-frame fastgain.h (peak-based, bidirectional)   */
/* ------------------------------------------------------------------ */
static void pass_fg(run_stats_t *rs)
{
    fastgain_t g;
    fastgain_init(&g, 0, (int32_t)FG_STEPS);
    int d = 0;
    int last_dir = 0;
    rs->steps_down = rs->steps_up = rs->reversals = 0;
    rs->t_first_step_s = -1.0;
    rs->val_p1 = rs->val_p2 = rs->val_end = d;
    for (int c = 0; c < CHUNKS; c++) {
        double t_s = (double)c / 1000.0;
        double A = a_ant_at(t_s) * pow(10.0, -0.1 * (double)d);
        chunk_stats_t st;
        run_chunk(A, &st);
        uint32_t peak2032 = (uint32_t)(st.peak * FG_SCALE);
        int by = fastgain_frame(&g, SAMP_PER_MS, peak2032, (uint32_t)st.full, 1u);
        (void)by;
        int nd = g.d;
        if (nd != d) {
            int dir = nd > d ? 1 : -1;
            if (last_dir && dir != last_dir) rs->reversals++;
            last_dir = dir;
            if (rs->t_first_step_s < 0.0) rs->t_first_step_s = t_s;
            if (dir < 0) rs->steps_up++;   /* d decreasing = gaining */
            else rs->steps_down++;
            d = nd;
        }
        if (c == PHASE1_END - 1) rs->val_p1 = d;
        if (c == PHASE2_END - 1) rs->val_p2 = d;
    }
    rs->val_end = d;
}

int main(void)
{
    build_rot_table();

    printf("== n3_agc_step (OpenN3Display) vs agc.c + fastgain.h (ours) ==\n");
    printf("scenario: close VTX (A_ant=%.0f, overloaded at stock) 0-2 s unlocked,\n", A_ANT_CLOSE);
    printf("          2-5 s locked; drone departs (A_ant=%.0f) 5-8 s. 8 s total.\n\n", A_ANT_FAR);

    /* calibration: the signal model must land in the documented rho ranges */
    chunk_stats_t cal;
    g_phase_re = 1.0; g_phase_im = 0.0; g_lcg = 20261219u;
    run_chunk(A_ANT_CLOSE, &cal);  /* stock gain, od = 3.33: documented overloaded 0.33-0.90 */
    int rho_heavy = rho_q16_of(&cal);
    run_chunk(A_ANT_FAR, &cal);    /* stock gain, od = 0.22: clean */
    int rho_clean = rho_q16_of(&cal);
    printf("calibration (rho_q16, antsel formula on the synthetic samples):\n");
    printf("  overloaded (A=%.0f at stock): %d (%.3f)   [documented 0.33-0.90]\n",
           A_ANT_CLOSE, rho_heavy, rho_heavy / 65536.0);
    printf("  clean      (A=%.0f at stock): %d (%.3f)   [must stay under agc.c's 0.10]\n\n",
           A_ANT_FAR, rho_clean, rho_clean / 65536.0);
    CHECK(rho_heavy * 3 >= 65536, "overloaded rho %.3f not >= 0.33", rho_heavy / 65536.0);
    CHECK(rho_clean * 10 < 65536, "clean rho %.3f not < 0.10", rho_clean / 65536.0);

    run_stats_t s3, sa, sfg;
    pass_n3(&s3);
    pass_agc(&sa);
    pass_fg(&sfg);

    printf("%-22s %10s %10s %10s %10s\n", "controller", "first step", "at 2 s", "at 5 s", "at 8 s");
    printf("%-22s %9.2f s %10d %10d %10d\n", "n3_agc_step (vendored)", s3.t_first_step_s, s3.val_p1, s3.val_p2, s3.val_end);
    printf("%-22s %9.2f s %10d %10d %10d\n", "agc.c (ours, 1 Hz)", sa.t_first_step_s, sa.val_p1, sa.val_p2, sa.val_end);
    printf("%-22s %9.2f s %10d %10d %10d\n", "fastgain.h (ours, frame)", sfg.t_first_step_s, sfg.val_p1, sfg.val_p2, sfg.val_end);
    printf("(index controllers: DJI gain index 0..13, 12 = stock; fastgain: steps down\n");
    printf(" from stock, 2 dB each. Lower index / higher d = less gain.)\n\n");

    printf("steps down / up, direction reversals over the whole run:\n");
    printf("  n3_agc_step: %d down, %d up, %d reversals\n", s3.steps_down, s3.steps_up, s3.reversals);
    printf("  agc.c:       %d down, %d up, %d reversals\n", sa.steps_down, sa.steps_up, sa.reversals);
    printf("  fastgain.h:  %d down, %d up, %d reversals\n\n", sfg.steps_down, sfg.steps_up, sfg.reversals);

    /* the vendored kernel's headline: lock-aware fast escape from a constant overload.
     * It lands in its dead band (level between up_thr and dn_thr) within the first epochs:
     * index 6 by 2 s, in three two-notch events (12 -> 10 -> 8 -> 6). */
    CHECK(s3.steps_down >= 3 && s3.val_p1 <= 7,
          "n3_agc_step did not escape the overload: %d down events, index %d at 2 s",
          s3.steps_down, s3.val_p1);
    CHECK(s3.t_first_step_s >= 0.0 && s3.t_first_step_s < 0.2,
          "n3_agc_step first step at %.2f s, expected < 0.2 s", s3.t_first_step_s);
    /* our slow loop: one notch per second, still escapes */
    CHECK(sa.steps_down >= 2, "agc.c dropped only %d notches in 8 s", sa.steps_down);
    /* our fast loop: escapes within the first frames — two FG_HARD events (6 steps each)
     * take it to index-equivalent d=12, and it settles in its peak dead band at d=8 by 2 s */
    CHECK(sfg.val_p1 >= 6, "fastgain did not escape the overload: d=%d at 2 s", sfg.val_p1);
    /* weak-signal phase: the index controllers' raise side. agc.c has raise compiled out
     * (AGC_RAISE_ENABLED 0, a documented hypothesis); n3_agc_step climbs; fastgain climbs. */
    CHECK(sa.val_p2 == sa.val_end, "agc.c moved during the weak phase (expected: hold)");
    CHECK(s3.val_end < s3.val_p2 || s3.steps_up > 0, "n3_agc_step never climbed on the weak signal");
    CHECK(sfg.val_end < sfg.val_p2 || sfg.steps_up > 0, "fastgain never climbed on the weak signal");
    /* nobody hunts: at most the one scenario-driven reversal each */
    CHECK(s3.reversals <= 2, "n3_agc_step reversed %d times", s3.reversals);
    CHECK(sa.reversals <= 1, "agc.c reversed %d times", sa.reversals);
    CHECK(sfg.reversals <= 2, "fastgain reversed %d times", sfg.reversals);

    printf("\ndomains: n3_agc_step follows the radio's per-epoch level with lock-aware\n");
    printf("hysteresis (fast when unlocked, 2.5 s cooldown when locked); agc.c is the\n");
    printf("conservative 1 Hz rho loop (step-down only); fastgain.h is the per-frame\n");
    printf("peak loop (2 dB steps, bidirectional). Complementary, not interchangeable.\n");
    printf(g_fail ? "agc_cmp: %d FAILED\n" : "agc_cmp: all checks passed\n", g_fail);
    return g_fail != 0;
}