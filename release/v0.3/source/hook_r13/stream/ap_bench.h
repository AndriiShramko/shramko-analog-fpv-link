/*
 * ap_bench.h -- lane B contract extensions for the Sparrow2 AP (Cortex-M7) hook: G1 bench, G2 probe, stream options.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link. Shared by s2_ap_hook.c (producer) and s2_usb3_ctl.c (consumer).
 *
 * Nothing here changes stream_ph.h: CMD_IQ_STREAM_PH keeps PH_FLAG_* in bits 0-2 of a3; the options below use
 * bits 8-11, which stream_ph.h leaves free. CMD_AP_PROBE (18) is a new command number.
 *
 * CMD_AP_BENCH (17): a0 = AP_BF_* flags, a1 = ant_mask (0 -> 0x4), a2 = bw code (0 keep, 3, 4).
 *   Reply: odji_rsp {ODJI_MAGIC, 17, status 0, len = dw_total + sizeof(ap_bench_t)}, then dw_total filler bytes
 *   (the timed DEV_WRITE calls: 1, 2, 4, 8, 16, 32, 64 KiB, AP_BENCH_DW_REPS times each; none with
 *   AP_BF_NO_DEVWRITE), then one ap_bench_t. The timings cannot be measured without sending real bytes.
 * CMD_AP_PROBE (18): a0 = address, a1 = length (bytes, multiple of 4, >= 256), a2 = ms between passes (<= 10000).
 *   Read-only. Allowed ranges: 0x73000000-0x733fffff (SHARERAM, MPU R12) and the hook RAM 0x61180000-0x611bffff.
 *   Reply: odji_rsp {ODJI_MAGIC, 18, status, sizeof(ap_probe_t)} + ap_probe_t. status 0 ok, 0xe0000005 bad range.
 */
#ifndef AP_BENCH_H
#define AP_BENCH_H

#include <stdint.h>

#define CMD_AP_PROBE        18u

#define AP_BENCH_MAGIC      0x48434e42u  /* "BNCH" */
#define AP_BENCH_VERSION    5u           /* 2: bw_found[], MPU dump opt-in; 3: build, kx_* matrix, rec_* loop; 4: ABS8, spinner, sweep, rl_* loops;
                                            5: VTASK_DELAY(0), preemption meter, E1 small writes, B1 LDM widths */
#define AP_E1_N             12u          /* v5 E1: sizes 1, 1.5, 2, 3 KiB x burn 0 / 100k / 300k cycles before each call */
#define AP_E1_REPS          16u
#define AP_B1_N             4u           /* v5 B1: LDM of 4, 8, 10, 11 registers */
#define AP_B1_INSNS         1024u
#define AP_PM_PRIO_LO       0x02u        /* v5 meter 1; meter 0 runs at AP_SPIN_PRIO */
#define AP_PM_WIN_TICKS     10u          /* windows as long as the first YIELD0 safety period, then a 1-tick sleep */
#define AP_PM_WINS          100u         /* ~1.1 s per priority */
#define AP_PM_THRESH        1000u        /* a gap between two cycle reads above this is a preemption */
#define AP_Y0_N             1000u
#define AP_PROBE_MAGIC      0x424f5250u  /* "PROB" */

/* CMD_AP_BENCH a0 flags */
#define AP_BF_DWT_UNLOCK    0x1u   /* may write DWT_LAR = 0xC5ACCE55 if the DWT is software-locked (re-locked after) */
#define AP_BF_RING_G2       0x2u   /* arm the RXDFE dump into the G2 ring instead of the old ring */
#define AP_BF_NO_DEVWRITE   0x4u   /* skip the DEV_WRITE timings (reply = header + ap_bench_t only) */
#define AP_BF_NO_DMA        0x8u   /* do not arm the RXDFE dump: no clock / write-pointer / ring-kernel numbers */
#define AP_BF_MPU_DUMP      0x10u  /* read the 16 MPU regions: writes MPU_RNR = 0..n-1 (restored, IRQs masked).
                                      Off by default (round 2): without it the bench writes no MPU register. */
#define AP_BF_NO_REC        0x20u  /* skip the record loop (kernel + DEV_WRITE); AP_BF_NO_DEVWRITE skips it too */

/*
 * Version 3 (speed round 2026-12-09). Reply: header, DEV_WRITE filler, then rec_n records of rec_len bytes (the
 * record loop: PH records of the testvec, word 0, folded table, sample_index k * PH_CHUNK_SAMPLES, the CLI checks
 * them with the testvec parser), then ap_bench_t.
 * kx_id[i] of the kernel matrix: bit 0 AP_KX_LUT16 (else the folded table), bit 20 AP_KX_Q2 (quality on both
 * words), memory region codes AP_KX_R_* of the table (bits 4-7), staging (8-11), record buffer (12-15), input (16-19).
 */
#define AP_BENCH_KX_N       14u
#define AP_BENCH_REC_N      16u    /* records per record loop (v4: 4 loops) */
#define AP_BENCH_RL_N       4u     /* v4 record loops: fold direct, LUT16 (+ob), ABS8 +ob, ABS8-D2 +ob */
#define AP_BENCH_SW_N       4u     /* v4 DEV_WRITE sweep with the spinner: 4, 8, 16, 32 KiB */
#define AP_BENCH_SW_REPS    8u
#define AP_SPIN_PRIO        0x19u  /* spinner task: one step from the command task (0x1a); the busy control shows
                                      whether it is below (spin_busy_cnt ~ 0) */
#define AP_KX_ABS8          0x2u   /* v4: ABS8 kernel (folded 32 KiB table) */
#define AP_KX_D2            0x4u   /* v4: ABS8-D2 */
#define AP_KX_OB            0x8u   /* v4: output built in the zero-wait block, burst-copied into the record */
#define AP_KX_LUT16         0x1u
#define AP_KX_Q2            0x100000u
#define AP_KX_R_RAM         0u     /* HOOK_RAM 0x61xxxxxx (uncached, ~32 cyc per LDR) */
#define AP_KX_R_DTCM        1u     /* 0x20xxxxxx */
#define AP_KX_R_ITCM        2u     /* 0x00xxxxxx */
#define AP_KX_R_SHARE       3u     /* SHARERAM 0x73xxxxxx (the RXDFE ring) */
#define AP_KX_R_OTHER       15u
#define AP_BLD_FOLD         0x1u   /* build has the folded table (stream default) */
#define AP_BLD_DTCM         0x2u   /* -DAPK_DTCM_BASE: table/staging/state/record buffers in DTCM */
#define AP_BLD_RAMOUT       0x4u   /* -DAPK_DTCM_RAMOUT: record buffers stay in HOOK_RAM */

/* CMD_IQ_STREAM_PH a2 (bw): 0 keep, 3, 4. Anything else is rejected (AP_PH_ST_BAD_BW), nothing is written.
   CMD_AP_BENCH a2 uses the same rule; a bad value gives odji_rsp {.., 17, 0xe0000004, 0} and no bench. */

/* CMD_IQ_STREAM_PH a3 extension bits (stream_ph.h PH_FLAG_* stay in bits 0-2) */
#define AP_PH_FLAG_RING_G2    0x100u  /* dump into 0x73280000 + 0x80000 (out of the foreign window) */
#define AP_PH_FLAG_INLINE     0x200u  /* run in the command task: needs a0 = 1..AP_PH_INLINE_MAX, ends by chunk count,
                                         a dead pipe, a stalled producer or AP_PH_INLINE_TICKS. Never a fallback:
                                         without this bit the stream runs in the worker or is rejected. */
#define AP_PH_FLAG_WORD1      0x400u  /* single antenna: read word 1 of the 8-byte step; pair without SELECT: lane B */
#define AP_PH_FLAG_DWT_UNLOCK 0x800u  /* as AP_BF_DWT_UNLOCK, for the stream's m7_cycles */
#define AP_PH_FLAG_DIRECT     0x8000u /* round 6 A/B: no zero-wait output block, kernel stores go into the record */
#define AP_PH_FLAG_LUT16      0x1000u /* speed round A/B: the old 16 KiB run-time table (g_lut, RAM or DTCM) instead of
                                         the folded 4 KiB const table in ITCM (default); same output bit for bit */

#define AP_PH_INLINE_MAX      2000u   /* inline: at most 2000 records (~2 s) */
#define AP_PH_INLINE_TICKS    10000u  /* inline: hard end after 10000 ticks whatever happens */

/* ph_hdr_t.flags bits added by lane B (stream_ph.h uses 0x01-0x08; the parsers ignore unknown bits) */
#define AP_PH_HF_FOREIGN      0x10u   /* old ring: the record read steps [0x5000, 0x14000), which another DMA also
                                         writes (byte offsets 0x28000-0x9ffff); the payload there may be foreign */
#define AP_PH_HF_INLINE       0x20u   /* the stream runs in the command task (AP_PH_FLAG_INLINE), not in the worker */

/*
 * CMD_IQ_STREAM_PH end (round 2). Every CMD_IQ_STREAM_PH gets exactly one trailer, after its last record and
 * before the reply to the command that stopped it:
 *   odji_rsp {AP_PH_ODJI_MAGIC, 16, status, sizeof(ap_ph_end_t)} + ap_ph_end_t
 * status 0: the stream ran and `reason` says why it ended. status != 0: rejected, no record was sent.
 * The wire is always record-aligned: a stop request is honoured only between records.
 * Hosts must keep reading bulk IN until the reply of their stop command (PING) arrives.
 */
#define AP_PH_ODJI_MAGIC      0x494a444fu
#define AP_PH_ST_BAD_BW       0xe0000004u  /* a2 not 0, 3 or 4 */
#define AP_PH_ST_INLINE_N     0xe0000007u  /* AP_PH_FLAG_INLINE with a0 == 0 or a0 > AP_PH_INLINE_MAX */
#define AP_PH_ST_NO_WORKER    0xe0000008u  /* the worker task could not be created (no silent inline fallback) */
#define AP_PH_ST_FM_OFF       0xe000000fu  /* margin step 0: FM (no a3 0x2000 / 0x4000) asked from a hook built without
                                              AP_HOOK_FM; the default live hook streams ABS8 / ABS8-D2 only */

#define AP_PH_END_DONE        0u   /* a0 records sent */
#define AP_PH_END_STOP        1u   /* a new command arrived (worker mode) */
#define AP_PH_END_STALL       2u   /* the producer did not move for 500 ticks */
#define AP_PH_END_TRACK       3u   /* the write pointer stayed outside the ring for 500 ticks */
#define AP_PH_END_SEND        4u   /* 500 failed writes in a row (host gone) */
#define AP_PH_END_TIME        5u   /* inline time limit */
#define AP_PH_END_NOSTART     6u   /* the write pointer never came into the ring */
#define AP_PH_END_REJECT      7u   /* status != 0 */

#define AP_PH_END_MAGIC       0x31444e45u  /* "END1" */

typedef struct {
    uint32_t magic, size, reason, mode;       /* mode: 0 worker, 1 inline */
    uint64_t samples;                         /* payload bytes sent */
    uint32_t a0, a1, a2, a3;                  /* the request as received */
    uint32_t records, gaps, overruns, foreign, switches;
    uint32_t sleeps, yields;                  /* all sleeps; sleeps forced by the work bound */
    uint32_t max_run_recs, max_run_ticks;     /* most records / ticks between two sleeps */
    uint32_t send_retries, lap_est, cps256, rate_khz;
    uint32_t cmds_dropped;                    /* commands dropped earlier because a stream did not stop in 2 s */
    uint32_t bw_found[4];                     /* scan BW words before the stream (G3 0x71286ab0/abc/ac4/ac8, N3 [0]) */
    uint32_t bw_written;                      /* bw code the stream wrote (round 6: a2 = 0 writes 4; 0 = testvec) */
    uint32_t meas_steps, meas_cyc;            /* round 6: producer steps in cycles at the start (step rate) */
    /* round 7 (margin plan step 1), appended only (old parsers read magic + size): time accounting of the record
       loop, cycles summed per event (each interval is far below the 6.9 s wrap of the 32-bit counter).
       wall = kern + write + sleep_forced + sleep_wait + other (loop bookkeeping, track, plan).
       covered = payload_steps / stream_steps is the real time coverage (records / (records + gaps) is not). */
    uint32_t write_calls;                     /* 124: DEV_WRITE calls for records (failed ones included) */
    uint64_t kern_cyc_sum;                    /* 128: record build, = sum of m7_cycles */
    uint64_t write_cyc_sum;                   /* 136: DEV_WRITE calls for records */
    uint64_t sleep_cyc_forced;                /* 144: work-bound / safety 1-tick sleeps + zero-tick yields */
    uint64_t sleep_cyc_wait;                  /* 152: 1-tick sleeps for no data, send retries, pointer outside */
    uint64_t wall_cyc;                        /* 160: loop start to loop end */
    uint64_t payload_steps;                   /* 168: ring steps sent (D2: 2 per payload byte) */
    uint64_t stream_steps;                    /* 176: ring steps from the first record's start to the last one's end */
    uint32_t write_cyc_max;                   /* 184: longest single DEV_WRITE call */
    uint32_t safe_ticks;                      /* 188: AP_PH_FLAG_YIELD0 safety period in use (0 = old yield rule) */
    uint32_t yield0s;                         /* 192: zero-tick yields (VTASK_DELAY(0)) */
    uint32_t sleep_cyc_max;                   /* 196: longest single sleep or yield */
    /* round 8, appended: the time base of the coverage headline and the guards of steps 1-3 */
    uint32_t wall_ticks;                      /* 200: RTOS ticks from loop start to loop end (1 tick = 1 ms) */
    uint32_t tick_cyc;                        /* 204: cycles per tick (SysTick reload + 1; 0 = unknown) */
    uint32_t trk_rejects;                     /* 208: pointer readings the tracker refused (ahead of the clock) */
    uint32_t forced_min_cyc;                  /* 212: shortest YIELD0 safety sleep (>= 1 tick boundary to boundary) */
    uint32_t backlog_max_seen;                /* 216: largest backlog (steps) seen by the planner before a skip */
    uint32_t piece_writes;                    /* 220: DEV_WRITE pieces of records (AP_PH_FLAG_PIECES) */
    /* round 9, appended and SENT ONLY WITH AP_PH_FLAG_ARM2 (arm_attempts != 0): size 280; without the flag the
       trailer is 224 B as in round 8. Reads only: DUMP_CTL words are L1C DTCM, CUR_NF is L1C RAM. */
    uint32_t arm_attempts;                    /* 224: arms done (1..APK_ARM2_TRIES) */
    uint32_t arm_start_ticks;                 /* 228: ticks from the arm to the writer in the ring (first start; ~0 never) */
    uint32_t arm_hold_cyc;                    /* 232: shortest stop hold before a latch release (>= 1 tick = B1 gap) */
    uint32_t arm_dump_base;                   /* 236: dump register base used (*0x71202780 or the fallback) */
    uint32_t arm_ctl_found;                   /* 240: L1C_RXDFE_DUMP_CTL before the first stop */
    uint32_t arm_ctl_last;                    /* 244: L1C_RXDFE_DUMP_CTL after the last arm (start or give-up) */
    uint32_t arm_cnt_last;                    /* 248: L1C_RXDFE_DUMP_CTL + 0x10 then (free-visor: subframes, bits 16-23) */
    uint32_t arm_wp_last;                     /* 252: base + 0x5c then */
    uint32_t arm_nf_found;                    /* 256: L1C_RF_CUR_NF before the arm (G3: cur_bw << 16 | cur_nf) */
    uint32_t arm_nf_last;                     /* 260: L1C_RF_CUR_NF after the last probe or give-up */
    uint32_t arm_probe_rej[3];                /* 264: tracker rejects + outside readings in the probe after each start */
    uint32_t arm_probe_reads;                 /* 276: pointer readings in all probes */
} ap_ph_end_t;                                /* 280 bytes (224 sent without ARM2; 200 in round 7, 124 before) */
#define AP_PH_END_SIZE_R8     224u            /* the trailer without AP_PH_FLAG_ARM2 */

/* Round 9: arming for the L1C2 mute-lock (stream/ap_STATUS.md round 9 step 1). Off: ph_dma_arm() as in round 8.
   On: (1) stop = DUMP_CTL 0 + latch on, held >= 1 whole tick before the release (free-visor's settle gap, sim/patches/03
   and cs_arm_hw: VTASK_DELAY(2); GPL-3.0-or-later, idea and register facts only, no code copied); (2) up to
   APK_ARM2_TRIES arms of APK_ARM2_WAIT ticks each for the writer to come into the ring (free-visor budgets 140-500
   ticks per window; the stock idle cycle is ~507 ms); (3) after a start a APK_ARM2_PROBE-tick tracker probe; rejects
   -> stop held APK_ARM2_HOLD ticks, arm again (bench side effect test); (4) the arm state in the trailer (+56 B).
   The mute-lock words themselves are AnalG3N's (yi5, MIT), written by the bring-up, not by the hook. */
#define AP_PH_FLAG_ARM2       0x80000u
/* Round 10 corrective test (default off, needs ARM2): the first stop is held APK_ARM2_LONG ticks (> one ~507 ms stock
   scan cycle) instead of 2, so the L1C sees every scan state with our dump stopped before the start. */
#define AP_PH_FLAG_ARM2_LONG  0x100000u
#define APK_ARM2_LONG         600u
/* Round 11 (default off): rate-adaptive tracker for the BAD bring-up state, where the RXDFE dump runs at 30.72 MS/s
   for part of every ~0.5 s scan cycle (FINDINGS lb10b, cause A). The tracker classifies the pointer advance in windows
   of >= 0.25 ms as 1x or 2x (no reject for a 2x advance), the reader decimates 2x data by 2 (pick-one, even ring
   steps) and keeps records, sample_index and payload_steps at 15.36 MS/s; across a flip it skips +-2 tolerances
   around the estimated flip point (one GAP). Live streams only; bit 23 (bits 20-22 are the piece size, 24-31 SAFE).
   Flags table (a3): 0x1 SELECT, 0x2 TESTVEC, 0x4 MRC, 0x100 RING_G2, 0x200 INLINE, 0x400 WORD1, 0x800 DWT_UNLOCK,
   0x1000 LUT16, 0x2000 ABS8, 0x4000 ABS8_D2, 0x8000 DIRECT, 0x10000 YIELD0, 0x20000 PIECES, 0x40000 Y0_FORCE,
   0x80000 ARM2, 0x100000 ARM2_LONG (= piece-size bit 20 too: PIECES + ARM2_LONG gives 1024 B pieces), 0x800000 X2,
   bits 20-22 piece size x 512, bits 24-31 SAFE ticks.
   Round 12 (X2 v2, replaces the round-11 pointer-rate windows under the same bit): CUR_NF is the rate key. The tracker
   learns NF -> rate from 1 ms pointer windows (armdiag's classification; the ARM2 probe and the stream both learn),
   reads each NF's data with its stride and skips a margin each side of a rate change (one GAP); NFs of one rate
   (GOOD) change without a gap. a3 bits 5-6 = margin 3840 << m steps (1: 7680, 2: 15360, 3: 30720; 0 = 15360 =
   0.5 ms at 2x). Ignored with RING_G2. */
#define AP_PH_FLAG_X2         0x800000u
#define AP_PH_X2M_SHIFT       5u
/* Round 12 step 2 (time model, live only): a writer stall (the pointer slower than the clock, no catch-up after it)
   adds its length to the sample index at the stall's ring position, and that record carries PH_HF_GAP, so the index
   follows air time. The reader waits at an undecided stall (deficit >= 1/8 ms, no nominal reading since); a frozen
   reading (catch-up) adds nothing. apk_tm() in ap_ph_kernel.h. Off: the old index byte for byte. */
#define AP_PH_FLAG_TM         0x8u
/* Round 12 step 3 (with YIELD0): skip once more than 2 chunks wait and keep 1 (default: more than 3, keep 2). */
#define AP_PH_FLAG_SKIP2      0x10u

/* Round 8 step 1: the coverage headline = payload steps / (wall ticks x steps per tick), x 100000 (milli-percent).
   It needs no ring pointer, so a pointer glitch cannot inflate the denominator (round-6 bug: stream_steps grew
   at 21.7 MS/s). Hosts with a 200-byte trailer pass wall_cyc / 624000. */
static inline uint64_t ap_cover_x1e5(uint64_t payload_steps, uint64_t wall_ticks, uint32_t rate_khz)
{
    const uint64_t den = wall_ticks * (uint64_t)(rate_khz ? rate_khz : 15360u);
    return den ? payload_steps * 100000ull / den : 0ull;
}

/* round 7 (margin plan step 3): a3 bit 16 = zero-tick yield after each record, VTASK_DELAY(1) only for no data and
   send retries, plus a forced 1-tick sleep once none happened for SAFE ticks; SAFE = a3 bits 24-31 (0 -> 20).
   Without the bit the old rule (sleep after 4 records or 2 ticks) runs unchanged. */
#define AP_PH_FLAG_YIELD0     0x10000u
#define AP_PH_SAFE_SHIFT      24u
/* round 8 step 3: each record goes out in pieces of (a3 bits 20-22) x 512 B (0 -> 3 = 1536 B; 2..4 allowed), one
   record behind: record k-1's pieces are written between the 256-step blocks of record k, so a header is final
   before its first byte goes out. Off: the old one-call path. */
#define AP_PH_FLAG_PIECES     0x20000u
#define AP_PH_PIECE_SHIFT     20u
#define AP_PH_PIECE_DEFAULT   1536u
/* round 8 step 2: YIELD0 is proven only for ABS8-D2 (r6: ABS8 + YIELD0 reset the M7). The hook, the CLI and the
   daemon refuse YIELD0 with any other format unless this bit is set as well. */
#define AP_PH_FLAG_Y0_FORCE   0x40000u
#define AP_PH_ST_Y0_FMT       0xe0000010u  /* YIELD0 without ABS8-D2 and without AP_PH_FLAG_Y0_FORCE */
#define AP_PH_Y0_REFUSED(a3)  ((((a3) & AP_PH_FLAG_YIELD0) != 0u) && (((a3) & AP_PH_FLAG_ABS8_D2) == 0u) && \
                               (((a3) & AP_PH_FLAG_Y0_FORCE) == 0u))

#define AP_RING_OLD_BASE    0x731d8000u
#define AP_RING_OLD_LEN     0x001e0000u
#define AP_RING_G2_BASE     0x73280000u
#define AP_RING_G2_LEN      0x00080000u
/* Round 13 item 1 (default off): a3 bit 7 = RING_C, the dump ring is the old ring's part after the foreign window:
   0x73280000 (old byte offset 0xa8000 = the lead's probed-clean G2 start) to the old end 0x733b8000, 0x138000 B =
   159744 steps (10.4 ms at 15.36 MS/s, 5.2 ms at 2x). Evidence (stream/ap_r13_ring.py on the w2 captures, start
   offset fitted by the 0x10 flag with 0 mismatches): |d| > 2.6 rad jumps 2.2-2.4x inside steps [20K, 80K), 1.0x from
   80K on; this part 0.99-1.00x mean. Backlog rule as the old ring (4 chunks). X2 allowed (a 2x lap is 5.2 ticks).
   RING_G2 wins when both bits are set. */
#define AP_PH_FLAG_RING_C   0x80u
#define AP_RING_C_BASE      0x73280000u
#define AP_RING_C_LEN       0x00138000u

#define AP_BENCH_DW_N       7u
#define AP_BENCH_DW_REPS    3u
#define AP_BENCH_WP_N       32u
#define AP_BENCH_RD_BYTES   65536u

/* ap_bench_t.status bits */
#define AP_BS_DMA_OK        0x01u  /* write pointer came into the ring */
#define AP_BS_CAL_OK        0x02u  /* clock calibration against the write pointer finished */
#define AP_BS_DW_FAIL       0x04u  /* at least one DEV_WRITE sequence failed */
#define AP_BS_DWT_UNLOCKED  0x08u  /* LAR was written (AP_BF_DWT_UNLOCK and LSR said locked) */

typedef struct {
    uint32_t magic, version, size, flags, status;
    /* timers: cyc_src 1 = DWT CYCCNT, 2 = SysTick composite (tick * (RVR+1) + RVR - CVR), 0 = none */
    uint32_t demcr_found, dwt_ctrl_found, dwt_lsr_found, cyc_src;
    uint32_t syst_csr, syst_rvr, syst_calib;
    uint32_t tick_n, tick_cyc;               /* cycles over tick_n XTASK_GET_TICK ticks */
    /* RXDFE dump used for the live numbers */
    uint32_t dump_base, ring_base, ring_len, ant_mask, bw_code, l1c_bw_word;
    /* clock against the write pointer: the producer advanced wp_cal_steps 8-byte steps in wp_cal_cyc cycles.
       clock = wp_cal_cyc / wp_cal_steps * step rate (15.36 MS/s at bw 4). */
    uint32_t wp_cal_steps, wp_cal_cyc;
    /* write-pointer granularity: wp_reads register reads took wp_read_cyc cycles; the first wp_changes changes:
       wp_delta[i] bytes moved, wp_dcyc[i] cycles since the previous change */
    uint32_t wp_reads, wp_read_cyc, wp_changes;
    uint32_t wp_delta[AP_BENCH_WP_N], wp_dcyc[AP_BENCH_WP_N];
    /* read throughput: cycles to read rd_bytes, best of 3 (bytes/cycle = rd_bytes / value) */
    uint32_t rd_bytes;
    uint32_t rd_ring_ldr, rd_ring_ldrd, rd_ring_ldm8;
    uint32_t rd_ram_ldr, rd_ram_ldrd, rd_ram_ldm8;
    /* T2 kernel (stage + fmk_one_block [+ quality]) for kern_steps steps */
    uint32_t lut_build_cyc, kern_steps;
    uint32_t kern_ram_cyc, kern_ring_cyc, kern_ring_pair_cyc;
    /* DEV_WRITE of dw_size bytes from hook RAM: min / max cycles over dw_reps, failed calls */
    uint32_t dw_reps;
    uint32_t dw_size[AP_BENCH_DW_N], dw_min[AP_BENCH_DW_N], dw_max[AP_BENCH_DW_N], dw_fail[AP_BENCH_DW_N];
    /* SCB, caches, TCM, MPU (regions read through MPU_RNR, which is restored) */
    uint32_t cpuid, ccr, actlr, clidr, ctr, ccsidr, csselr;
    uint32_t itcmcr, dtcmcr, ahbpcr, cacr, ahbscr;
    uint32_t mpu_type, mpu_ctrl, mpu_rnr_found;
    uint32_t mpu_rbar[16], mpu_rasr[16];      /* only with AP_BF_MPU_DUMP, else 0 */
    uint32_t bw_found[4];                     /* scan BW words before the bench wrote any (see ap_ph_end_t) */
    /* version 3 */
    uint32_t build, dtcm_base, dtcm_bytes;    /* AP_BLD_* */
    uint32_t kx_n;                            /* kernel matrix: kx_cyc[i] cycles for kern_steps steps, layout kx_id[i] */
    uint32_t kx_id[AP_BENCH_KX_N], kx_cyc[AP_BENCH_KX_N];
    /* record loop: rec_n x (apk_record + DEV_WRITE of rec_len bytes) back to back, as the stream does it */
    uint32_t rec_n, rec_len, rec_kx_id;       /* rec_kx_id: layout as kx_id */
    uint32_t rec_total_cyc, rec_kern_cyc, rec_write_cyc, rec_write_max, rec_fail;
    /* version 4 (round 6). Reply order: header, dw filler, sweep filler, the rl_n record loops, ap_bench_t. */
    uint32_t a8_build_cyc;                    /* folded ABS8 table build; 0 = no TCM fast region (no ABS8, no ob) */
    uint32_t cp_bytes, cp_burst_cyc, cp_word_cyc, cp_byte_cyc;   /* ob -> HOOK_RAM: LDM/STM8, STR, STRB */
    uint32_t spin_ok, spin_idle_cnt, spin_idle_cyc, spin_busy_cnt, spin_busy_cyc;  /* spinner while we sleep/spin */
    uint32_t sw_reps;
    uint32_t sw_size[AP_BENCH_SW_N], sw_cyc[AP_BENCH_SW_N], sw_max[AP_BENCH_SW_N], sw_spin[AP_BENCH_SW_N];
    uint32_t sw_fail[AP_BENCH_SW_N];
    uint32_t rl_n;                            /* record loops of rec_n testvec records each, layout rl_id as kx_id */
    uint32_t rl_id[AP_BENCH_RL_N], rl_len[AP_BENCH_RL_N], rl_total[AP_BENCH_RL_N], rl_kern[AP_BENCH_RL_N];
    uint32_t rl_write[AP_BENCH_RL_N], rl_fail[AP_BENCH_RL_N];
    /* version 5 (round 7, margin plan step 2), appended. Reply order: header, dw filler, sweep filler, E1 filler,
       the record loops, ap_bench_t. */
    uint32_t y0_n, y0_cyc, y0_max, y0_ticks;  /* (a) y0_n x VTASK_DELAY(0): cycles total / longest call, tick delta */
    uint32_t pm_ok, pm_win_ticks, pm_wins;    /* (b) preemption meter: pm_wins windows of pm_win_ticks + 1-tick sleep;
                                                 pm_ok bit i = meter i finished (i 0: prio 0x19, 1: prio 0x02) */
    uint32_t pm_prio[2], pm_cyc[2];           /* metered cycles (inside the windows) */
    uint32_t pm_pre_cyc[2], pm_pre_n[2], pm_pre_max[2];   /* gaps > AP_PM_THRESH cycles: sum, count, longest */
    uint32_t e1_n;                            /* (c) DEV_WRITE calls per E1 row */
    uint32_t e1_size[AP_E1_N], e1_burn[AP_E1_N], e1_sum[AP_E1_N], e1_max[AP_E1_N], e1_calls[AP_E1_N], e1_fail[AP_E1_N];
    uint32_t b1_n;                            /* (d) LDM instructions per row, best of 3, from AP_RING_OLD_BASE */
    uint32_t b1_regs[AP_B1_N], b1_cyc[AP_B1_N];
} ap_bench_t;

typedef struct {
    uint32_t magic, addr, len, ms, status;
    uint32_t nblk, blk_bytes;
    uint32_t t0_tick, t1_tick, pass_cyc;     /* ticks at the start of each pass; cycles of pass 0 */
    uint32_t hash0, hash1, changed_blocks;
    uint32_t blk_hash0[64], blk_hash1[64];   /* FNV-1a over the 32-bit words of each block */
} ap_probe_t;

/* Round 10: the arm lottery after a bring-up (GOOD / BAD / NOSTART), see ap_STATUS.md round 10. BAD = the dump write
 * pointer runs at 2x the step rate (30.72 MS/s-equivalent) for part of the time; the stream's tracker, clocked for
 * 15.36, refuses those readings and waits (8.7 MS/s index, ~45 % sleep_wait). CMD_AP_ARMDIAG measures it directly.
 * CMD_AP_ARMDIAG (20): a0 = ant mask (0 -> 0x0c), a1 = hold ticks between halt and go (0 = the round-8 arm, same tick;
 * <= AP_AD_HOLD_MAX), a2 = probe ticks (0 -> AP_AD_TICKS_DEF, <= AP_AD_TICKS_MAX), a3 = AP_AD_* flags.
 * Writes only what every phstream row writes: set_bw_code(4) (skipped with AP_AD_NOBW), ph_dma_halt + ph_dma_go into
 * the old ring (none with AP_AD_NOARM), ph_dma_stop at the end. Then reads only: the write pointer + CUR_NF once per
 * tick (apk_diag_note), lag-1/2 statistics of the ring behind the pointer (apk_diag_corr), DUMP_CTL, DUMP_CTL + 0x10,
 * base + 0x5c, the 4 scan-slot words before and after. Reply: odji_rsp {ODJI_MAGIC, 20, status, size} + ap_armdiag_t. */
#define CMD_AP_ARMDIAG      20u
#define AP_ARMDIAG_MAGIC    0x47444d41u  /* "AMDG" */
#define AP_AD_NOARM         0x1u         /* no write at all: measure what the engine does now */
#define AP_AD_NOBW          0x2u         /* arm without the scan-slot BW write (the stream always writes bw 4) */
#define AP_AD_TICKS_DEF     200u
#define AP_AD_TICKS_MAX     1000u
#define AP_AD_HOLD_MAX      2000u
#define AP_AD_WAIT          200u         /* ticks for the writer to come into the ring */
#define AP_AD_CORR_N        2048u        /* steps of ring content per statistics block */
#define AP_AD_GOOD          0u
#define AP_AD_BAD           1u
#define AP_AD_NOSTART       2u
#define AP_AD_ODD           3u
#define AP_DC_NONE          0u           /* interval classes of apk_diag_note */
#define AP_DC_STALL         1u           /* < 0.1x the nominal step rate */
#define AP_DC_X1            2u           /* 0.85-1.15x */
#define AP_DC_X2            3u           /* 1.7-2.3x */
#define AP_DC_OTHER         4u

typedef struct {
    uint32_t steps, tick_cyc, spt;                /* ring steps, cycles per tick, nominal steps per tick */
    uint32_t have, last_off, last_cyc, last_cls;
    uint32_t n, stall, x1, x2, other, outs, longs; /* intervals by class; readings outside the ring; intervals > 3 ticks */
    uint32_t r_min, r_max;                         /* interval rate, x1000 of nominal */
    uint32_t flips;                                /* x1 <-> x2 changes */
    uint32_t nf_val[2], nf_x1[2], nf_x2[2], nf_more;   /* first two CUR_NF values; x1 / x2 intervals ending on each */
    uint32_t sum_steps, sum_cyc;                   /* over the classed intervals */
} ap_diag_cnt_t;

typedef struct {
    uint32_t magic, ant_mask, hold_ticks, probe_ticks, flags, status, verdict, bw_written;
    uint32_t base, ctl_found, cnt_found, wp_found, nf_found, slot_found[4];   /* before any write */
    uint32_t start_ticks, hold_cyc;                /* start_ticks 0xffffffff: the writer never came into the ring */
    uint32_t ctl_last, cnt_last, wp_last, nf_last, slot_last[4];             /* after the probe, before the stop */
    ap_diag_cnt_t d;
    int32_t corr_x1[4], corr_x2[4];                /* first X1 / X2 interval: n, r1, r2 (x1000, lane A I), even/odd
                                                      power x1000 (by absolute ring step); n 0 = none */
} ap_armdiag_t;

#endif /* AP_BENCH_H */
