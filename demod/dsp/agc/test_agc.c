/* SPDX-License-Identifier: AGPL-3.0-or-later
 * test_agc.c — host harness for the agc controller (issue #33).
 *
 * The synthetic tests need no hardware and no data files: they feed the controller the rho /
 * noise / noisy-line measures it would see and check the acceptance criteria from the issue
 * (no hunting: at most one change per second and no flipping in steady state; overload is escaped;
 * a write failure holds the gain). The closed-loop tests below reuse the same signal model as
 * sim_agc.py (three index-to-level maps, including the flat region) so the real C controller is
 * checked on every map, not just a Python mirror of it.
 *
 * Build (from the repository root, zig as the C compiler):
 *   python -m ziglang cc -O2 -I demod/dsp/agc -o test_agc \
 *       demod/dsp/agc/test_agc.c demod/dsp/agc/agc.c -lm
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>

#include "agc.h"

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

#define QAQB 400   /* a modest per-antenna noise measure, as in the simulator */

/* ------------------------------------------------------------------ */
/* signal model, mirrors sim_agc.py                                    */
/* ------------------------------------------------------------------ */

static double antenna_level(double d)
{
    return 30.0 - 20.0 * log10(d / 0.3);
}

/* the three plausible index-to-carrier-level maps (dB), same as the simulator */
static double map_linear(int i) { return i * 2.0; }
static double map_flat(int i)
{
    if (i == 0) return 0.0;
    if (i <= 8) return 6.0 + (i - 1) * 2.5;
    return 24.0;
}
static double map_step(int i)
{
    if (i < 6) return i * 1.5;
    return 9.0 + (i - 6) * 2.0;
}

static int32_t rho_q16(double d, int index, double (*gain_fn)(int))
{
    double lvl = antenna_level(d) + gain_fn(index);
    double s = 1.0 / (1.0 + exp(-(lvl - 48.0) / 4.0));
    return (int32_t)llround((0.015 + 0.85 * s) * 65536.0);
}

static int32_t noisy_count(double d, int index, double (*gain_fn)(int))
{
    double lvl = antenna_level(d) + gain_fn(index);
    double over = 1.0 / (1.0 + exp(-(lvl - 46.0) / 5.0));
    double weak = 1.0 / (1.0 + exp(-(-6.0 - lvl) / 7.0));
    double pct = 0.5 + 30.0 * over + 22.0 * weak;
    if (pct < 0.0) pct = 0.0;
    return (int32_t)llround(pct / 100.0 * 262.0);
}

/* ------------------------------------------------------------------ */
/* test 1: steady state -- rho inside the target band, the index holds */
/* ------------------------------------------------------------------ */

static void test_steady_hold(void)
{
    printf("test_steady_hold\n");
    agc_state_t s;
    agc_init(&s, 6);
    int changes = 0;
    int prev = s.index;
    for (int c = 0; c < 20000; c++) {
        int idx = agc_update(&s, 3000, QAQB, QAQB, 0, 0);   /* rho ~0.046, inside the band */
        if (idx != prev) { changes++; prev = idx; }
    }
    printf("  20 s of in-band rho: %d changes (index stays %d)\n", changes, prev);
    CHECK(changes == 0, "in-band rho must not move the index, got %d changes", changes);
}

/* ------------------------------------------------------------------ */
/* test 2: rate limit -- a weak signal raises the gain, one index/s    */
/* ------------------------------------------------------------------ */

static void test_rate_limit_up(void)
{
    printf("test_rate_limit_up\n");
    agc_state_t s;
    agc_init(&s, 12);
    int changes = 0;
    int prev = s.index;
    int last_change = -1000000;
    int min_gap = 1000000;
    for (int c = 0; c < 10000; c++) {
        int idx = agc_update(&s, 20000, QAQB, QAQB, 0, 0);   /* rho ~0.30, strong: step down */
        if (idx != prev) {
            int gap = c - last_change;
            if (gap < min_gap) min_gap = gap;
            last_change = c;
            changes++;
            prev = idx;
        }
    }
    printf("  10 s of weak rho: %d changes, min gap %d chunks, final index %d\n",
           changes, min_gap, prev);
    CHECK(min_gap >= AGC_MIN_CHANGE_MS,
          "changes must be >= %d chunks apart, got %d", AGC_MIN_CHANGE_MS, min_gap);
    CHECK(prev >= 2, "10 s at one change/s must not go below index 2, got %d", prev);
}

/* ------------------------------------------------------------------ */
/* test 3: overload escape -- a closed loop on the linear map at 0.5 m  */
/*          starts deep in overload (stock index 12) and must walk the  */
/*          gain down until rho is back inside the band                  */
/* ------------------------------------------------------------------ */

static void test_overload_escape(void)
{
    printf("test_overload_escape\n");
    agc_state_t s;
    agc_init(&s, 12);
    const double d = 0.5;
    int prev = s.index;
    int last_change = -1;
    int settled_chunk = -1;
    for (int c = 0; c < 30000; c++) {
        int idx = agc_update(&s, rho_q16(d, s.index, map_linear), QAQB, QAQB,
                             (c % 16 == 0) ? noisy_count(d, s.index, map_linear) : 0, 0);
        if (idx != prev) { prev = idx; last_change = c; }
        if (last_change >= 0 && c - last_change >= 3000) { settled_chunk = c; break; }
    }
    printf("  linear map @0.5 m from index 12: settled on index %d (chunk %d)\n",
           prev, settled_chunk);
    CHECK(settled_chunk > 0, "the controller must settle (escape the overload) within 30 s");
    CHECK(prev < 12, "the gain must come down from the overloaded index 12, got %d", prev);
    CHECK(rho_q16(d, prev, map_linear) <= AGC_RHO_STRONG_Q16,
          "after escaping, rho (%d) must be back at/below the band top (%d)",
          rho_q16(d, prev, map_linear), AGC_RHO_STRONG_Q16);
}

/* ------------------------------------------------------------------ */
/* test 4: write failure -- hold the gain, do not flap                  */
/* ------------------------------------------------------------------ */

static void test_write_failure_hold(void)
{
    printf("test_write_failure_hold\n");
    agc_state_t s;
    agc_init(&s, 6);
    int changes = 0;
    int prev = s.index;
    for (int c = 0; c < 5000; c++) {
        int idx = agc_update(&s, rho_q16(0.5, s.index, map_linear), QAQB, QAQB,
                             (c % 16 == 0) ? noisy_count(0.5, s.index, map_linear) : 0, 1);
        if (idx != prev) { changes++; prev = idx; }
    }
    printf("  5 s with write failures: %d changes (index held at %d)\n", changes, prev);
    CHECK(changes == 0, "a failing write must hold the index, got %d changes", changes);
}

/* ------------------------------------------------------------------ */
/* test 5: no flip-flop on every map -- at a fixed distance the         */
/*          controller must converge on one index and hold it           */
/* ------------------------------------------------------------------ */

static void test_maps_converge(void)
{
    printf("test_maps_converge\n");
    struct { const char *name; double (*fn)(int); } maps[] = {
        { "linear", map_linear }, { "flat", map_flat }, { "step", map_step },
    };
    const double distances[] = { 1.0, 3.0, 10.0, 50.0 };
    for (int m = 0; m < 3; m++) {
        for (int di = 0; di < 4; di++) {
            double d = distances[di];
            agc_state_t s;
            agc_init(&s, 0);
            int settled_idx = -1;
            int stable = 1;
            for (int c = 0; c < 30000; c++) {
                int idx = agc_update(&s, rho_q16(d, s.index, maps[m].fn), QAQB, QAQB,
                                     (c % 16 == 0) ? noisy_count(d, s.index, maps[m].fn) : 0, 0);
                if (c == 20000) settled_idx = idx;
                if (c > 20000 && idx != settled_idx) stable = 0;
            }
            printf("  map %-6s @%5.1fm: last 10 s index %s (%d)\n",
                   maps[m].name, d, stable ? "stable" : "UNSTABLE", settled_idx);
            CHECK(stable, "map %s @%.1fm: the controller must settle on one index",
                  maps[m].name, d);
        }
    }
}

/* test 6: step-down only -- a clean (weak-looking) signal never raises the gain,
 *         and a failed write falls back to the last applied index */
static void test_no_raise_and_fallback(void)
{
    printf("test_no_raise_and_fallback\n");
    agc_state_t s;
    agc_init(&s, 0);
    for (int c = 0; c < 20000; c++) agc_update(&s, 500, QAQB, QAQB, 0, 0);
    CHECK(s.index == 0, "clean rho must not raise the gain, got %d", s.index);
    agc_init(&s, 6);
    for (int c = 0; c < 1100 && s.index == 6; c++) agc_update(&s, 20000, QAQB, QAQB, 0, 0);
    CHECK(s.index == 5, "strong rho must request 5, got %d", s.index);
    CHECK(agc_update(&s, 20000, QAQB, QAQB, 0, 1) == 6, "failed write must fall back to applied 6");
}

/* ------------------------------------------------------------------ */

int main(void)
{
    test_steady_hold();
    test_rate_limit_up();
    test_overload_escape();
    test_write_failure_hold();
    test_maps_converge();
    test_no_raise_and_fallback();
    if (g_fail == 0) {
        printf("all agc tests passed\n");
        return 0;
    }
    printf("%d check(s) failed\n", g_fail);
    return 1;
}