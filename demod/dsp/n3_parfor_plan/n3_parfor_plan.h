/* SPDX-License-Identifier: GPL-3.0-or-later */
/*
 * n3_parfor_plan.h — how s2_sdr_daemon splits one CVBS parfor (cvbs_cfg_t.parfor) across its decode threads:
 * the decode thread itself (slice 0) and up to two helpers (slices 1 and 2), all SCHED_FIFO 30 on the cores of
 * the decode CPU mask. Pure integer functions, so tests/test_parfor_plan.py can run them on the host.
 *
 * - Thread count follows the cores: three FIFO threads on two cores run as two slices and then one (the third
 *   waits for a whole slice), which is slower than splitting in two (ANALOG_RESEARCH §11.5: dec_us 7.5 -> 45.5 ms
 *   with three threads on mask 6u).
 * - Rows: below N3_PARFOR_MIN_ROWS the caller runs alone (the futex wake costs more than it saves); from there on
 *   every core of the mask gets a slice, >= 8 rows each. Until v0.6.3 two helpers needed >= 45 rows, so the
 *   30-row strips of an 8-strip NTSC field ran on two threads (ANALOG_RESEARCH §40.2).
 * - The decoder gives the same bytes for any split (sdr/cvbs/test_cvbs_quality.c, parfor_reversed / parfor_tiny),
 *   so none of this changes a pixel.
 */
#ifndef N3_PARFOR_PLAN_H
#define N3_PARFOR_PLAN_H

#include <stdint.h>

#define N3_DEC_CPUS_DEFAULT 0x7u   /* Cores 0-2: the decode thread and both helpers (Core 3: n3_analog_disp) */
#define N3_DEC_CPUS_CORES12 0x6u   /* Cores 1-2 only, opt-in exp_dec_cores12: off Core 0 (USB3 FIFO 45, I/Q FIFO 38) */
#define N3_PARFOR_MIN_ROWS  24     /* fewer rows: the caller alone; 24 rows = 8 a slice on three threads */

/* Cores of the decode CPU mask that the decode threads can use (Cores 0-2; Core 3 belongs to the renderer). */
static inline uint32_t n3_parfor_cores(uint32_t cpu_mask)
{
    const uint32_t m = cpu_mask & 7u;
    return (m & 1u) + ((m >> 1) & 1u) + ((m >> 2) & 1u);
}

/* Helpers (0, 1 or 2) to wake for a parfor over `rows` rows. */
static inline uint32_t n3_parfor_helpers(int rows, uint32_t cpu_mask)
{
    if (rows < N3_PARFOR_MIN_ROWS) return 0u;
    const uint32_t c = n3_parfor_cores(cpu_mask);
    return c >= 3u ? 2u : c == 2u ? 1u : 0u;
}

/* Rows [*y0, *y1) of slice t (0 = the caller, 1 .. nhelp = helper t - 1) when nhelp helpers run. */
static inline void n3_parfor_slice(int rows, uint32_t nhelp, uint32_t t, int *y0, int *y1)
{
    const int n = (int)nhelp + 1;
    *y0 = (rows * (int)t) / n;
    *y1 = (rows * ((int)t + 1)) / n;
}

#endif /* N3_PARFOR_PLAN_H */
