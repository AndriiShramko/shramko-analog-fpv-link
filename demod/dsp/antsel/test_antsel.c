/* SPDX-License-Identifier: AGPL-3.0-or-later
 * test_antsel.c — host harness for the antsel module (issue #19).
 *
 * The synthetic tests need no hardware and no data files: they generate the
 * two-lane I/Q the module sees and check the acceptance criteria from the issue
 * (leave an overloaded lane within one chunk, at most one switch per second
 * while both lanes are clean, the level match removes the brightness step).
 *
 * The real-data tests need the pair recordings from demod/data. Pass their paths
 * as arguments; without them those tests are skipped:
 *   test_antsel demod/data/t_a0c.iq demod/data/b5_0c.iq
 * On those the selector must agree with cvbs_snap's DIV rule (issue #19).
 *
 * Build (from the repository root, zig as the C compiler):
 *   python -m ziglang cc -O2 -I demod/dsp/antsel -o test_antsel \
 *       demod/dsp/antsel/test_antsel.c demod/dsp/antsel/antsel.c -lm
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "antsel.h"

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

#define CHUNK 15360   /* samples per 1 ms chunk at 15.36 MS/s */

/* ------------------------------------------------------------------ */
/* synthetic I/Q                                                        */
/* ------------------------------------------------------------------ */

/* Fill a stride-4 pair buffer [Ia,Qa,Ib,Qb] for `n` steps.
 * Lane a: amplitude amp_a, quadrature error phi_a (0 = proper quadrature).
 * Lane b: amplitude amp_b, quadrature error phi_b.
 * The phase sweeps fast (one turn per 64 samples) so sum(z^2) averages to ~0
 * over a chunk for a proper-quadrature lane; a lane with quadrature error phi
 * ends up with rho ~ sin(phi) (see the module header). */
static void gen_pair(int16_t *iq, int n, int amp_a, double phi_a, int amp_b, double phi_b)
{
    for (int k = 0; k < n; k++) {
        double th = 2.0 * 3.14159265358979323846 * (double)k / 64.0;
        int16_t ia = (int16_t)lround((double)amp_a * cos(th));
        int16_t qa = (int16_t)lround((double)amp_a * sin(th - phi_a));
        int16_t ib = (int16_t)lround((double)amp_b * cos(th));
        int16_t qb = (int16_t)lround((double)amp_b * sin(th - phi_b));
        iq[4 * k + 0] = ia;
        iq[4 * k + 1] = qa;
        iq[4 * k + 2] = ib;
        iq[4 * k + 3] = qb;
    }
}

static void lane_q(const int16_t *iq, int n, int lane, antsel_lane_q_t *out)
{
    antsel_stats_t st;
    antsel_stats_reset(&st);
    for (int k = 0; k < n; k++) {
        antsel_stats_step(&st, iq[4 * k + 2 * lane], iq[4 * k + 2 * lane + 1]);
    }
    antsel_stats_finalize(&st, out);
}

/* ------------------------------------------------------------------ */
/* test 1: the overload statistic separates clean from imbalanced       */
/* ------------------------------------------------------------------ */

static void test_rho_separation(void)
{
    printf("test_rho_separation\n");
    static int16_t iq[4 * CHUNK];
    /* lane 0 clean, lane 1 with 45 deg of quadrature error (rho ~ sin 45 = 0.707) */
    gen_pair(iq, CHUNK, 1000, 0.0, 1000, 45.0 * 3.14159265358979323846 / 180.0);
    antsel_lane_q_t la, lb;
    lane_q(iq, CHUNK, 0, &la);
    lane_q(iq, CHUNK, 1, &lb);
    printf("  clean lane: power=%u rho_q16=%d (rho=%.4f)\n", la.power, la.rho_q16, la.rho_q16 / 65536.0);
    printf("  over  lane: power=%u rho_q16=%d (rho=%.4f)\n", lb.power, lb.rho_q16, lb.rho_q16 / 65536.0);
    CHECK(la.rho_q16 < ANSEL_RHO_OVERLOAD_Q16, "clean lane rho_q16=%d must be below the overload threshold %d",
          la.rho_q16, ANSEL_RHO_OVERLOAD_Q16);
    CHECK(lb.rho_q16 > ANSEL_RHO_OVERLOAD_Q16, "imbalanced lane rho_q16=%d must be above the overload threshold %d",
          lb.rho_q16, ANSEL_RHO_OVERLOAD_Q16);
    CHECK(la.power >= ANSEL_POWER_FLOOR, "clean lane power=%u must be above the floor", la.power);
}

/* ------------------------------------------------------------------ */
/* test 2: an overloaded lane is left within one chunk                 */
/* ------------------------------------------------------------------ */

static void test_leave_overload_one_chunk(void)
{
    printf("test_leave_overload_one_chunk\n");
    static int16_t good[4 * CHUNK];
    static int16_t bad[4 * CHUNK];
    gen_pair(good, CHUNK, 1000, 0.0, 1000, 0.0);            /* both clean */
    gen_pair(bad, CHUNK, 1000, 45.0 * 3.14159265358979323846 / 180.0, 1000, 0.0); /* lane 0 overloaded */

    antsel_t sel;
    antsel_init(&sel);
    antsel_lane_q_t la_g, lb_g, la_b, lb_b;
    lane_q(good, CHUNK, 0, &la_g);
    lane_q(good, CHUNK, 1, &lb_g);
    lane_q(bad, CHUNK, 0, &la_b);
    lane_q(bad, CHUNK, 1, &lb_b);

    /* settle on the clean pair first (both clean and comparable -> MRC) */
    int lane = antsel_update(&sel, 100, 100, la_g, lb_g);
    printf("  clean pair -> lane %d\n", lane);

    /* now lane 0 overloads: the very next chunk must not stay on it */
    lane = antsel_update(&sel, 100, 100, la_b, lb_b);
    printf("  lane 0 overloaded -> lane %d\n", lane);
    CHECK(lane != ANSEL_LANE_A, "must leave the overloaded lane A within one chunk, got lane %d", lane);
    CHECK(lane == ANSEL_LANE_B || lane == ANSEL_LANE_MRC, "expected the clean lane B (or MRC), got %d", lane);
}

/* ------------------------------------------------------------------ */
/* test 3: at most one switch per second while both lanes are clean    */
/* ------------------------------------------------------------------ */

static void test_switch_rate_limit(void)
{
    printf("test_switch_rate_limit\n");
    antsel_t sel;
    antsel_init(&sel);
    static int16_t iq[4 * CHUNK];
    gen_pair(iq, CHUNK, 1000, 0.0, 1000, 0.0);   /* both clean, comparable */
    antsel_lane_q_t lq;
    lane_q(iq, CHUNK, 0, &lq);
    antsel_lane_q_t both = lq;

    /* Alternate which lane is ~10x cleaner every 500 chunks (0.5 s). Without the
     * rate limit the selector would flip twice a second; with it, at most once. */
    int switches = 0;
    int prev = sel.lane;
    const int N = 5000;
    for (int c = 0; c < N; c++) {
        int b_better = (c / 500) % 2 == 0;   /* first 0.5 s: B cleaner, then A, ... */
        int32_t qa = b_better ? 1000 : 100;
        int32_t qb = b_better ? 100 : 1000;
        int lane = antsel_update(&sel, qa, qb, both, both);
        if (lane != prev) {
            switches++;
            prev = lane;
        }
    }
    printf("  %d switches in %d chunks (%.1f s); limit is one per second\n", switches, N, N / 1000.0);
    CHECK(switches <= N / (int)ANSEL_MIN_DWELL_CHUNKS + 1,
          "too many switches: %d in %d chunks (limit %d)", switches, N, N / (int)ANSEL_MIN_DWELL_CHUNKS + 1);
}

/* ------------------------------------------------------------------ */
/* test 4: a faded lane (below the power floor) is not chosen          */
/* ------------------------------------------------------------------ */

static void test_faded_lane(void)
{
    printf("test_faded_lane\n");
    static int16_t iq[4 * CHUNK];
    gen_pair(iq, CHUNK, 1000, 0.0, 20, 0.0);   /* lane 1 faded: |z|^2 ~ 400 < floor 1024 */
    antsel_lane_q_t la, lb;
    lane_q(iq, CHUNK, 0, &la);
    lane_q(iq, CHUNK, 1, &lb);
    printf("  strong lane: power=%u; faded lane: power=%u (floor %u)\n", la.power, lb.power, ANSEL_POWER_FLOOR);
    CHECK(lb.power < ANSEL_POWER_FLOOR, "faded lane power=%u must be below the floor", lb.power);

    antsel_t sel;
    antsel_init(&sel);
    int lane = antsel_update(&sel, 100, 100, la, lb);
    printf("  -> lane %d\n", lane);
    CHECK(lane == ANSEL_LANE_A, "must pick the strong lane A, got %d", lane);
}

/* ------------------------------------------------------------------ */
/* test 5: both lanes at noise (the 0.5 s stock scan) does not crash   */
/* ------------------------------------------------------------------ */

static void test_both_noisy(void)
{
    printf("test_both_noisy\n");
    static int16_t iq[4 * CHUNK];
    gen_pair(iq, CHUNK, 20, 0.0, 20, 0.0);   /* both faded */
    antsel_lane_q_t la, lb;
    lane_q(iq, CHUNK, 0, &la);
    lane_q(iq, CHUNK, 1, &lb);
    antsel_t sel;
    antsel_init(&sel);
    int prev = sel.lane;
    for (int c = 0; c < 2000; c++) {
        int lane = antsel_update(&sel, 100, 100, la, lb);
        (void)lane;
    }
    printf("  both lanes below the floor for 2000 chunks: held lane %d (no crash)\n", sel.lane);
    CHECK(sel.lane == prev || sel.lane == ANSEL_LANE_A || sel.lane == ANSEL_LANE_B,
          "lane must stay a valid single lane when both are bad, got %d", sel.lane);
}

/* ------------------------------------------------------------------ */
/* test 6: the level match removes the brightness step at a switch     */
/* ------------------------------------------------------------------ */

static void test_level_match(void)
{
    printf("test_level_match\n");
    /* two lanes with different discriminator levels (like t_a0c: tip -1.25 vs
     * -1.30, blank -0.27 vs -0.70 rad/sample). Work in Q16 phase units. */
    const int32_t tip0 = -100000, blank0 = -25000;   /* lane 0 */
    const int32_t tip1 = -104000, blank1 = -56000;   /* lane 1 */
    antsel_level_t m;
    antsel_level_init(&m);
    antsel_level_update(&m, 0, tip0, blank0);   /* lane 0 becomes the reference */
    antsel_level_update(&m, 1, tip1, blank1);
    /* a few more lines so the IIR has settled on both */
    for (int i = 0; i < 50; i++) {
        antsel_level_update(&m, 0, tip0, blank0);
        antsel_level_update(&m, 1, tip1, blank1);
    }
    int32_t mapped0 = antsel_level_apply(&m, 0, tip0);
    int32_t mapped1 = antsel_level_apply(&m, 1, tip1);
    int32_t mapped0b = antsel_level_apply(&m, 0, blank0);
    int32_t mapped1b = antsel_level_apply(&m, 1, blank1);
    printf("  sync tip: lane0 -> %d, lane1 -> %d (reference %d)\n", mapped0, mapped1, m.ref_tip);
    printf("  blanking: lane0 -> %d, lane1 -> %d (reference %d)\n", mapped0b, mapped1b, m.ref_blank);
    CHECK(abs(mapped0 - mapped1) <= 2, "sync tips must map together, diff=%d", abs(mapped0 - mapped1));
    CHECK(abs(mapped0b - mapped1b) <= 2, "blanking must map together, diff=%d", abs(mapped0b - mapped1b));
    /* and the reference lane must map to itself */
    CHECK(mapped0 == m.ref_tip, "reference lane tip must map to itself");
}

/* ------------------------------------------------------------------ */
/* real-data tests: agree with cvbs_snap's DIV rule                    */
/* ------------------------------------------------------------------ */

/* A faithful copy of cvbs_snap's lane_quality (float, host-only): the mean of
 * the squared second difference of the FM phase, sampled every 48 steps. */
static double lane_quality_ref(const int16_t *iq, int n, int lane)
{
    /* DC of the lane */
    int64_t mi = 0, mq = 0;
    for (int k = 0; k < n; k++) {
        mi += iq[4 * k + 2 * lane];
        mq += iq[4 * k + 2 * lane + 1];
    }
    double dci = (double)mi / n, dcq = (double)mq / n;
    double acc = 0.0;
    int cnt = 0;
    for (int k = 0; k + 3 < n; k += 48) {
        double d[3];
        for (int j = 0; j < 3; j++) {
            const int16_t *u = iq + 4 * (k + j) + 2 * lane;
            const int16_t *v = iq + 4 * (k + j + 1) + 2 * lane;
            double ai = u[0] - dci, aq = u[1] - dcq;
            double bi = v[0] - dci, bq = v[1] - dcq;
            d[j] = atan2(ai * bq - aq * bi, ai * bi + aq * bq);
        }
        if (fabs(d[0]) > 2.6 || fabs(d[1]) > 2.6 || fabs(d[2]) > 2.6) {
            acc += 4.0;
            cnt++;
            continue;
        }
        double h = d[1] - 0.5 * (d[0] + d[2]);
        acc += h * h;
        cnt++;
    }
    return cnt ? acc / cnt : 1e3;
}

static int16_t *read_pair_file(const char *path, int *n_steps)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long bytes = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (bytes % 8 != 0) {
        fclose(f);
        return NULL;
    }
    int n = (int)(bytes / 8);
    int16_t *buf = (int16_t *)malloc((size_t)bytes);
    if (!buf) {
        fclose(f);
        return NULL;
    }
    if (fread(buf, 1, (size_t)bytes, f) != (size_t)bytes) {
        free(buf);
        fclose(f);
        return NULL;
    }
    fclose(f);
    *n_steps = n;
    return buf;
}

static void test_real_div_agreement(const char *path_a0c, const char *path_b50c)
{
    printf("test_real_div_agreement\n");
    const char *paths[2] = { path_a0c, path_b50c };
    /* expected DIV outcome from demod/data/README.md: t_a0c keeps MRC (lane 2),
     * b5_0c picks lane 1 */
    const int expect[2] = { ANSEL_LANE_MRC, ANSEL_LANE_B };
    for (int t = 0; t < 2; t++) {
        int n = 0;
        int16_t *iq = read_pair_file(paths[t], &n);
        if (!iq) {
            printf("  SKIP %s (cannot read)\n", paths[t]);
            continue;
        }
        double qa = lane_quality_ref(iq, n, 0);
        double qb = lane_quality_ref(iq, n, 1);
        antsel_lane_q_t la, lb;
        lane_q(iq, n, 0, &la);
        lane_q(iq, n, 1, &lb);
        /* feed the whole file as one chunk: the selector's first decision is the
         * whole-file decision, exactly what DIV makes on one snapshot */
        antsel_t sel;
        antsel_init(&sel);
        int lane = antsel_update(&sel, (int32_t)(qa * 1000.0), (int32_t)(qb * 1000.0), la, lb);
        printf("  %s: n=%d qa=%.3f qb=%.3f | lane0 power=%u rho=%d, lane1 power=%u rho=%d -> antsel lane %d (DIV expects %d)\n",
               paths[t], n, qa, qb, la.power, la.rho_q16, lb.power, lb.rho_q16, lane, expect[t]);
        CHECK(lane == expect[t], "%s: antsel picked lane %d, DIV expects %d", paths[t], lane, expect[t]);
        free(iq);
    }
}

/* ------------------------------------------------------------------ */

int main(int argc, char **argv)
{
    test_rho_separation();
    test_leave_overload_one_chunk();
    test_switch_rate_limit();
    test_faded_lane();
    test_both_noisy();
    test_level_match();
    if (argc >= 3) {
        test_real_div_agreement(argv[1], argv[2]);
    } else {
        printf("test_real_div_agreement\n  SKIP (pass demod/data/t_a0c.iq and demod/data/b5_0c.iq as arguments)\n");
    }
    if (g_fail == 0) {
        printf("all antsel tests passed\n");
        return 0;
    }
    printf("%d check(s) failed\n", g_fail);
    return 1;
}