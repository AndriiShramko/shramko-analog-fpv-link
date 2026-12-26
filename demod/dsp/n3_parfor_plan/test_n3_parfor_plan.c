/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Host unit test for n3_parfor_plan.h — the parfor decode-thread scheduling plan.
 *
 * Mirrors OpenN3Display's tests/test_parfor_plan.py (test_plan_helpers_and_slices) on the
 * host: the helper count and the min-rows threshold over row-count / CPU-mask cases, and the
 * contiguous slice split with its v0.6.3 edges. Pure integer, no goggles, no threads — the
 * plan is decided before any thread is woken, so the whole schedule is checkable here. */
#include <stdio.h>
#include "n3_parfor_plan.h"

int main(void)
{
    int fail = 0;

    /* 1. n3_parfor_cores counts only the decode cores 0-2; Core 3 belongs to n3_analog_disp
     *    and must never be counted into the decode-thread plan. */
    {
        const struct { uint32_t mask; uint32_t want; } cases[] = {
            { 0x0u, 0u }, { 0x1u, 1u }, { 0x2u, 1u }, { 0x4u, 1u },
            { 0x6u, 2u }, { 0x7u, 3u }, { 0xeu, 2u }, { 0xfu, 3u },
        };
        int bad = 0;
        for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; i++)
            if (n3_parfor_cores(cases[i].mask) != cases[i].want) bad++;
        printf("n3_parfor_cores: decode-core count over masks, Core 3 never counts — %d mismatches (expect 0)\n", bad);
        if (bad) { fprintf(stderr, "FAIL: n3_parfor_cores\n"); fail++; }
    }

    /* 2. n3_parfor_helpers: the min-rows threshold (N3_PARFOR_MIN_ROWS = 24) and the
     *    per-core-count helper plan. Default mask 0x7 (Cores 0-2): the caller runs alone
     *    below 24 rows (the futex wake costs more than it saves), two helpers from 24 on —
     *    so the 30-row strips of an 8-strip NTSC field and the 36-row PAL strips use all
     *    three threads (ANALOG_RESEARCH §40.2). Two cores (0x6): never three FIFO threads
     *    on two cores (§11.5: dec_us 7.5 -> 45.5 ms), so the split is 0 or 1 helper only.
     *    One core (0x1): always alone. */
    {
        const int probe[] = { 8, 23, 24, 30, 36, 40, 44, 45, 60, 72, 288 };
        const unsigned n = sizeof probe / sizeof probe[0];
        /* documented reference helper counts for the default decode mask 0x7 (3 cores) */
        const unsigned want7[] = { 0, 0, 2, 2, 2, 2, 2, 2, 2, 2, 2 };
        int bad = 0;
        for (unsigned i = 0; i < n; i++) {
            if (n3_parfor_helpers(probe[i], 0x7u) != want7[i]) bad++;   /* 3 cores: 0 below 24, 2 from 24 */
            if (n3_parfor_helpers(probe[i], 0x1u) != 0u) bad++;         /* 1 core: always alone */
        }
        if (n3_parfor_helpers(30, 0x6u) != 1u) bad++;                   /* 2 cores, 30 rows: one helper */
        if (n3_parfor_helpers(23, 0x6u) != 0u) bad++;                   /* 2 cores, below threshold: alone */
        for (int rows = 0; rows <= 600; rows++)                         /* 2 cores never reach 2 helpers */
            if (n3_parfor_helpers(rows, 0x6u) > 1u) bad++;
        printf("n3_parfor_helpers: min-rows threshold (24) + per-mask helper plan — %d mismatches (expect 0)\n", bad);
        if (bad) { fprintf(stderr, "FAIL: n3_parfor_helpers\n"); fail++; }
    }

    /* 3. n3_parfor_slice: the slices are contiguous and cover [0, rows) exactly, every slice
     *    is >= 8 rows when three threads run, and the cut points are the v0.6.3 ones (the
     *    caller takes the first half with one helper, the first third with two). The decoder
     *    gives the same bytes for any split, so none of this changes a pixel. */
    {
        const unsigned masks[] = { 0x7u, 0x6u, 0x1u, 0xfu };
        int bad = 0;
        for (unsigned m = 0; m < 4; m++) {
            for (int rows = 0; rows <= 600; rows++) {
                const unsigned nh = n3_parfor_helpers(rows, masks[m]);
                int prev = 0, minw = 1 << 30;
                for (unsigned t = 0; t <= nh; t++) {
                    int y0, y1;
                    n3_parfor_slice(rows, nh, t, &y0, &y1);
                    bad += (y0 != prev) || (y1 < y0);          /* contiguous, ordered */
                    if (y1 - y0 < minw) minw = y1 - y0;
                    prev = y1;
                }
                bad += prev != rows;                            /* full coverage of [0, rows) */
                if (nh == 2u) bad += minw < 8;                  /* >= 8 rows per slice on three threads */
                if (nh == 1u) {                                 /* v0.6.3: caller first half, helper the rest */
                    int a, b;
                    n3_parfor_slice(rows, 1u, 1u, &a, &b);
                    bad += a != rows / 2 || b != rows;
                }
                if (nh == 2u) {                                 /* v0.6.3: caller first third, helpers the rest */
                    int a, b, c, d;
                    n3_parfor_slice(rows, 2u, 1u, &a, &b);
                    n3_parfor_slice(rows, 2u, 2u, &c, &d);
                    bad += a != rows / 3 || b != (rows * 2) / 3 || c != (rows * 2) / 3 || d != rows;
                }
            }
        }
        printf("n3_parfor_slice: contiguous full coverage, >=8-row slices, v0.6.3 cut points — %d mismatches (expect 0)\n", bad);
        if (bad) { fprintf(stderr, "FAIL: n3_parfor_slice\n"); fail++; }
    }

    if (fail) { printf("FAILED (%d)\n", fail); return 1; }
    printf("ALL PASS\n");
    return 0;
}