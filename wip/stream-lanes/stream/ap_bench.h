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
#define AP_BENCH_VERSION    2u           /* 2: bw_found[], MPU dump opt-in */
#define AP_PROBE_MAGIC      0x424f5250u  /* "PROB" */

/* CMD_AP_BENCH a0 flags */
#define AP_BF_DWT_UNLOCK    0x1u   /* may write DWT_LAR = 0xC5ACCE55 if the DWT is software-locked (re-locked after) */
#define AP_BF_RING_G2       0x2u   /* arm the RXDFE dump into the G2 ring instead of the old ring */
#define AP_BF_NO_DEVWRITE   0x4u   /* skip the DEV_WRITE timings (reply = header + ap_bench_t only) */
#define AP_BF_NO_DMA        0x8u   /* do not arm the RXDFE dump: no clock / write-pointer / ring-kernel numbers */
#define AP_BF_MPU_DUMP      0x10u  /* read the 16 MPU regions: writes MPU_RNR = 0..n-1 (restored, IRQs masked).
                                      Off by default (round 2): without it the bench writes no MPU register. */

/* CMD_IQ_STREAM_PH a2 (bw): 0 keep, 3, 4. Anything else is rejected (AP_PH_ST_BAD_BW), nothing is written.
   CMD_AP_BENCH a2 uses the same rule; a bad value gives odji_rsp {.., 17, 0xe0000004, 0} and no bench. */

/* CMD_IQ_STREAM_PH a3 extension bits (stream_ph.h PH_FLAG_* stay in bits 0-2) */
#define AP_PH_FLAG_RING_G2    0x100u  /* dump into 0x73280000 + 0x80000 (out of the foreign window) */
#define AP_PH_FLAG_INLINE     0x200u  /* run in the command task: needs a0 = 1..AP_PH_INLINE_MAX, ends by chunk count,
                                         a dead pipe, a stalled producer or AP_PH_INLINE_TICKS. Never a fallback:
                                         without this bit the stream runs in the worker or is rejected. */
#define AP_PH_FLAG_WORD1      0x400u  /* single antenna: read word 1 of the 8-byte step; pair without SELECT: lane B */
#define AP_PH_FLAG_DWT_UNLOCK 0x800u  /* as AP_BF_DWT_UNLOCK, for the stream's m7_cycles */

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
    uint32_t bw_written;                      /* bw code the stream wrote (0 = none) */
} ap_ph_end_t;

#define AP_RING_OLD_BASE    0x731d8000u
#define AP_RING_OLD_LEN     0x001e0000u
#define AP_RING_G2_BASE     0x73280000u
#define AP_RING_G2_LEN      0x00080000u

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
} ap_bench_t;

typedef struct {
    uint32_t magic, addr, len, ms, status;
    uint32_t nblk, blk_bytes;
    uint32_t t0_tick, t1_tick, pass_cyc;     /* ticks at the start of each pass; cycles of pass 0 */
    uint32_t hash0, hash1, changed_blocks;
    uint32_t blk_hash0[64], blk_hash1[64];   /* FNV-1a over the 32-bit words of each block */
} ap_probe_t;

#endif /* AP_BENCH_H */
