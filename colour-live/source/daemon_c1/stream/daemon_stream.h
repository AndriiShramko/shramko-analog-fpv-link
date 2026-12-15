/*
 * daemon_stream.h -- record parser, line timing and sdr_rows_shm writer for s2_sdr_daemon --stream / --replay.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane D, 2026-12-08). Own code.
 *
 * Portable and freestanding (no libc): the same code runs in the daemon (aarch64, raw syscalls) and in the host test
 * stream/daemon_test.c. The includer defines two hooks before including this file:
 *   DSTR_NOW_NS()        CLOCK_MONOTONIC in ns (uint64_t)
 *   DSTR_FUTEX_WAKE(w)   FUTEX_WAKE on the shared word w (volatile uint32_t *), INT_MAX waiters
 *
 * Byte stream -> records: USB transfers (or file reads) of any size are pushed with dstr_push(). A record is
 * [ph_hdr_t][n bytes]; records are consumed by length, so a payload byte pattern can never cut a record. If a header
 * is bad (magic, n, lane or codes_per_pi), the parser drops one byte and scans for the next "PHS1" (resync).
 * A record that spans two transfers is joined in a 64 KiB stage buffer; whole records are fed in place (no copy).
 *
 * Gaps: sample_index != previous index + n is a gap (counted, never repaired by counting bytes); the decoder gets
 * the true index and advances its line counter across the jump. A backwards index (stream restart) resets the clock
 * model. PH_HF_LANE_SWITCH (or a change of lane) calls cvbs_stream_lane_switch().
 *
 * Line age (what analog.status calls age_*):
 *   The M7 stamps no wall clock, so the on-air time of sample s is estimated from the records themselves:
 *     off   = min over the last 1-2 windows of (reap_ns(record) - t(record_end_index)),   t(i) = i / fs in ns
 *   (round 7: window off_win_ns, default DSTR_OFF_WIN_NS = 100 ms, so 100-200 ms; it was 1 s. A short window follows
 *   a sample clock that is off its nominal rate: 1000 ppm moved the 1-2 s minimum by up to 2 ms.)
 *     air(s) = off + t(s)
 *   The fastest record of the window defines "on air"; its own transport (M7 chunk fill + kernel + USB, about one
 *   chunk) is a constant floor that this cannot see and that the lead measures end to end with the camera (G3).
 *   age(line) = CLOCK_MONOTONIC when the row is stored in shm - air(sync_index + line_len)
 *   It therefore contains: waiting for the rest of the chunk after the line's last sample, the decoder's filter
 *   delay, reaper wake and scheduling jitter above the best record, and the decode time itself.
 *   rec_lat = reap_ns - air(record_end_index) per record: the reader-side jitter alone.
 *   lag (samples) = index of the end of the data fed so far - line end index, at the callback: decoder-added delay.
 *   Blind spot: off is a minimum over 1-2 s, so a backlog that stays constant for that long moves off with it and
 *   cancels out of age. The backlog is therefore reported separately (reap batch sizes, pass_span, drop counters).
 *
 * Latest wins (round 2): when the decoder falls behind, stale data is parsed for the counters but not decoded.
 *   --stream: a reap pass (dstr_urbq_pass) takes at most nu completed URBs; if it took drop_batch or more, all but
 *   the newest are skipped (dstr->skip). --replay --realtime: a record that is more than the threshold late is
 *   skipped. The decoder sees the jump in sample_index like a gap and keeps its line counter, so the picture goes on
 *   from the newest data and latency never grows. Skipped data is counted in drop_records / drop_samples, not as a
 *   transport gap (idx_gaps).
 *   Round 3: the hardware sends one record as about 5-8 USB transfers (a short packet ends each URB), so a count of
 *   URBs says nothing about records. --stream now decides per record (latest_ns, default 3 ms): a record is skipped
 *   only if a newer whole record is already in hand (bytes after it in this buffer and in the rest of the reap batch,
 *   rest_now >= 32 + n) AND it is older than latest_ns (clock-model age at the decision, or the in-hand bytes alone
 *   span latest_ns). A record that is late because the M7 was late, with nothing newer waiting, is always decoded.
 *   The old URB-count rule (drop_batch) stays for A/B. URB depth is sized in bytes: dstr_urbs_for(queue bytes).
 *
 * Stream end (round 3): every CMD_IQ_STREAM_PH ends with one trailer, record-aligned (stream/ap_bench.h, lane B):
 *   odji_rsp {ODJI magic, CMD_IQ_STREAM_PH, status, len} + ap_ph_end_t (len bytes, magic "END1").
 *   At a record boundary an "ODJI" start is staged like a header: the first 20 bytes decide (cmd 16, 8 <= len <= 4096,
 *   "END1"), then 16 + len bytes are staged and status / reason / counters are copied into dstr_t (end_*, ended++).
 *   Anything else that starts with "ODJI" is resync garbage as before (trl_bad). dstr_trailer_scan() finds it in a
 *   drained transfer after the stream was stopped.
 *
 * Field parity: the writer passes the decoder's field number through unchanged (lane A, cvbs_stream.c):
 *   decoder field 0 = V sync in phase with H (NTSC field 1) -> SDR_FIELD_EVEN (0)
 *   decoder field 1 = V sync at mid-line     (NTSC field 2) -> SDR_FIELD_ODD  (1)
 */
#ifndef DAEMON_STREAM_H
#define DAEMON_STREAM_H

#include <stdint.h>
#include "stream_ph.h"
#include "sdr_rows_shm.h"
#include "cvbs_stream.h"

#ifndef DSTR_NOW_NS
#error "define DSTR_NOW_NS() before including daemon_stream.h"
#endif
#ifndef DSTR_FUTEX_WAKE
#error "define DSTR_FUTEX_WAKE(w) before including daemon_stream.h"
#endif
#ifndef DSTR_CLOCK_REBASE
#define DSTR_CLOCK_REBASE() ((void)0)   /* optional: re-sync a cheap per-line clock once per record */
#endif

#define DSTR_HBINS      4096u    /* linear bins of `unit` (age: 10 us, so 0 .. 40.96 ms) */
#define DSTR_OBINS      1024u    /* overflow tier above that: bins of DSTR_OSCALE units (age: 640 us, up to ~0.7 s) */
#define DSTR_OSCALE     64u
#define DSTR_AGE_CEIL_NS 20000000ull   /* the owner's 20 ms glass-to-glass ceiling: lines older than this are counted */
#define DSTR_STAGE      65536u
#define DSTR_H_AGE      0      /* ns, 10 us bins */
#define DSTR_H_REC      1      /* ns, 10 us bins */
#define DSTR_H_LAG      2      /* samples, 16-sample bins */
#define DSTR_H_M7       3      /* M7 cycles per record, 256-cycle bins */
/* round 5 D2: per-line stage ages on CLOCK_MONOTONIC (ns, 1 us bins); fill + arrive + decode + shm = e2e per line */
#define DSTR_H_FILL     4      /* air(record end) - air(line end): the line waits for the rest of its record */
#define DSTR_H_ARRIVE   5      /* reap_ns - (off + air(record end)): record arrival at the A55 (rec_lat per line) */
#define DSTR_H_DECODE   6      /* line callback - reap_ns: queue + decode until the row is ready */
#define DSTR_H_SHM      7      /* row published (write_seq stored, futex woken) - line callback */
#define DSTR_H_E2E      8      /* row published - (off + air(line end)) */
#define DSTR_H_HOLD     9      /* round 7: line callback - reap_ns of the record holding the line's sync edge */
#define DSTR_NH         10
#define DSTR_OFF_WIN_NS 100000000ull   /* round 7: min-offset window (off = min over the last 100-200 ms); was 1 s */
#define DSTR_RR         8u             /* round 7: recent decoded records kept for the per-row hold stamp */
#define DSTR_CLK_GATE_NS 100000ll      /* round 7: |cntvct -> CLOCK_MONOTONIC drift| gate, 0.1 ms */
#define DSTR_HAS_R7     1              /* round 7: hold stamp, off window, clock drift log, rows / clean in live */
#define DSTR_PLAUS_BYTES (2u * DSTR_STAGE)   /* after this many resync bytes a header no longer has to fit seq/index */
#ifndef DSTR_MAX_URBS
#define DSTR_MAX_URBS   64u
#endif
#define DSTR_HAS_LATEST 1                    /* round 3 step 2: latest wins per record, URB queue sized in bytes */
#define DSTR_HAS_ABS8   1                    /* round 3 step 3: ABS8 and DECIM2 records */
/* ABS8 (PLAN step 5): payload uint8 absolute phase, 256 codes = 2 pi, 1 B per ring step; the daemon makes the lag-1
 * int8 difference mod 256 (codes_per_pi 128). DECIM2: payload already int8 differences at half the ring rate, header
 * sample_index still in ring steps (decoder index = sample_index >> 1, decoder fs = fs / 2). lane B adds these flags
 * to stream_ph.h in round 4; until then they are defined here. */
#ifndef PH_HF_ABS8
#define PH_HF_ABS8      0x40u
#endif
#ifndef PH_HF_DECIM2
#define PH_HF_DECIM2    0x80u
#endif
#ifndef DSTR_SET_CPP
#define DSTR_SET_CPP(dec, c) ((void)(dec), (void)(c))   /* decoder hook: codes per pi of the input (lane A) */
#endif
/* round 5 D1: listening share. State D = lane B q_b <= 5 (research/ecosystem-2026-12-09/radio_gate_phase_q.py);
 * foreign = lane B AP_PH_HF_FOREIGN (stream/ap_bench.h: the record read old-ring steps another DMA also writes).
 * Pauses = records with PH_HF_GAP, plus PH_HF_PAUSE records once lane B defines that flag (B3 writer pause). */
#define DSTR_HAS_R5     1
#define DSTR_Q_DEAD     5u
/* round 6 step 1: since lane B round 7 a lane below the amplitude floor reads q = 0xfffe (stream/ap_ph_kernel.h
 * apk_qk), so q_b <= 5 never fires on the new hook. Not listening = the selected lane's q == 0xfffe (lane 0: q_a,
 * 1: q_b, 2 MRC: both lanes, i.e. the min) OR q_b <= 5 (old-hook state D). The q <= 5 part stays on q_b as in the
 * reference: on the selected lane it gives 69.0 % listening on drone1_abs8.ph instead of 59.8 %. Run totals:
 * ml_a.ph (new hook, mutelock REPORT.md floor 61.1-62.2 %) listen 38.8 %; drone1_abs8.ph (old hook) 59.2 %. */
#define DSTR_HAS_R6     1
#define DSTR_Q_FLOOR    0xfffeu
static inline uint32_t dstr_q_sel(uint32_t lane, uint32_t q_a, uint32_t q_b)
{
    return lane == 0u ? q_a : lane == 1u ? q_b : (q_a < q_b ? q_a : q_b);
}
#ifndef DSTR_HF_FOREIGN
#define DSTR_HF_FOREIGN 0x10u
#endif
/* locked fields/s: lane A round 5 appends a locked-fields counter to cvbs_stream_stats_t. When cvbs_stream.h defines
 * CVBS_STATS_HAS_LOCKED_FIELDS the field `locked_fields` is printed; another name: define DSTR_LOCKED_FIELDS(cs). */
#if defined(CVBS_STATS_HAS_LOCKED_FIELDS) && !defined(DSTR_LOCKED_FIELDS)
#define DSTR_LOCKED_FIELDS(cs) ((uint64_t)(cs)->locked_fields)
#endif

/* Lag-1 difference of absolute phase mod 256 as int8. out[0] uses prev (the last byte of the previous record) or is
 * 0 when prev < 0 (first record, GAP, LANE_SWITCH, lane change, index jump). The vector loop uses GCC/clang vector
 * types: NEON `sub v.16b` on aarch64 (the daemon build), SSE2 on the host test (DSTR_ABS8_VEC), so the host test runs
 * the same source as the goggles; without either it is the scalar loop. */
#if defined(__aarch64__) || defined(DSTR_ABS8_VEC)
typedef uint8_t dstr_u8x16 __attribute__((vector_size(16), aligned(1), may_alias));
#endif
static void dstr_abs8_to_diff(int8_t *out, const uint8_t *a, uint32_t n, int32_t prev)
{
    if (!n) return;
    out[0] = prev < 0 ? 0 : (int8_t)(uint8_t)(a[0] - (uint8_t)prev);
    uint32_t k = 1u;
#if defined(__aarch64__) || defined(DSTR_ABS8_VEC)
    for (; k + 16u <= n; k += 16u) {
        dstr_u8x16 x = *(const dstr_u8x16 *)(const void *)(a + k), y = *(const dstr_u8x16 *)(const void *)(a + k - 1u);
        *(dstr_u8x16 *)(void *)(out + k) = x - y;
    }
#endif
    for (; k < n; k++) out[k] = (int8_t)(uint8_t)(a[k] - a[k - 1u]);
}
#define DSTR_PIECE_BYTES 2048u               /* smallest URB completion assumed (hardware: 2-3 KiB per transfer) */

/* URBs for a queue that must absorb queue_bytes when every URB completes after min(urb_bytes, DSTR_PIECE_BYTES) */
static uint32_t dstr_urbs_for(uint32_t queue_bytes, uint32_t urb_bytes)
{
    uint32_t piece = urb_bytes < DSTR_PIECE_BYTES ? urb_bytes : DSTR_PIECE_BYTES;
    uint32_t nu = piece ? (queue_bytes + piece - 1u) / piece : 2u;
    return nu < 2u ? 2u : nu > DSTR_MAX_URBS ? DSTR_MAX_URBS : nu;
}
#define DSTR_TMPFS_MAGIC 0x01021994ull
#define DSTR_RAMFS_MAGIC 0x858458f6ull
#define DSTR_API_V2     1                    /* round 2: latest wins, URB pass, plausibility, clock calibration */
#define DSTR_HAS_TRAILER 1                   /* round 3 step 1: CMD_IQ_STREAM_PH trailer parsed */
#define DSTR_ODJI_MAGIC 0x494a444fu          /* "ODJI": odji_rsp magic (s2_ap_hook.c, AP_PH_ODJI_MAGIC in ap_bench.h) */
#define DSTR_END_MAGIC  0x31444e45u          /* "END1": ap_ph_end_t.magic (AP_PH_END_MAGIC) */
#define DSTR_END_MAXLEN 4096u
/* byte offsets inside ap_ph_end_t (stream/ap_bench.h, lane B round 2; daemon_test.c checks them with offsetof) */
#define DSTR_EO_REASON   8u
#define DSTR_EO_MODE     12u
#define DSTR_EO_SAMPLES  16u
#define DSTR_EO_RECORDS  40u
#define DSTR_EO_GAPS     44u
#define DSTR_EO_OVERRUNS 48u
#define DSTR_EO_RETRIES  76u
#define DSTR_EO_LAP      80u
#define DSTR_EO_RATE     88u
#define DSTR_EO_PSTEPS   168u                /* lane B round 7: uint64 payload_steps, stream_steps, u32 safe_ticks */
#define DSTR_EO_SSTEPS   176u
#define DSTR_EO_SAFE     188u
/* lane B round 8 step 2: a3 bits of CMD_IQ_STREAM_PH (= AP_PH_FLAG_* in stream/ap_bench.h); YIELD0 is refused
   unless the format is ABS8-D2 or the force bit is set (r6: ABS8 + YIELD0 reset the M7) */
#define DSTR_F_ABS8      0x2000u
#define DSTR_F_D2        0x4000u
#define DSTR_F_YIELD0    0x10000u
#define DSTR_F_PIECES    0x20000u
#define DSTR_F_Y0_FORCE  0x40000u
#define DSTR_Y0_REFUSED(a3) ((((a3) & DSTR_F_YIELD0) != 0u) && (((a3) & DSTR_F_D2) == 0u) && (((a3) & DSTR_F_Y0_FORCE) == 0u))
#define DSTR_EO_WALLT    200u                /* lane B round 8: u32 wall_ticks (coverage = payload / (wall_ticks x rate)) */
/* round 6 step 2: lane B round 9 appends an arm block (AP_PH_FLAG_ARM2 = a3 0x80000) of 14 u32 at 224, sent only with
   the flag: trailer 280 B with it, 224 B without (stream/ap_bench.h ap_ph_end_t, ap_STATUS.md round 9 T11e) */
#define DSTR_F_ARM2      0x80000u
#define DSTR_EO_ARM      224u                /* arm_attempts; then start_ticks, hold_cyc, dump_base, ctl_found, ... */
#define DSTR_ARM_WORDS   14u
#define DSTR_END_SIZE_ARM (DSTR_EO_ARM + 4u * DSTR_ARM_WORDS)   /* 280 */
enum { DSTR_ARM_ATTEMPTS, DSTR_ARM_START_TICKS, DSTR_ARM_HOLD_CYC, DSTR_ARM_DUMP_BASE, DSTR_ARM_CTL_FOUND,
       DSTR_ARM_CTL_LAST, DSTR_ARM_CNT_LAST, DSTR_ARM_WP_LAST, DSTR_ARM_NF_FOUND, DSTR_ARM_NF_LAST, DSTR_ARM_PROBE_REJ0,
       DSTR_ARM_PROBE_REJ1, DSTR_ARM_PROBE_REJ2, DSTR_ARM_PROBE_READS };

/* the writer stores the decoder's field number as is: this mapping must hold (see the header comment) */
typedef char dstr_field_map_check[(SDR_FIELD_EVEN == 0u && SDR_FIELD_ODD == 1u) ? 1 : -1];

typedef struct {
    uint32_t bin[DSTR_HBINS];
    uint32_t obin[DSTR_OBINS];
    uint64_t n, sum, max;
    uint32_t unit;
} dstr_hist_t;

typedef struct dstr dstr_t;
typedef void (*dstr_pace_fn)(dstr_t *d, uint64_t rec_end_index, uint64_t *reap_ns);

struct dstr {
    /* configuration */
    uint32_t fs_hz;
    uint32_t line_len;           /* samples per line for the age end point (NTSC/PAL) */
    cvbs_stream_t *dec;
    sdr_rows_shm_t *shm;         /* 0 = no shared memory */
    dstr_pace_fn pace;           /* replay --realtime: sleeps until the record is "on air", updates reap_ns */
    uint64_t idx_add;            /* replay --loop: added to every sample_index */
    uint32_t seq_add;
    uint64_t latest_ns;          /* --stream: latest wins per record (0 = off), see the header comment */
    /* parser */
    uint32_t have;               /* bytes held in stage[] */
    uint32_t lost_sync;
    uint64_t bytes_in, resyncs, resync_bytes, bad_hdr;
    /* records */
    uint64_t records, samples, seq_gaps, idx_gaps, idx_back, gap_samples;
    uint64_t hf_gap, hf_overrun, hf_testvec, lane_switches;
    uint64_t first_index, next_index;
    uint32_t first_seq, last_seq, have_prev, lane;
    uint16_t q_a, q_b;
    uint32_t m7_last;
    /* clock model */
    int64_t  off_cur, off_prev;
    uint64_t off_win_start;
    uint32_t off_valid;
    uint64_t cur_end, cur_reap_ns, dec_ns;
    /* lines */
    uint64_t lines, fields, rows_bad, noisy, flywheel, after_gap;
    uint64_t age_over_ceil;      /* lines with age > DSTR_AGE_CEIL_NS */
    /* latest wins and parser hardening (round 2) */
    uint32_t skip;               /* caller: parse records for the counters, do not decode them (stale backlog) */
    uint32_t skip_once;          /* pace hook: skip the current record only */
    uint64_t drop_records, drop_samples;
    uint64_t drop_latest;        /* records skipped by the per-record rule (part of drop_records) */
    uint64_t batch_rest;         /* URB pass: bytes reaped in this batch after the buffer being parsed */
    uint64_t rest_now;           /* bytes in hand after the record being completed */
    uint64_t resync_run;         /* bytes dropped since sync was lost */
    uint64_t hdr_implausible;    /* headers with a good format but a seq and sample_index that fit nothing */
    uint64_t partial_dropped;    /* staged partial records thrown away after an error URB */
    uint64_t h_changes;          /* shm h changed (PAL <-> NTSC) */
    /* ABS8 / DECIM2 (round 3) */
    uint32_t fs_base;            /* fs given to dstr_init (ring rate); DECIM2 runs the decoder at fs_base / 2 */
    uint32_t cpp;                /* codes per pi the decoder was last told */
    int32_t  a8_prev;            /* last absolute phase byte of the previous ABS8 record, -1 = none */
    uint32_t fs_changes, cpp_changes;
    uint64_t rec_abs8, rec_decim2, abs8_zero_starts;
    /* per lane (round 3 step 4): the header carries only q_a / q_b (per-chunk noise), not lane rms or rho */
    uint64_t rec_lane[3], q_sum[2], q_n[2];
    uint32_t q_max[2];
    int32_t  last_field, last_row;
    /* stream end trailer (round 3) */
    uint32_t trl;                /* stage[] holds a trailer, not a record */
    uint32_t ended;              /* trailers parsed */
    uint32_t end_status, end_reason, end_mode, end_len, end_records, end_gaps, end_overruns, end_send_retries;
    uint32_t end_lap_est, end_rate_khz;
    uint64_t end_samples;
    uint64_t end_wall_ticks;     /* lane B round 8: 0 = trailer older than 224 B */
    uint64_t end_payload_steps, end_stream_steps;   /* lane B round 7: covered = payload / stream (0 = old trailer) */
    uint32_t end_safe_ticks;
    uint32_t end_arm;            /* round 6: 1 = the trailer carried lane B's ARM2 block (len >= 280, attempts != 0) */
    uint32_t end_arm_w[DSTR_ARM_WORDS];   /* the block as sent, index DSTR_ARM_* (0 without it) */
    uint64_t trl_bad;           /* "ODJI" at a record boundary that was not a CMD_IQ_STREAM_PH trailer */
    /* round 5 D1 (per record, latest-wins skips included) */
    uint64_t rec_dead;           /* not listening: selected lane q == DSTR_Q_FLOOR or q_b <= DSTR_Q_DEAD (round 6) */
    uint64_t rec_floor, rec_qlow;  /* round 6: the two parts of rec_dead (a record may count in both) */
    uint64_t rec_foreign;        /* DSTR_HF_FOREIGN */
    uint64_t rec_pause;          /* PH_HF_PAUSE (0 until lane B defines it) */
    /* round 7 step 3 */
    uint64_t off_win_ns;         /* min-offset window (DSTR_OFF_WIN_NS at init; the daemon may set it after dstr_init) */
    uint64_t hold_unknown;       /* lines whose sync edge lies in none of the last DSTR_RR decoded records */
    uint32_t ext_on;             /* the shm extension is mapped (scalar copy of ext != 0 for the status thread) */
    uint32_t wseq;
    /* round 8 clean options (0 = off: the round-7 path, byte-identical shm rows); dstr_clean_apply sets them */
    uint32_t cl_drop10;          /* DSTR_HF_FOREIGN records become holes (not decoded) */
    uint32_t cl_hold;            /* age cap in fields: a NOISY row keeps the shm row while that is younger (0 = off) */
    uint32_t cl_hlp;             /* horizontal Gaussian sigma 1 px (-3 dB ~1.6 MHz) before publishing */
    uint32_t cl_vlp;             /* vertical [1 2 1] / 4 inside the same field (publishes each row one line later) */
    uint32_t cl_score;           /* per-lane scoring counters and the live `ant` line */
    uint32_t vp_ok, vp_row, vp_field, vp_flags, vq_ok, vq_row, vq_field;   /* vlp: pending row / the row above it */
    uint64_t vp_si, vp_hold;
    uint64_t rec_drop10, drop10_samples, hold_rows, hold_cap_rows, vlp_rows;
    uint64_t sc_rec[3], sc_samples[3], sc_lines[3], sc_clean[3], sc_hl[3], sc_vr[3], sc_hl_last, sc_vr_last;
    uint32_t colour;             /* 2026-12-12: colour=1 (decoder chroma stage on, uv staged and published) */
    uint64_t colour_rows;        /* rows delivered with colour (the decoder's killer open) */
    uint32_t pcur;               /* per[pcur] is written by the decoder thread; the other one belongs to the status
                                  * thread, which reads and clears it before it asks for the next flip */
    /* everything above this line is the scalar part a status thread may copy (offsetof(dstr_t, per)) */
    dstr_hist_t per[2][DSTR_NH]; /* since the last status flip */
    dstr_hist_t tot[DSTR_NH];    /* whole run */
    uint8_t stage[DSTR_STAGE];
    int8_t conv[DSTR_STAGE];     /* ABS8 -> lag-1 differences for the decoder */
    /* round 7: the last DSTR_RR decoded records (decoder index start / end, reap_ns) and the shm extension */
    uint64_t rr_si[DSTR_RR], rr_end[DSTR_RR], rr_reap[DSTR_RR];
    uint32_t rr_n;
    sdr_rows_ext_t *ext;         /* 0 = no extension mapped (dstr_shm_ext) */
    uint8_t vp_buf[2][SDR_ROWS_W];   /* round 8 vlp: [0] pending row, [1] the row above it (both after hlp) */
    /* w4 fmask (clean picture 2026-12-10; 0 = off, the round-8 path): see dstr_fw_learn */
    uint32_t cl_fmask;
    uint32_t fw_ok, fw_lo, fw_span, fw_alive, fw_dirty;
    uint64_t fw_rec, fw_samples, fw_resets, fw_learn_rec, fw_steps;
    uint8_t fw_dead[245760u / 32u];  /* DSTR_FW_NC */
    /* 2026-12-12 colour: uv of each row as delivered (published with its luma), the mapped UV extension (0 = none) */
    sdr_rows_ext_uv_t *uvx;
    /* 2026-12-15 issue #92 option 1: chroma_async=1 -> the chroma worker thread (a second core) publishes uv[row] and
     * bumps uvseq->uv_seq[row]; the decoder thread no longer stages or copies uv (uv_async), so d->uvs stays unused. */
    sdr_rows_ext_uvseq_t *uvseq;         /* 0 = no uv_seq extension mapped (chroma_async off) */
    uint32_t uv_async;                   /* 1 = the worker publishes uv, the decoder skips it */
    uint8_t uvs[SDR_ROWS_H_MAX][SDR_ROWS_W];
};

static void dstr_bzero(void *p, uint64_t n) { volatile uint8_t *b = (volatile uint8_t *)p; while (n--) *b++ = 0; }

static void dstr_hist_reset(dstr_hist_t *h, uint32_t unit)
{
    for (uint32_t i = 0; i < DSTR_HBINS; i++) h->bin[i] = 0;
    for (uint32_t i = 0; i < DSTR_OBINS; i++) h->obin[i] = 0;
    h->n = h->sum = h->max = 0;
    h->unit = unit;
}

static void dstr_hist_add(dstr_hist_t *h, uint64_t v)
{
    uint64_t b = v / h->unit;
    if (b < DSTR_HBINS) h->bin[b]++;
    else {
        b = (b - DSTR_HBINS) / DSTR_OSCALE;
        h->obin[b < DSTR_OBINS ? b : DSTR_OBINS - 1u]++;
    }
    h->n++; h->sum += v;
    if (v > h->max) h->max = v;
}

static void dstr_hist_add2(dstr_t *d, int k, uint64_t v)
{
    dstr_hist_add(&d->per[d->pcur][k], v);
    dstr_hist_add(&d->tot[k], v);
}

/* upper edge of the bin that holds the pct-th percentile (0 if empty). In the overflow tier the edge is capped at
 * the observed max, so a stall shows its real size instead of the edge of the histogram. */
static uint64_t dstr_hist_pct(const dstr_hist_t *h, uint32_t pct)
{
    if (!h->n) return 0;
    uint64_t want = (h->n * pct + 99u) / 100u, acc = 0;
    if (!want) want = 1;
    for (uint32_t i = 0; i < DSTR_HBINS; i++) {
        acc += h->bin[i];
        if (acc >= want) return (uint64_t)(i + 1u) * h->unit;
    }
    for (uint32_t i = 0; i < DSTR_OBINS; i++) {
        acc += h->obin[i];
        if (acc >= want) {
            uint64_t e = (uint64_t)(DSTR_HBINS + (i + 1u) * DSTR_OSCALE) * h->unit;
            if (i + 1u == DSTR_OBINS) e = h->max;          /* the last bin is open-ended */
            return e < h->max ? e : h->max;
        }
    }
    return h->max;
}

static uint64_t dstr_idx_ns(const dstr_t *d, uint64_t idx)
{
    uint64_t fs = d->fs_hz;
    return (idx / fs) * 1000000000ull + ((idx % fs) * 1000000000ull) / fs;
}

static int64_t dstr_off(const dstr_t *d) { return d->off_cur < d->off_prev ? d->off_cur : d->off_prev; }

static void dstr_off_update(dstr_t *d, uint64_t reap_ns, uint64_t end_idx)
{
    int64_t o = (int64_t)reap_ns - (int64_t)dstr_idx_ns(d, end_idx);
    if (!d->off_valid) { d->off_cur = d->off_prev = o; d->off_win_start = reap_ns; d->off_valid = 1u; return; }
    if (reap_ns - d->off_win_start >= d->off_win_ns) { d->off_prev = d->off_cur; d->off_cur = o; d->off_win_start = reap_ns; }
    else if (o < d->off_cur) d->off_cur = o;
}

static void dstr_set_std(dstr_t *d, uint32_t is_pal)
{
    d->line_len = is_pal ? d->fs_hz / 15625u : (uint32_t)(((uint64_t)d->fs_hz * 1001u) / 15750000u);
}

static const uint32_t dstr_hist_unit[DSTR_NH] = { 10000u, 10000u, 16u, 256u, 1000u, 1000u, 1000u, 1000u, 1000u, 1000u };

/* clear one of the two period histogram sets (the one the decoder thread is not writing) */
static void dstr_period_clear(dstr_t *d, uint32_t which)
{
    for (int k = 0; k < DSTR_NH; k++) dstr_hist_reset(&d->per[which & 1u][k], dstr_hist_unit[k]);
}

/* ---- shared memory writer (protocol in sdr_rows_shm.h) ---- */

/* Initialise the mapped file. A valid file from an earlier writer keeps its write_seq so readers never see it go
 * backwards. Returns the write_seq to continue from. */
static uint32_t dstr_shm_init(sdr_rows_shm_t *s, uint32_t pid)
{
    int keep = s->magic == SDR_ROWS_MAGIC && s->version == SDR_ROWS_VERSION && s->w == SDR_ROWS_W;
    uint32_t seq = keep ? s->write_seq : 0u;
    __atomic_store_n(&s->magic, 0u, __ATOMIC_RELEASE);
    if (!keep) dstr_bzero(s, sizeof(*s));
    s->version = SDR_ROWS_VERSION;
    s->w = SDR_ROWS_W;
    s->h = 240u;
    s->writer_pid = pid;
    s->lines_total = 0u; s->fields_total = 0u; s->gaps_total = 0u;
    __atomic_store_n(&s->magic, SDR_ROWS_MAGIC, __ATOMIC_RELEASE);
    return seq;
}

/* round 7: the extension (sdr_rows_ext_t) mapped right after s; the caller maps SDR_ROWS_FILE_BYTES */
static inline void dstr_shm_ext(dstr_t *d, sdr_rows_ext_t *e)
{
    d->ext = d->shm ? e : 0;
    d->ext_on = d->ext != 0;
    if (d->ext) d->shm->ext_flags |= SDR_ROWS_EXT_HOLD;
}

/* 2026-12-12 colour: the UV extension (sdr_rows_ext_uv_t at SDR_ROWS_FILE_BYTES; the caller maps SDR_ROWS_FILE_BYTES_UV
 * when d->colour). u == 0 or colour off: no UV, and the bit is cleared (a file left by a colour run reads grey). */
static inline void dstr_shm_uv(dstr_t *d, sdr_rows_ext_uv_t *u)
{
    d->uvx = (d->shm && d->colour) ? u : 0;
    if (!d->shm) return;
    if (d->uvx) d->shm->ext_flags |= SDR_ROWS_EXT_UV;
    else if (d->shm->ext_flags & SDR_ROWS_EXT_UV) d->shm->ext_flags &= ~SDR_ROWS_EXT_UV;
}

/* 2026-12-15 issue #92 option 1: the uv_seq extension (sdr_rows_ext_uvseq_t at SDR_ROWS_FILE_BYTES_UV). The caller
 * maps SDR_ROWS_FILE_BYTES_UVSEQ and passes it only when colour=1 AND chroma_async=1; otherwise uv == 0 and the bit
 * is cleared (a file left by an async run reads as a plain colour file). The chroma worker bumps uv_seq[row] after it
 * stores uv[row]; the decoder thread skips uv entirely while d->uv_async is set. */
static inline void dstr_shm_uvseq(dstr_t *d, sdr_rows_ext_uvseq_t *u)
{
    d->uvseq = (d->shm && d->uv_async) ? u : 0;
    if (!d->shm) return;
    if (d->uvseq) d->shm->ext_flags |= SDR_ROWS_EXT_UVSEQ;
    else if (d->shm->ext_flags & SDR_ROWS_EXT_UVSEQ) d->shm->ext_flags &= ~SDR_ROWS_EXT_UVSEQ;
}

/* r8-arm task (2026-12-10): the tune steps of a --stream start, each = SET_BW 4 + TUNE_5G to out[i] MHz. Default
 * (pretune 0) = one step to freq, the r11/r8 sequence unchanged. pretune = an empty far channel tuned first (the only
 * 1x arm of the window-3 drone phase came on 5200; a start on an empty channel clears the 2x writer state after a
 * bring-up), then the target. freq 0 = no tune at all (pretune ignored); pretune == freq = one step. */
static inline uint32_t dstr_tune_plan(uint32_t freq, uint32_t pretune, uint32_t out[2])
{
    if (!freq) return 0u;
    uint32_t n = 0u;
    if (pretune && pretune != freq) out[n++] = pretune;
    out[n++] = freq;
    return n;
}

/* round 7: hold = t - reap_ns of the decoded record holding the sync edge (newest first), 0 = none of the last DSTR_RR */
static uint64_t dstr_hold_ns(const dstr_t *d, uint64_t sync_index, uint64_t t)
{
    for (uint32_t j = 0; j < DSTR_RR && j < d->rr_n; j++) {
        uint32_t k = (d->rr_n - 1u - j) % DSTR_RR;
        if (d->rr_si[k] <= sync_index && sync_index < d->rr_end[k]) return t > d->rr_reap[k] ? t - d->rr_reap[k] : 1u;
    }
    return 0u;
}

/* one row to the shm (the round-7 writer code, unchanged; round 8 only moved it into a function) */
static void dstr_pub_row(dstr_t *d, int row, int field, const uint8_t *luma, uint64_t sync_index, uint64_t t,
                         uint64_t hold)
{
    sdr_rows_shm_t *s = d->shm;
    uint8_t *dst = s->rows[row];
    for (uint32_t x = 0; x < SDR_ROWS_W; x++) dst[x] = luma[x];
    s->row_t_ns[row] = t;
    s->row_sync_index[row] = sync_index;
    if (d->ext) d->ext->row_hold_ns[row] = hold;
    /* issue #92 option 1: with uv_async the chroma worker publishes uv[row] (and bumps uv_seq[row]); the decoder
     * thread does not copy the stale d->uvs[row] here. */
    if (d->uvx && !d->uv_async) { uint8_t *u = d->uvx->uv[row]; const uint8_t *v = d->uvs[row]; for (uint32_t x = 0; x < SDR_ROWS_W; x++) u[x] = v[x]; }
    uint32_t q = ++d->wseq;
    __atomic_store_n(&s->row_seq[row], q, __ATOMIC_RELEASE);
    s->field = (uint32_t)field;
    s->lines_total = (uint32_t)(d->lines + 1u);
    if (row >= 240 && s->h != 288u) s->h = 288u;
    __atomic_store_n(&s->write_seq, q, __ATOMIC_RELEASE);
    __atomic_thread_fence(__ATOMIC_SEQ_CST);   /* store write_seq before load waiters (no lost wake-up) */
    if (__atomic_load_n(&s->waiters, __ATOMIC_RELAXED)) DSTR_FUTEX_WAKE(&s->write_seq);
}

/* ---- round 8: clean options (brief stream/BRIEF-clean-mode-2026-12-10.md, prototype research/release-noise-2026-12-10)
 * All are publish policies inside the daemon: the shm layout and the writer (lane C) are unchanged.
 *   drop10: records flagged DSTR_HF_FOREIGN (lane B: read from the foreign ring window, 2.1-2.4x more phase jumps) are
 *           not decoded: the decoder sees a hole. Costs content age (rows stay older on screen), see the gate.
 *   hold N: a NOISY row is not published while the row on the shm is younger than N fields (stream time, from
 *           row_sync_index); older, or never written, it is published. Missing rows stay as they are (the shm keeps
 *           the last row; a cap for them needs the writer: request for lane C in daemon_STATUS.md).
 *   hlp:    horizontal Gaussian, sigma 1 px (integer kernel 1 14 62 102 62 14 1 / 256, edges clamped).
 *   vlp:    vertical [1 2 1] / 4 with the neighbour rows of the SAME field (the next one is waited for: each row is
 *           published one line, ~64 us, later); a missing or (with hold) NOISY neighbour is replaced by the row itself.
 *   score:  per-lane counters (clean rows, H / V re-locks, air time) and the live `ant` line. */
#define DSTR_HAS_R8 1
#define DSTR_CLEAN_DEC7  (0x2u | 0x8u | 0x10u)   /* clean=1 decoder bits: CVS_R7_VPAT | CVS_R7_FLY | CVS_R7_CLAMP */
#define DSTR_CLEAN_DROP10 1u
#define DSTR_CLEAN_HOLD   2u
#define DSTR_CLEAN_HLP    1u
#define DSTR_CLEAN_VLP    1u
/* set: bit (1 << i) = option i of dstr_clean_kv was given explicitly (0 too). A nonzero value counts as given, so a
 * zeroed struct with fields filled in directly (clean_gate.c) behaves as before. */
typedef struct { uint32_t clean, drop10, hold, hlp, vlp, score, set, fmask; } dstr_clean_t;
#define DSTR_CL_DROP10 0x2u
#define DSTR_CL_HOLD   0x4u
#define DSTR_CL_HLP    0x8u
#define DSTR_CL_VLP    0x10u
#define DSTR_CL_SCORE  0x20u
#define DSTR_CL_FMASK  0x40u             /* w4: not in the clean=1 preset */

static uint32_t dstr_clean_dec7(const dstr_clean_t *c, uint32_t dec7) { return c->clean ? (dec7 | DSTR_CLEAN_DEC7) : dec7; }

/* explicit options win over the preset: clean=1 drop10=0 = the preset without drop10 */
#define DSTR_CL_PICK(c, bit, v, pre) ((((c)->set & (bit)) || (v)) ? (v) : (pre))
static void dstr_clean_apply(dstr_t *d, const dstr_clean_t *c)
{
    const uint32_t p = c->clean != 0u;
    d->cl_drop10 = DSTR_CL_PICK(c, DSTR_CL_DROP10, (uint32_t)(c->drop10 != 0u), p ? DSTR_CLEAN_DROP10 : 0u);
    d->cl_hold = DSTR_CL_PICK(c, DSTR_CL_HOLD, c->hold, p ? DSTR_CLEAN_HOLD : 0u);
    d->cl_hlp = DSTR_CL_PICK(c, DSTR_CL_HLP, (uint32_t)(c->hlp != 0u), p ? DSTR_CLEAN_HLP : 0u);
    d->cl_vlp = DSTR_CL_PICK(c, DSTR_CL_VLP, (uint32_t)(c->vlp != 0u), p ? DSTR_CLEAN_VLP : 0u);
    d->cl_score = DSTR_CL_PICK(c, DSTR_CL_SCORE, (uint32_t)(c->score != 0u), p);
    d->cl_fmask = c->fmask == 0u ? 0u : (c->fmask >= 2u ? 2u : 1u);   /* 2 = learn the first DSTR_FW_FREEZE steps only */
}

/* one clean option: k = "name=value" (v == 0: the --stream kv form) or k = "name" with the value in v (replay CLI
 * "--name N"); decimal values; names clean drop10 hold hlp vlp score. 1 = a clean option was parsed. */
#define DSTR_HAS_R8_KV 1
static int dstr_clean_kv(dstr_clean_t *c, const char *k, const char *v)
{
    static const char *const nm[7] = { "clean", "drop10", "hold", "hlp", "vlp", "score", "fmask" };
    for (uint32_t i = 0; i < 7u; i++) {
        const char *n = nm[i], *q = k;
        while (*n && *q == *n) { n++; q++; }
        if (*n || (v ? *q != '\0' : *q != '=')) continue;
        const char *s = v ? v : q + 1;
        uint32_t x = 0u;
        while (*s >= '0' && *s <= '9') x = x * 10u + (uint32_t)(*s++ - '0');
        switch (i) {
        case 0: c->clean = x; break;
        case 1: c->drop10 = x; break;
        case 2: c->hold = x; break;
        case 3: c->hlp = x; break;
        case 4: c->vlp = x; break;
        case 6: c->fmask = x; break;
        default: c->score = x; break;
        }
        c->set |= 1u << i;
        return 1;
    }
    return 0;
}

/* record path: 1 = this record becomes a hole */
static inline int dstr_clean_drop(dstr_t *d, uint32_t fl, uint32_t n)
{
    if (!d->cl_drop10 || !(fl & DSTR_HF_FOREIGN)) return 0;
    d->rec_drop10++;
    d->drop10_samples += n;
    return 1;
}

/* record path, after the feed: attribute this record's air time and H / V re-locks to its lane */
static void dstr_score_rec(dstr_t *d, uint32_t lane, uint32_t n)
{
    cvbs_stream_stats_t cs;
    cvbs_stream_get_stats(d->dec, &cs);
    if (cs.hlocks < d->sc_hl_last) d->sc_hl_last = 0u;
    if (cs.vrelocks < d->sc_vr_last) d->sc_vr_last = 0u;
    if (lane > 2u) lane = 2u;
    d->sc_rec[lane]++;
    d->sc_samples[lane] += n;
    d->sc_hl[lane] += cs.hlocks - d->sc_hl_last;
    d->sc_vr[lane] += cs.vrelocks - d->sc_vr_last;
    d->sc_hl_last = cs.hlocks;
    d->sc_vr_last = cs.vrelocks;
}

static void dstr_hlp(uint8_t *o, const uint8_t *a)
{
    static const int32_t k[7] = { 1, 14, 62, 102, 62, 14, 1 };
    const int32_t w = (int32_t)SDR_ROWS_W;
    for (int32_t x = 0; x < w; x++) {
        int32_t s = 0;
        if (x >= 3 && x + 3 < w) {
            s = a[x - 3] + a[x + 3] + 14 * (a[x - 2] + a[x + 2]) + 62 * (a[x - 1] + a[x + 1]) + 102 * a[x];
        } else {
            for (int32_t j = 0; j < 7; j++) {
                int32_t xx = x + j - 3;
                xx = xx < 0 ? 0 : (xx >= w ? w - 1 : xx);
                s += k[j] * a[xx];
            }
        }
        o[x] = (uint8_t)((s + 128) >> 8);
    }
}

/* 1 = keep the row on the shm (do not publish this NOISY row) */
static int dstr_hold_row(dstr_t *d, int row, uint64_t sync_index, uint32_t flags)
{
    if (!d->cl_hold || !(flags & CVBS_LF_NOISY)) return 0;
    const sdr_rows_shm_t *s = d->shm;
    if (s->row_seq[row] == 0u) return 0;                         /* never written */
    const uint64_t cap = (uint64_t)d->cl_hold * d->line_len * (s->h == 288u ? 625u : 525u) / 2u;
    const uint64_t old = s->row_sync_index[row];
    if (sync_index >= old && sync_index - old < cap) { d->hold_rows++; return 1; }
    d->hold_cap_rows++;
    return 0;
}

static void dstr_clean_line(dstr_t *d, int row, int field, const uint8_t *luma, uint64_t si, uint32_t flags,
                            uint64_t t, uint64_t hold)
{
    uint8_t hb[SDR_ROWS_W];
    const uint8_t *cur = luma;
    if (d->cl_hlp) { dstr_hlp(hb, luma); cur = hb; }
    if (!d->cl_vlp) {
        if (!dstr_hold_row(d, row, si, flags)) dstr_pub_row(d, row, field, cur, si, t, hold);
        return;
    }
    const uint32_t bad = d->cl_hold && (flags & CVBS_LF_NOISY);
    if (d->vp_ok) {                                              /* the pending row: its lower neighbour is known now */
        const uint8_t *c = d->vp_buf[0];
        const uint8_t *dn = ((uint32_t)field == d->vp_field && (uint32_t)row == d->vp_row + 1u && !bad) ? cur : c;
        const uint8_t *up = (d->vq_ok && d->vq_field == d->vp_field && d->vq_row + 1u == d->vp_row) ? d->vp_buf[1] : c;
        if (!dstr_hold_row(d, (int)d->vp_row, d->vp_si, d->vp_flags)) {
            uint8_t o[SDR_ROWS_W];
            for (uint32_t x = 0; x < SDR_ROWS_W; x++) o[x] = (uint8_t)((up[x] + 2 * c[x] + dn[x] + 2) >> 2);
            dstr_pub_row(d, (int)d->vp_row, (int)d->vp_field, o, d->vp_si, t, d->vp_hold);
            d->vlp_rows++;
        }
        d->vq_ok = !(d->cl_hold && (d->vp_flags & CVBS_LF_NOISY));
        if (d->vq_ok) {
            for (uint32_t x = 0; x < SDR_ROWS_W; x++) d->vp_buf[1][x] = c[x];
            d->vq_row = d->vp_row;
            d->vq_field = d->vp_field;
        }
    }
    for (uint32_t x = 0; x < SDR_ROWS_W; x++) d->vp_buf[0][x] = cur[x];
    d->vp_ok = 1u; d->vp_row = (uint32_t)row; d->vp_field = (uint32_t)field; d->vp_flags = flags;
    d->vp_si = si; d->vp_hold = hold;
}

static void dstr_on_line(void *ctx, int row, int field, const uint8_t *luma, uint64_t sync_index, uint32_t flags)
{
    dstr_t *d = (dstr_t *)ctx;
    if (row < 0 || row >= (int)SDR_ROWS_H_MAX) { d->rows_bad++; return; }
    uint64_t t = DSTR_NOW_NS();
    uint64_t hold = dstr_hold_ns(d, sync_index, t);
    if (hold) dstr_hist_add2(d, DSTR_H_HOLD, hold); else d->hold_unknown++;
    if (d->colour) {                                     /* 2026-12-12: stage this row's uv (published with its luma) */
        /* issue #92 option 1: with uv_async the decoder's uv is stale (the worker computes it); skip the staging. */
        if (!d->uv_async) {
            uint8_t *u = d->uvs[row];
            const uint8_t *v = d->dec->uv;
            for (uint32_t x = 0; x < SDR_ROWS_W; x++) u[x] = v[x];
        }
        if (d->dec->uv_on) d->colour_rows++;
    }
    sdr_rows_shm_t *s = d->shm;
    if (s) {
        if (d->cl_hold | d->cl_hlp | d->cl_vlp) dstr_clean_line(d, row, field, luma, sync_index, flags, t, hold);
        else dstr_pub_row(d, row, field, luma, sync_index, t, hold);
    }
    if (d->cl_score) { d->sc_lines[d->lane > 2u ? 2u : d->lane]++; if (!(flags & CVBS_LF_NOISY)) d->sc_clean[d->lane > 2u ? 2u : d->lane]++; }
    d->lines++;
    /* a new field: parity changed, or the row number wrapped inside the same parity (the other field was lost) */
    if (field != d->last_field || row + 8 < d->last_row) {
        if (d->last_field >= 0) { d->fields++; if (s) s->fields_total = (uint32_t)d->fields; }
        d->last_field = field;
        cvbs_stream_stats_t cs;                    /* the standard can change both ways: set h at every field */
        cvbs_stream_get_stats(d->dec, &cs);
        dstr_set_std(d, cs.is_pal);
        if (s) {
            uint32_t h = cs.is_pal ? 288u : 240u;
            if (row >= 240) h = 288u;
            if (s->h != h) { s->h = h; d->h_changes++; }
        }
    }
    d->last_row = row;
    if (flags & CVBS_LF_NOISY) d->noisy++;
    if (flags & CVBS_LF_FLYWHEEL) d->flywheel++;
    if (flags & CVBS_LF_AFTER_GAP) d->after_gap++;
    uint64_t lend = sync_index + d->line_len;
    if (d->off_valid) {
        int64_t a = (int64_t)t - (dstr_off(d) + (int64_t)dstr_idx_ns(d, lend));
        dstr_hist_add2(d, DSTR_H_AGE, a > 0 ? (uint64_t)a : 0u);
        if (a > (int64_t)DSTR_AGE_CEIL_NS) d->age_over_ceil++;
        /* round 5 D2: stages of this line (each clamped at 0; without clamping they add up to e2e exactly) */
        uint64_t tp = DSTR_NOW_NS();
        int64_t ae = dstr_off(d) + (int64_t)dstr_idx_ns(d, d->cur_end);
        int64_t fi = (int64_t)dstr_idx_ns(d, d->cur_end) - (int64_t)dstr_idx_ns(d, lend);
        int64_t ar = (int64_t)d->cur_reap_ns - ae, de = (int64_t)t - (int64_t)d->cur_reap_ns;
        int64_t sh = (int64_t)(tp - t), e2 = (int64_t)tp - (dstr_off(d) + (int64_t)dstr_idx_ns(d, lend));
        dstr_hist_add2(d, DSTR_H_FILL, fi > 0 ? (uint64_t)fi : 0u);
        dstr_hist_add2(d, DSTR_H_ARRIVE, ar > 0 ? (uint64_t)ar : 0u);
        dstr_hist_add2(d, DSTR_H_DECODE, de > 0 ? (uint64_t)de : 0u);
        dstr_hist_add2(d, DSTR_H_SHM, sh > 0 ? (uint64_t)sh : 0u);
        dstr_hist_add2(d, DSTR_H_E2E, e2 > 0 ? (uint64_t)e2 : 0u);
    }
    dstr_hist_add2(d, DSTR_H_LAG, d->cur_end > lend ? d->cur_end - lend : 0u);
}

static void dstr_init(dstr_t *d, uint32_t fs_hz, cvbs_stream_t *dec, sdr_rows_shm_t *shm)
{
    dstr_bzero(d, sizeof(*d));
    d->fs_hz = fs_hz;
    d->dec = dec;
    d->shm = shm;
    d->last_field = -1;
    d->fs_base = fs_hz;
    d->cpp = PH_CODES_PER_PI;                   /* the decoder's init default */
    d->a8_prev = -1;
    d->off_win_ns = DSTR_OFF_WIN_NS;
    dstr_set_std(d, 0u);
    dstr_period_clear(d, 0u);
    dstr_period_clear(d, 1u);
    for (int k = 0; k < DSTR_NH; k++) dstr_hist_reset(&d->tot[k], dstr_hist_unit[k]);
    cvbs_stream_init(dec, fs_hz, dstr_on_line, d);
}

/* ---- w4 fmask (clean picture 2026-12-10, research/clean-picture-w4-2026-12-10/REPORT.md) ----
 * Old ring: lane B flags a record DSTR_HF_FOREIGN when it read any step of [0x5000, 0x14000), which another DMA also
 * writes. On the window-4 capture 99.6 % of the |d| > 2.6 rad samples lie inside that window, and the window sits at a
 * fixed place in sample_index mod ring (sample_index counts ring steps, DECIM2 too). The flags alone pin the place: a
 * flagged record overlaps the window, an unflagged one does not. fmask=1 keeps candidate window starts at DSTR_FW_RES
 * steps; each record removes the starts its flag contradicts. Once the remaining starts span at most DSTR_FW_TIGHT
 * steps, only the samples outside every possible window (plus one sample of margin) go to the decoder: it sees a hole
 * instead of foreign data. All starts removed (the mapping moved): learn again from all. Costs no latency. */
#define DSTR_FW_RING   245760u   /* old ring, steps (AP_RING_OLD_LEN 0x1e0000 / 8) */
#define DSTR_FW_LEN    61440u    /* foreign steps [0x5000, 0x14000) (APK_OLD_FOREIGN_LO / HI) */
#define DSTR_FW_RES    32u
#define DSTR_FW_NC     (DSTR_FW_RING / DSTR_FW_RES)
#define DSTR_FW_TIGHT  1024u
#define DSTR_FW_FREEZE 5068800u  /* fmask=2: stop learning once the window is known and 0.33 s of ring (15.36 M steps/s) were seen */

static void dstr_fw_kill(dstr_t *d, uint32_t a, uint32_t len)   /* starts whose whole bin lies in [a, a + len) mod ring */
{
    const uint32_t b0 = (a + DSTR_FW_RES - 1u) / DSTR_FW_RES, b1 = (a + len) / DSTR_FW_RES;
    for (uint32_t b = b0; b < b1; b++) {
        const uint32_t k = b % DSTR_FW_NC;
        if (!d->fw_dead[k]) { d->fw_dead[k] = 1u; d->fw_alive--; d->fw_dirty = 1u; }
    }
}

static void dstr_fw_learn(dstr_t *d, uint64_t ring_si, uint32_t steps, uint32_t foreign)
{
    if (steps == 0u || steps + DSTR_FW_LEN >= DSTR_FW_RING) return;
    if (d->cl_fmask == 2u && d->fw_ok && d->fw_steps >= DSTR_FW_FREEZE) return;
    d->fw_steps += steps;
    if (d->fw_learn_rec++ == 0u) { for (uint32_t k = 0; k < DSTR_FW_NC; k++) d->fw_dead[k] = 0u; d->fw_alive = DSTR_FW_NC; }
    const uint32_t s = (uint32_t)(ring_si % DSTR_FW_RING);
    /* the window [w, w + LEN) meets [s, s + steps) <=> w in (s - LEN, s + steps) */
    if (foreign) dstr_fw_kill(d, (s + steps) % DSTR_FW_RING, DSTR_FW_RING - DSTR_FW_LEN - steps + 1u);
    else dstr_fw_kill(d, (s + DSTR_FW_RING - DSTR_FW_LEN + 1u) % DSTR_FW_RING, DSTR_FW_LEN + steps - 1u);
    if (d->fw_alive == 0u) {
        for (uint32_t k = 0; k < DSTR_FW_NC; k++) d->fw_dead[k] = 0u;
        d->fw_alive = DSTR_FW_NC; d->fw_ok = 0u; d->fw_resets++;
        return;
    }
    if (!d->fw_dirty) return;
    d->fw_dirty = 0u;
    /* the alive arc = the ring minus its longest dead run */
    uint32_t best = 0u, best_end = 0u, run = 0u;
    for (uint32_t i = 0; i < 2u * DSTR_FW_NC; i++) {
        if (d->fw_dead[i % DSTR_FW_NC]) { if (++run > best && run <= DSTR_FW_NC) { best = run; best_end = i + 1u; } }
        else run = 0u;
    }
    const uint32_t nb = DSTR_FW_NC - best;
    d->fw_lo = (best_end % DSTR_FW_NC) * DSTR_FW_RES;
    d->fw_span = nb * DSTR_FW_RES + DSTR_FW_LEN;
    d->fw_ok = nb * DSTR_FW_RES <= DSTR_FW_TIGHT;
}

/* feed the record without the samples that may lie in the foreign window (stride: ring steps per decoder sample) */
static void dstr_fw_feed(dstr_t *d, const int8_t *in, uint32_t n, uint64_t si, uint64_t ring_si, uint32_t stride)
{
    if (!d->fw_ok) { cvbs_stream_feed(d->dec, in, n, si); return; }
    const uint32_t s = (uint32_t)(ring_si % DSTR_FW_RING), m = n * stride;
    const uint32_t lo = (d->fw_lo + DSTR_FW_RING - stride) % DSTR_FW_RING, len = d->fw_span + 2u * stride;
    uint32_t cut[2][2], nc = 0u;                    /* masked sample ranges [a, b) */
    for (uint32_t w = 0; w < 2u; w++) {             /* the arc relative to the record start, and one ring later */
        const int64_t a = (int64_t)((lo + DSTR_FW_RING - s) % DSTR_FW_RING) - (w ? (int64_t)DSTR_FW_RING : 0);
        const int64_t b = a + (int64_t)len;
        if (b <= 0 || a >= (int64_t)m) continue;
        const uint32_t ja = a <= 0 ? 0u : (uint32_t)a / stride;
        const uint32_t jb = b >= (int64_t)m ? n : ((uint32_t)b + stride - 1u) / stride;
        cut[nc][0] = ja; cut[nc][1] = jb; nc++;
    }
    if (nc == 2u && cut[1][0] < cut[0][0]) { uint32_t t0 = cut[0][0], t1 = cut[0][1]; cut[0][0] = cut[1][0]; cut[0][1] = cut[1][1]; cut[1][0] = t0; cut[1][1] = t1; }
    uint32_t j = 0u;
    for (uint32_t c = 0; c < nc; c++) {
        if (cut[c][0] > j) cvbs_stream_feed(d->dec, in + j, cut[c][0] - j, si + j);
        if (cut[c][1] > j) { d->fw_samples += cut[c][1] - (cut[c][0] > j ? cut[c][0] : j); j = cut[c][1]; }
    }
    if (nc) d->fw_rec++;
    if (j < n) cvbs_stream_feed(d->dec, in + j, n - j, si + j);
}

/* ---- one complete record ---- */
/* decoder index of a header: DECIM2 records keep sample_index in ring steps */
static uint64_t dstr_hdr_si(const dstr_t *d, const ph_hdr_t *h)
{
    return ((h->flags & PH_HF_DECIM2) ? h->sample_index >> 1 : h->sample_index) + d->idx_add;
}

/* the decoder rate changes (DECIM2 on/off): a new decoder run, clock model and index continuity start again */
static void dstr_set_fs(dstr_t *d, uint32_t fs)
{
    d->fs_hz = fs;
    cvbs_stream_init(d->dec, fs, dstr_on_line, d);
    d->cpp = PH_CODES_PER_PI;
    dstr_set_std(d, 0u);
    d->off_valid = 0u;
    d->have_prev = 0u;
    d->a8_prev = -1;
    d->rr_n = 0u;                               /* old records are in the other index scale */
    d->fs_changes++;
}

static void dstr_record(dstr_t *d, const ph_hdr_t *h, const uint8_t *payload, uint64_t reap_ns)
{
    uint8_t fl = h->flags;
    uint32_t d2 = (fl & PH_HF_DECIM2) != 0u, a8 = !d2 && (fl & PH_HF_ABS8) != 0u;
    uint32_t fs = d2 ? d->fs_base / 2u : d->fs_base;
    if (fs != d->fs_hz) dstr_set_fs(d, fs);
    if (h->codes_per_pi != d->cpp) { d->cpp = h->codes_per_pi; d->cpp_changes++; DSTR_SET_CPP(d->dec, d->cpp); }
    uint64_t si = dstr_hdr_si(d, h);
    uint32_t n = h->n, seq = h->seq + d->seq_add;
    int32_t a8p = (a8 && d->have_prev && si == d->next_index && !(fl & (PH_HF_GAP | PH_HF_LANE_SWITCH)) &&
                   h->lane == d->lane) ? d->a8_prev : -1;   /* continuity of the absolute phase */
    d->a8_prev = a8 ? (int32_t)payload[n - 1u] : -1;
    if (a8) { d->rec_abs8++; if (a8p < 0) d->abs8_zero_starts++; }
    if (d2) d->rec_decim2++;
    d->records++;
    d->samples += n;
    if (!d->have_prev) { d->first_index = si; d->first_seq = seq; }
    else {
        if (seq != d->last_seq + 1u) d->seq_gaps++;
        if (si != d->next_index) {
            if (si > d->next_index) { d->idx_gaps++; d->gap_samples += si - d->next_index; }
            else { d->idx_back++; d->off_valid = 0u; }
            if (d->shm) d->shm->gaps_total = (uint32_t)(d->idx_gaps + d->idx_back);
        }
    }
    if (fl & PH_HF_GAP) d->hf_gap++;
    if (fl & PH_HF_OVERRUN) d->hf_overrun++;
    if (fl & PH_HF_TESTVEC) d->hf_testvec++;
    {                                                              /* round 5 D1, round 6 step 1 */
        const uint32_t fq = dstr_q_sel(h->lane, h->q_a, h->q_b) == DSTR_Q_FLOOR, lo = h->q_b <= DSTR_Q_DEAD;
        d->rec_floor += fq; d->rec_qlow += lo; d->rec_dead += (fq | lo);
    }
    if (fl & DSTR_HF_FOREIGN) d->rec_foreign++;
    if (d->cl_fmask) dstr_fw_learn(d, h->sample_index, n << d2, fl & DSTR_HF_FOREIGN);   /* w4 */
#ifdef PH_HF_PAUSE
    if (fl & PH_HF_PAUSE) d->rec_pause++;
#endif
    if (d->have_prev &&((fl & PH_HF_LANE_SWITCH) || h->lane != d->lane)) {
        d->lane_switches++;
        cvbs_stream_lane_switch(d->dec);
    }
    d->lane = h->lane; d->q_a = h->q_a; d->q_b = h->q_b;
    d->rec_lane[h->lane]++;                                        /* lane <= 2 (dstr_hdr_ok) */
    if (h->q_a != 0xffffu) { d->q_sum[0] += h->q_a; d->q_n[0]++; if (h->q_a > d->q_max[0]) d->q_max[0] = h->q_a; }
    if (h->q_b != 0xffffu) { d->q_sum[1] += h->q_b; d->q_n[1]++; if (h->q_b > d->q_max[1]) d->q_max[1] = h->q_b; }
    if (h->m7_cycles) { d->m7_last = h->m7_cycles; dstr_hist_add2(d, DSTR_H_M7, h->m7_cycles); }
    uint64_t end = si + n;
    d->next_index = end; d->last_seq = seq; d->have_prev = 1u;
    if (d->pace) d->pace(d, end, &reap_ns);
    dstr_off_update(d, reap_ns, end);
    int64_t ex = (int64_t)reap_ns - (dstr_off(d) + (int64_t)dstr_idx_ns(d, end));
    dstr_hist_add2(d, DSTR_H_REC, ex > 0 ? (uint64_t)ex : 0u);
    uint32_t skip = d->skip | d->skip_once;
    d->skip_once = 0u;
    if (!skip && d->latest_ns && d->rest_now >= 32u + n) {         /* a newer whole record is already in hand */
        int64_t age = d->off_valid ? (int64_t)DSTR_NOW_NS() - (dstr_off(d) + (int64_t)dstr_idx_ns(d, end)) : 0;
        uint64_t rest_ns = dstr_idx_ns(d, d->rest_now * n / (32u + n));
        if (age > (int64_t)d->latest_ns || rest_ns >= d->latest_ns) { skip = 1u; d->drop_latest++; }
    }
    if (skip) { d->drop_records++; d->drop_samples += n; return; }   /* latest wins: the decoder jumps over it */
    if (dstr_clean_drop(d, fl, n)) return;                          /* round 8 drop10: a hole for the decoder */
    d->cur_end = end;
    d->cur_reap_ns = reap_ns;
    { uint32_t k = d->rr_n++ % DSTR_RR; d->rr_si[k] = si; d->rr_end[k] = end; d->rr_reap[k] = reap_ns; }
    DSTR_CLOCK_REBASE();
    uint64_t t0 = DSTR_NOW_NS();
    const int8_t *in = (const int8_t *)payload;
    if (a8) { dstr_abs8_to_diff(d->conv, payload, n, a8p); in = d->conv; }
    if (d->cl_fmask) dstr_fw_feed(d, in, n, si, h->sample_index, 1u + d2);   /* w4 */
    else cvbs_stream_feed(d->dec, in, n, si);
    d->dec_ns += DSTR_NOW_NS() - t0;
    if (d->cl_score) dstr_score_rec(d, h->lane, n);
}

static int dstr_hdr_ok(const ph_hdr_t *h)
{
    return h->magic == PH_MAGIC && h->n > 0u && h->n <= DSTR_STAGE - 32u && h->lane <= 2u &&
           (h->codes_per_pi == PH_CODES_PER_PI || h->codes_per_pi == 128u);   /* 128: ABS8 (lane A takes both) */
}

/* A header in garbage can pass the format check and swallow up to 64 KiB (about 4 records). Once a stream is
 * running, accept a header only if its seq follows the last one or its sample_index is within 1 s of the expected
 * index. After DSTR_PLAUS_BYTES of resync (a restarted stream) any well-formed header is accepted again. */
static int dstr_hdr_accept(dstr_t *d, const ph_hdr_t *h)
{
    if (!dstr_hdr_ok(h)) return 0;
    if (!d->have_prev || d->resync_run >= DSTR_PLAUS_BYTES) return 1;
    uint32_t seq = h->seq + d->seq_add;
    uint64_t si = dstr_hdr_si(d, h), lo = d->next_index > d->fs_hz ? d->next_index - d->fs_hz : 0u;
    if (seq == d->last_seq + 1u || (si >= lo && si <= d->next_index + d->fs_hz)) return 1;
    d->hdr_implausible++;
    return 0;
}

static void dstr_drop(dstr_t *d, uint32_t nbytes)
{
    if (!d->lost_sync) { d->resyncs++; d->lost_sync = 1u; d->resync_run = 0u; }
    d->resync_bytes += nbytes;
    d->resync_run += nbytes;
}

/* An error URB lost bytes: a record staged from before it must not be completed with bytes from after it. */
static void dstr_drop_partial(dstr_t *d)
{
    if (!d->have) return;
    d->partial_dropped++;
    dstr_drop(d, d->have);
    d->have = 0u;
}

static void dstr_cpy(uint8_t *dst, const uint8_t *src, uint32_t n) { while (n--) *dst++ = *src++; }

static uint32_t dstr_le32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

/* the first 20 bytes of a CMD_IQ_STREAM_PH trailer: {ODJI, 16, status, len} + "END1" */
static int dstr_trl_ok(const uint8_t *s)
{
    uint32_t len = dstr_le32(s + 12);
    return dstr_le32(s) == DSTR_ODJI_MAGIC && dstr_le32(s + 4) == CMD_IQ_STREAM_PH && len >= 8u &&
           len <= DSTR_END_MAXLEN && dstr_le32(s + 16) == DSTR_END_MAGIC;
}

/* s = a whole trailer (16 + len bytes) */
static void dstr_trailer(dstr_t *d, const uint8_t *s)
{
    uint32_t len = dstr_le32(s + 12);
    const uint8_t *e = s + 16;
#define DSTR_EF(o) (len >= (o) + 4u ? dstr_le32(e + (o)) : 0u)
    d->ended++;
    d->end_status = dstr_le32(s + 8);
    d->end_len = len;
    d->end_reason = DSTR_EF(DSTR_EO_REASON);
    d->end_mode = DSTR_EF(DSTR_EO_MODE);
    d->end_samples = (uint64_t)DSTR_EF(DSTR_EO_SAMPLES) | (uint64_t)DSTR_EF(DSTR_EO_SAMPLES + 4u) << 32;
    d->end_records = DSTR_EF(DSTR_EO_RECORDS);
    d->end_gaps = DSTR_EF(DSTR_EO_GAPS);
    d->end_overruns = DSTR_EF(DSTR_EO_OVERRUNS);
    d->end_send_retries = DSTR_EF(DSTR_EO_RETRIES);
    d->end_lap_est = DSTR_EF(DSTR_EO_LAP);
    d->end_rate_khz = DSTR_EF(DSTR_EO_RATE);
    d->end_payload_steps = (uint64_t)DSTR_EF(DSTR_EO_PSTEPS) | (uint64_t)DSTR_EF(DSTR_EO_PSTEPS + 4u) << 32;
    d->end_stream_steps = (uint64_t)DSTR_EF(DSTR_EO_SSTEPS) | (uint64_t)DSTR_EF(DSTR_EO_SSTEPS + 4u) << 32;
    d->end_safe_ticks = DSTR_EF(DSTR_EO_SAFE);
    d->end_wall_ticks = DSTR_EF(DSTR_EO_WALLT);
    for (uint32_t i = 0; i < DSTR_ARM_WORDS; i++) d->end_arm_w[i] = DSTR_EF(DSTR_EO_ARM + 4u * i);   /* round 6 */
    d->end_arm = len >= DSTR_END_SIZE_ARM && d->end_arm_w[DSTR_ARM_ATTEMPTS] != 0u;
#undef DSTR_EF
}

/* lane B round 8 step 1: covered x 10000 = payload steps / (wall ticks x steps per tick); older trailers: payload /
   stream steps (overcounted ~1.4x by pointer glitches in r6) */
static inline uint64_t dstr_covered_x1e4(const dstr_t *d)
{
    const uint64_t den = d->end_wall_ticks * (uint64_t)(d->end_rate_khz ? d->end_rate_khz : 15360u);
    if (d->end_wall_ticks) return d->end_payload_steps * 10000u / den;
    return d->end_stream_steps ? d->end_payload_steps * 10000u / d->end_stream_steps : 0u;
}

/* ---- round 5: status text shared by the daemon and the host tests ("key=value\n", no libc) ---- */
static inline char *dstr_put(char *p, const char *s) { while (*s) *p++ = *s++; *p = 0; return p; }
static inline char *dstr_put_u(char *p, uint64_t v)
{
    char t[24]; int n = 0;
    do { t[n++] = (char)('0' + (int)(v % 10u)); v /= 10u; } while (v);
    while (n) *p++ = t[--n];
    *p = 0; return p;
}
static inline char *dstr_put_x10(char *p, uint64_t v) { p = dstr_put_u(p, v / 10u); p = dstr_put(p, "."); return dstr_put_u(p, v % 10u); }
static inline char *dstr_kv(char *p, const char *k, uint64_t v) { p = dstr_put(p, k); p = dstr_put(p, "="); p = dstr_put_u(p, v); return dstr_put(p, "\n"); }
static inline uint64_t dstr_permille(uint64_t a, uint64_t b) { return b ? (a * 1000u + b / 2u) / b : 0u; }

/* step 1: lane A round 4 counters, names fixed in stream/cvbs_stream_STATUS.md ("status export") */
static inline uint32_t dstr_dec_l_x1000(const cvbs_stream_stats_t *cs)
{
    return cs->line_samples_mean > 0.0f ? (uint32_t)(cs->line_samples_mean * 1000 + 0.5) : 0u;
}
static inline char *dstr_status_dec(char *p, const cvbs_stream_stats_t *cs)
{
    p = dstr_kv(p, "dec_L_x1000", dstr_dec_l_x1000(cs));
    p = dstr_kv(p, "dec_hlocks", cs->hlocks);
    p = dstr_kv(p, "dec_vdrop", cs->vdrop);
    p = dstr_kv(p, "dec_vrelocks", cs->vrelocks);
    p = dstr_kv(p, "dec_std_switches", cs->std_switches);
    p = dstr_kv(p, "dec_unplaced", cs->unplaced);
#ifdef CVBS_STATS_HAS_R7
    p = dstr_kv(p, "dec_hlost", cs->hlost);                  /* round 7: H losses (16th / 48th missing edge) */
    p = dstr_kv(p, "dec_hlost_gap", cs->hlost_gap);          /* of them: miss run began within 3 lines after a hole */
    p = dstr_kv(p, "dec_acq_lines", cs->acq_lines);          /* line periods spent re-acquiring H */
    p = dstr_kv(p, "dec_relevels", cs->relevels);            /* CVS_R7_RELEVEL */
    p = dstr_kv(p, "dec_vfalse", cs->vfalse);                /* CVS_R7_VPAT: disagreeing V runs rejected */
#endif
#ifdef DSTR_LOCKED_FIELDS
    p = dstr_kv(p, "dec_locked_fields", DSTR_LOCKED_FIELDS(cs));
#else
    p = dstr_put(p, "dec_locked_fields=na\n");
#endif
    return p;
}

/* step 4 (D1): run totals of the listening share (records not in state D), foreign share and pauses */
static inline uint64_t dstr_pauses(const dstr_t *d) { return d->hf_gap + d->rec_pause; }
static inline char *dstr_status_listen(char *p, const dstr_t *d)
{
    p = dstr_kv(p, "rec_dead", d->rec_dead);
    p = dstr_kv(p, "rec_floor", d->rec_floor);               /* round 6: selected lane q == 0xfffe (new hook) */
    p = dstr_kv(p, "rec_qlow", d->rec_qlow);                 /* q_b <= 5 (old-hook state D) */
    p = dstr_kv(p, "listen_pct_x10", dstr_permille(d->records - d->rec_dead, d->records));
    p = dstr_kv(p, "rec_foreign", d->rec_foreign);
    p = dstr_kv(p, "foreign_pct_x10", dstr_permille(d->rec_foreign, d->records));
    p = dstr_kv(p, "pauses", dstr_pauses(d));
#ifdef PH_HF_PAUSE
    p = dstr_kv(p, "pause_flag_records", d->rec_pause);
#else
    p = dstr_put(p, "pause_flag_records=na\n");
#endif
    return p;
}

/* round 6 step 2: lane B round 9 arm block. Status: m7_end_arm=0|1 always, the 14 words only with the block (register
   words in hex), m7_end_arm_bad_state = the last probe saw rejects (lane B's CLI "BAD_STATE"). */
static inline char *dstr_put_hex(char *p, uint32_t v)
{
    p = dstr_put(p, "0x");
    for (int s = 28; s >= 0; s -= 4) *p++ = "0123456789abcdef"[(v >> s) & 15u];
    *p = 0; return p;
}
static inline uint32_t dstr_arm_bad(const dstr_t *d)
{
    uint32_t a = d->end_arm_w[DSTR_ARM_ATTEMPTS];
    if (!d->end_arm) return 0u;
    if (a > 3u) a = 3u;
    return d->end_arm_w[DSTR_ARM_PROBE_REJ0 + a - 1u] != 0u;
}
#define DSTR_ARM_HEX_MASK 0x3f8u             /* dump_base .. nf_last are register values */
static inline char *dstr_status_arm(char *p, const dstr_t *d)
{
    static const char *const key[DSTR_ARM_WORDS] = { "attempts", "start_ticks", "hold_cyc", "dump_base", "ctl_found",
        "ctl_last", "cnt_last", "wp_last", "nf_found", "nf_last", "probe_rej0", "probe_rej1", "probe_rej2", "probe_reads" };
    p = dstr_kv(p, "m7_end_arm", d->end_arm);
    if (!d->end_arm) return p;
    for (uint32_t i = 0; i < DSTR_ARM_WORDS; i++) {
        p = dstr_put(p, "m7_end_arm_"); p = dstr_put(p, key[i]); p = dstr_put(p, "=");
        p = ((DSTR_ARM_HEX_MASK >> i) & 1u) ? dstr_put_hex(p, d->end_arm_w[i]) : dstr_put_u(p, d->end_arm_w[i]);
        p = dstr_put(p, "\n");
    }
    return dstr_kv(p, "m7_end_arm_bad_state", dstr_arm_bad(d));
}
/* the stdout line after m7_trailer= (empty string without the block) */
static inline char *dstr_arm_line(char *p, const dstr_t *d)
{
    const uint32_t *w = d->end_arm_w;
    *p = 0;
    if (!d->end_arm) return p;
    p = dstr_put(p, "arm2: attempts="); p = dstr_put_u(p, w[DSTR_ARM_ATTEMPTS]);
    p = dstr_put(p, " start_ticks=");
    p = w[DSTR_ARM_START_TICKS] == 0xffffffffu ? dstr_put(p, "never") : dstr_put_u(p, w[DSTR_ARM_START_TICKS]);
    p = dstr_put(p, " probe_rej="); p = dstr_put_u(p, w[DSTR_ARM_PROBE_REJ0]);
    p = dstr_put(p, "/"); p = dstr_put_u(p, w[DSTR_ARM_PROBE_REJ1]);
    p = dstr_put(p, "/"); p = dstr_put_u(p, w[DSTR_ARM_PROBE_REJ2]);
    p = dstr_put(p, " probe_reads="); p = dstr_put_u(p, w[DSTR_ARM_PROBE_READS]);
    p = dstr_put(p, " hold_cyc="); p = dstr_put_u(p, w[DSTR_ARM_HOLD_CYC]);
    p = dstr_put(p, " nf_found="); p = dstr_put_hex(p, w[DSTR_ARM_NF_FOUND]);
    p = dstr_put(p, " nf_last="); p = dstr_put_hex(p, w[DSTR_ARM_NF_LAST]);
    p = dstr_put(p, " ctl_last="); p = dstr_put_hex(p, w[DSTR_ARM_CTL_LAST]);
    return dstr_put(p, dstr_arm_bad(d) ? " BAD_STATE\n" : " ok\n");
}

/* step 5 (D2): stage ages p50/p95 (us) of the histogram set H (period or run) */
static inline char *dstr_status_stages(char *p, const dstr_hist_t *H)
{
    static const char *const nm[5] = { "stage_fill", "stage_arrive", "stage_decode", "stage_shm", "stage_e2e" };
    uint64_t sum = 0;
    for (int k = 0; k < 5; k++) {
        const dstr_hist_t *h = &H[DSTR_H_FILL + k];
        uint64_t p50 = dstr_hist_pct(h, 50) / 1000u, p95 = dstr_hist_pct(h, 95) / 1000u;
        if (k < 4) sum += p50;
        p = dstr_put(p, nm[k]); p = dstr_put(p, "_p50_us="); p = dstr_put_u(p, p50);
        p = dstr_put(p, "\n"); p = dstr_put(p, nm[k]); p = dstr_put(p, "_p95_us="); p = dstr_put_u(p, p95);
        p = dstr_put(p, "\n");
    }
    p = dstr_kv(p, "stage_n", H[DSTR_H_E2E].n);
    return dstr_kv(p, "stage_sum_p50_us", sum);
}

/* steps 2 + 4: one line per status period from two snapshots */
typedef struct {
    uint64_t t, records, lane0, lane1, sw, lines, fields, dead, foreign, pauses, samples, next_index, lockf;
    uint64_t noisy;              /* round 7: clean rows = lines - noisy (rows without CVBS_LF_NOISY) */
    uint64_t sc_samples[3], sc_clean[3], sc_hl[3], sc_vr[3];   /* round 8 score (lanes A, B, MRC) */
} dstr_live_t;

/* round 8 score: `A air_ms=.. clean_s=.. hl_s=.. vr_s=.. B ... best=A|B|na`. Rates are per second of that lane's own
 * air time (decoded samples / fs), so the two antennas compare even when one held the lane longer; MRC only if fed;
 * best = the lane with more clean rows per second among lanes with >= 100 ms of air in the period. */
static inline char *dstr_ant_line(char *p, const dstr_live_t *a, const dstr_live_t *b, uint32_t fs)
{
    static const char *nm[3] = { "A", "B", "MRC" };
    uint64_t best_v = 0u; int best = -1;
    for (int k = 0; k < 3; k++) {
        const uint64_t ds = b->sc_samples[k] - a->sc_samples[k], air = fs ? ds * 1000u / fs : 0u;
        if (k == 2 && ds == 0u) continue;
        const uint64_t cs = ds ? (b->sc_clean[k] - a->sc_clean[k]) * fs / ds : 0u;
        p = dstr_put(p, k ? " " : ""); p = dstr_put(p, nm[k]);
        p = dstr_put(p, " air_ms="); p = dstr_put_u(p, air);
        p = dstr_put(p, " clean_s="); p = dstr_put_u(p, cs);
        p = dstr_put(p, " hl_s="); p = dstr_put_x10(p, ds ? (b->sc_hl[k] - a->sc_hl[k]) * 10u * fs / ds : 0u);
        p = dstr_put(p, " vr_s="); p = dstr_put_x10(p, ds ? (b->sc_vr[k] - a->sc_vr[k]) * 10u * fs / ds : 0u);
        if (air >= 100u && (best < 0 || cs > best_v)) { best = k; best_v = cs; }
    }
    p = dstr_put(p, " best="); return dstr_put(p, best < 0 ? "na" : nm[best]);
}

static inline void dstr_live_take(dstr_live_t *v, const dstr_t *d, const cvbs_stream_stats_t *cs, uint64_t t)
{
    v->t = t; v->records = d->records; v->lane0 = d->rec_lane[0]; v->lane1 = d->rec_lane[1]; v->sw = d->lane_switches;
    v->lines = d->lines; v->fields = d->fields; v->dead = d->rec_dead; v->foreign = d->rec_foreign;
    v->pauses = dstr_pauses(d); v->samples = d->samples; v->next_index = d->next_index; v->noisy = d->noisy;
    for (int k = 0; k < 3; k++) {
        v->sc_samples[k] = d->sc_samples[k]; v->sc_clean[k] = d->sc_clean[k]; v->sc_hl[k] = d->sc_hl[k]; v->sc_vr[k] = d->sc_vr[k];
    }
#ifdef DSTR_LOCKED_FIELDS
    v->lockf = DSTR_LOCKED_FIELDS(cs);
#else
    (void)cs; v->lockf = 0u;
#endif
}

/* round 7: rows per second as a share of the nominal 240 x 59.94 (NTSC) or 288 x 50 (PAL), permille */
static inline uint64_t dstr_row_share_x1000(uint64_t rows, uint64_t dt_ns, uint32_t is_pal)
{
    uint64_t ls10 = dt_ns ? rows * 10000000000ull / dt_ns : 0u;       /* lines per second x 10 */
    return is_pal ? (ls10 * 100u + 7200u) / 14400u : (ls10 * 1000u + 71928u) / 143856u;
}

/* cov = payload samples / (fs x wall time) (live form of lane B's headline; real only for --stream and realtime
 * replay), idx = payload / sample-index span, m7_cov = the trailer headline once the trailer has arrived. */
static inline char *dstr_live_line(char *p, const dstr_live_t *a, const dstr_live_t *b, const dstr_t *d, uint32_t is_pal)
{
    uint64_t dt = b->t > a->t ? b->t - a->t : 1u, dr = b->records - a->records, ds = b->samples - a->samples;
    uint64_t exp = (uint64_t)d->fs_hz * (dt / 1000u) / 1000000u;
    p = dstr_put(p, "t_ms="); p = dstr_put_u(p, b->t / 1000000u);
    p = dstr_put(p, " cov="); p = dstr_put_x10(p, dstr_permille(ds, exp));
    p = dstr_put(p, " idx=");
    if (b->next_index > a->next_index) p = dstr_put_x10(p, dstr_permille(ds, b->next_index - a->next_index));
    else p = dstr_put(p, "na");
    if (d->ended) { uint64_t c = dstr_covered_x1e4(d); p = dstr_put(p, " m7_cov="); p = dstr_put_x10(p, c / 10u); }
    p = dstr_put(p, " laneA="); p = dstr_put_x10(p, dstr_permille(b->lane0 - a->lane0, dr));
    p = dstr_put(p, " laneB="); p = dstr_put_x10(p, dstr_permille(b->lane1 - a->lane1, dr));
    p = dstr_put(p, " sw="); p = dstr_put_u(p, b->sw - a->sw);
    p = dstr_put(p, is_pal ? " std=PAL" : " std=NTSC");
    p = dstr_put(p, " lines_s="); p = dstr_put_u(p, (b->lines - a->lines) * 1000000000u / dt);
    /* round 7: published-row share = lines_s / (240 x 59.94 NTSC, 288 x 50 PAL) in %, clean = rows without NOISY */
    p = dstr_put(p, " rows="); p = dstr_put_x10(p, dstr_row_share_x1000(b->lines - a->lines, dt, is_pal));
    p = dstr_put(p, " clean="); p = dstr_put_x10(p, dstr_row_share_x1000((b->lines - a->lines) - (b->noisy - a->noisy), dt, is_pal));
    p = dstr_put(p, " fields_s="); p = dstr_put_x10(p, (b->fields - a->fields) * 10000000000u / dt);
    p = dstr_put(p, " listen="); p = dstr_put_x10(p, dstr_permille(dr - (b->dead - a->dead), dr));
    p = dstr_put(p, " foreign="); p = dstr_put_x10(p, dstr_permille(b->foreign - a->foreign, dr));
    p = dstr_put(p, " pauses="); p = dstr_put_u(p, b->pauses - a->pauses);
    p = dstr_put(p, " lockf_s=");
#ifdef DSTR_LOCKED_FIELDS
    p = dstr_put_x10(p, (b->lockf - a->lockf) * 10000000000u / dt);
#else
    p = dstr_put(p, "na");
#endif
    p = dstr_put(p, " recs="); p = dstr_put_u(p, dr);
    return dstr_put(p, "\n");
}

/* A trailer anywhere in a transfer that is not parsed as a stream (the drain after a stop). 1 = found. */
static int dstr_trailer_scan(dstr_t *d, const uint8_t *b, uint64_t n)
{
    for (uint64_t i = 0; i + 20u <= n; i++)
        if (b[i] == 0x4fu && dstr_trl_ok(b + i) && i + 16u + dstr_le32(b + i + 12) <= n) { dstr_trailer(d, b + i); return 1; }
    return 0;
}

static void dstr_push_inner(dstr_t *d, const uint8_t *p, uint32_t len, uint64_t t)
{
    static const uint8_t M[4] = { 0x50u, 0x48u, 0x53u, 0x31u };   /* PH_MAGIC little-endian, "PHS1" */
    static const uint8_t T[4] = { 0x4fu, 0x44u, 0x4au, 0x49u };   /* DSTR_ODJI_MAGIC little-endian, "ODJI" */
    while (len) {
        if (d->have == 0u) {
            const uint8_t *mg = p[0] == T[0] ? T : M;
            uint32_t m = len < 4u ? len : 4u, k = 0;
            while (k < m && p[k] == mg[k]) k++;
            if (k < m) {                                   /* not a record start: skip to the next 'P' or 'O' */
                uint32_t j = 1u;
                while (j < len && p[j] != M[0] && p[j] != T[0]) j++;
                dstr_drop(d, j); p += j; len -= j;
                continue;
            }
            if (mg == T) { d->trl = 1u; }                  /* a trailer: staged below */
            else if (len < 32u) { dstr_cpy(d->stage, p, len); d->have = len; return; }
        }
        if (d->trl) {                                      /* trailer: 20 bytes decide, then 16 + len are staged */
            uint32_t need = d->have < 20u ? 20u : 16u + dstr_le32(d->stage + 12);
            uint32_t take = need - d->have;
            if (take > len) take = len;
            dstr_cpy(d->stage + d->have, p, take); d->have += take; p += take; len -= take;
            if (d->have < need) return;
            if (need == 20u) {
                if (!dstr_trl_ok(d->stage)) {              /* not a trailer: drop one byte, rescan the other 19 */
                    uint8_t tmp[19];
                    dstr_cpy(tmp, d->stage + 1, 19u);
                    d->trl_bad++; d->trl = 0u; d->have = 0u; dstr_drop(d, 1u);
                    dstr_push_inner(d, tmp, 19u, t);
                }
                continue;                                  /* len >= 8: the body follows */
            }
            dstr_trailer(d, d->stage);
            d->trl = 0u; d->have = 0u; d->lost_sync = 0u;
            continue;
        }
        if (d->have == 0u) {
            const ph_hdr_t *h = (const ph_hdr_t *)p;
            if (!dstr_hdr_accept(d, h)) { d->bad_hdr++; dstr_drop(d, 1u); p++; len--; continue; }
            uint32_t rec = 32u + h->n;
            if (len >= rec) {                              /* whole record in this buffer: feed in place */
                d->lost_sync = 0u;
                d->rest_now = (uint64_t)(len - rec) + d->batch_rest;
                dstr_record(d, h, p + 32u, t);
                p += rec; len -= rec;
                continue;
            }
            dstr_cpy(d->stage, p, len); d->have = len;
            return;
        }
        if (d->have < 32u) {                               /* complete the staged header */
            uint32_t take = 32u - d->have;
            if (take > len) take = len;
            dstr_cpy(d->stage + d->have, p, take); d->have += take; p += take; len -= take;
            if (d->have < 32u) return;
            if (!dstr_hdr_accept(d, (const ph_hdr_t *)d->stage)) {
                uint8_t tmp[31];
                dstr_cpy(tmp, d->stage + 1, 31u);
                d->bad_hdr++; dstr_drop(d, 1u); d->have = 0u;
                dstr_push_inner(d, tmp, 31u, t);           /* rescan the 31 staged bytes, then go on with p */
                continue;
            }
        }
        {
            const ph_hdr_t *h = (const ph_hdr_t *)d->stage;
            uint32_t rec = 32u + h->n, take = rec - d->have;
            if (take > len) take = len;
            dstr_cpy(d->stage + d->have, p, take); d->have += take; p += take; len -= take;
            if (d->have == rec) {
                d->lost_sync = 0u; d->have = 0u;
                d->rest_now = (uint64_t)len + d->batch_rest;
                dstr_record(d, h, d->stage + 32u, t);
            }
        }
    }
}

/* Push len bytes that arrived (were reaped / read) at CLOCK_MONOTONIC t. */
static void dstr_push(dstr_t *d, const uint8_t *p, uint32_t len, uint64_t t)
{
    d->bytes_in += len;
    dstr_push_inner(d, p, len, t);
}

/* ---- URB queue for --stream (portable: the host test drives it with a mock reaper) ----
 * nu slots, 2*nu buffers: nu in flight plus up to nu held by one reap pass. A reaped buffer is never resubmitted
 * before it has been parsed: its slot is re-armed at once with a spare buffer, and the reaped buffer goes back to the
 * free list only after dstr_push() returned (nothing keeps a pointer into it: split records are copied to stage). */
typedef struct {
    int (*reap)(void *ctx, uint32_t *slot, uint8_t **buf, int32_t *got, int32_t *status);  /* 0 one, 1 none, -1 fatal */
    int (*submit)(void *ctx, uint32_t slot, uint8_t *buf);                                 /* 0 = queued */
    void *ctx;
    volatile uint32_t *stop;     /* checked before every reap */
    uint32_t nu, drop_batch;     /* drop_batch 0 = never drop */
    uint32_t busy[DSTR_MAX_URBS];
    uint8_t *freeb[2u * DSTR_MAX_URBS];
    uint32_t nfree, inflight, pending_min;
    uint64_t t_data;             /* reap time of the last URB with data */
    uint64_t passes, done, err, submit_err, rearm, full_batches, batch_ge3, batch_max, bytes, span_max;
} dstr_urbq_t;

static void dstr_urbq_init(dstr_urbq_t *q, uint32_t nu, uint8_t *pool, uint32_t sz)
{
    dstr_bzero(q, sizeof(*q));
    q->nu = nu > DSTR_MAX_URBS ? DSTR_MAX_URBS : nu;
    for (uint32_t i = 0; i < 2u * q->nu; i++) q->freeb[q->nfree++] = pool + (uint64_t)i * sz;
    q->pending_min = 0xffffffffu;
}

/* queue slot i with a free buffer; 1 = queued */
static int dstr_urbq_arm(dstr_urbq_t *q, uint32_t i)
{
    if (i >= q->nu || q->busy[i] || !q->nfree) return 0;
    uint8_t *b = q->freeb[--q->nfree];
    if (q->submit(q->ctx, i, b) == 0) { q->busy[i] = 1u; q->inflight++; return 1; }
    q->freeb[q->nfree++] = b;
    q->submit_err++;
    return 0;
}

/* One pass: re-arm idle slots, reap at most nu completed URBs (re-arming each slot before any parsing), then parse
 * the batch in order. Latest wins: a batch of drop_batch or more URBs means the decoder is behind, so all but the
 * newest are parsed for the counters only. Returns the number reaped, -1 on a fatal error. Always returns. */
static int dstr_urbq_pass(dstr_t *d, dstr_urbq_t *q)
{
    uint32_t slot[DSTR_MAX_URBS], k = 0;
    uint8_t *buf[DSTR_MAX_URBS];
    int32_t got[DSTR_MAX_URBS], stt[DSTR_MAX_URBS];
    uint64_t tr[DSTR_MAX_URBS];
    int fatal = 0;
    for (uint32_t i = 0; i < q->nu; i++) if (!q->busy[i] && dstr_urbq_arm(q, i) && q->passes) q->rearm++;
    uint32_t pend0 = q->inflight;
    while (k < q->nu && !(q->stop && *q->stop)) {
        uint32_t i = 0;
        uint8_t *b = 0;
        int32_t g = 0, s = 0;
        int r = q->reap(q->ctx, &i, &b, &g, &s);
        if (r != 0) { if (r < 0) fatal = 1; break; }
        if (i < q->nu && q->busy[i]) { q->busy[i] = 0u; q->inflight--; }
        slot[k] = i; buf[k] = b; got[k] = g; stt[k] = s; tr[k] = DSTR_NOW_NS(); k++;
        if (s == -19 /* ENODEV */ || s == -108 /* ESHUTDOWN */) fatal = 1;
        if (!fatal) dstr_urbq_arm(q, i);                   /* refill with a spare buffer, never with b */
    }
    q->passes++;
    if (k > q->batch_max) q->batch_max = k;
    if (k >= 3u) q->batch_ge3++;
    if (k && k >= q->nu) q->full_batches++;              /* the whole queue had completed: the device may starve */
    if (k) { uint32_t pend = pend0 > k ? pend0 - k : 0u; if (pend < q->pending_min) q->pending_min = pend; }
    uint32_t skip_n = (q->drop_batch && k >= q->drop_batch) ? k - 1u : 0u;   /* old URB-count rule (A/B) */
    uint64_t ni0 = d->next_index, suf[DSTR_MAX_URBS + 1u];
    int had = (int)d->have_prev;
    suf[k] = 0u;                                         /* bytes reaped after URB j: what is already in hand */
    for (uint32_t j = k; j-- > 0u;) suf[j] = suf[j + 1u] + ((stt[j] == 0 && got[j] > 0) ? (uint64_t)got[j] : 0u);
    for (uint32_t j = 0; j < k; j++) {
        if (stt[j] != 0) { q->err++; dstr_drop_partial(d); }
        else if (got[j] > 0) {
            d->batch_rest = suf[j + 1u];
            d->skip = j < skip_n;
            dstr_push(d, buf[j], (uint32_t)got[j], tr[j]);
            q->bytes += (uint64_t)got[j];
            q->t_data = tr[j];
        }
        q->freeb[q->nfree++] = buf[j];                     /* parsed: the buffer may be queued again */
        q->done++;
    }
    d->skip = 0u;
    d->batch_rest = 0u;
    (void)slot;
    if (had && d->next_index > ni0 && d->next_index - ni0 > q->span_max) q->span_max = d->next_index - ni0;
    return fatal ? -1 : (int)k;
}

/* ---- rows file system: only tmpfs/ramfs have no writeback (ext4 stalled the decoder thread up to 230 ms) ---- */
static int dstr_shm_fs_ok(uint64_t f_type) { return f_type == DSTR_TMPFS_MAGIC || f_type == DSTR_RAMFS_MAGIC; }

/* ---- per-line clock calibration ----
 * The cheap counter (CNTVCT on the goggles) is checked against CLOCK_MONOTONIC over ~20 ms with a 0.1 % tolerance
 * (20 us). Round 1 read one (counter, clock) pair at each end, so a single preemption or slow syscall between the two
 * reads failed the check and the run fell back to clock_src=syscall. Each end point is now the tightest of
 * DSTR_CAL_TRIES (counter, clock, counter) brackets, with the clock matched to the bracket midpoint. */
#define DSTR_CAL_TRIES 8u
typedef struct { uint64_t c, n, w; } dstr_cal_pt_t;   /* counter at the clock read, clock ns, bracket width (counts) */
typedef uint64_t (*dstr_rd_fn)(void);

static void dstr_cal_point(dstr_rd_fn cnt, dstr_rd_fn mono, dstr_cal_pt_t *p)
{
    p->w = ~0ull; p->c = 0; p->n = 0;
    for (uint32_t i = 0; i < DSTR_CAL_TRIES; i++) {
        uint64_t c0 = cnt(), n = mono(), c1 = cnt();
        if (c1 >= c0 && c1 - c0 < p->w) { p->w = c1 - c0; p->c = c0 + (c1 - c0) / 2u; p->n = n; }
    }
}

/* 1 = the counter at frq Hz runs at the clock's rate within 0.1 %; *err_ns = |clock span - counter span| */
static int dstr_cal_ok(const dstr_cal_pt_t *a, const dstr_cal_pt_t *b, uint64_t frq, uint64_t *err_ns)
{
    if (!frq || b->n <= a->n || b->c <= a->c) { *err_ns = ~0ull; return 0; }
    uint64_t dn = b->n - a->n, dc = ((b->c - a->c) * 1000000000ull) / frq, e = dn > dc ? dn - dc : dc - dn;
    *err_ns = e;
    return e * 1000u < dn;
}

/* ---- round 7: cntvct -> CLOCK_MONOTONIC offset log ----
 * off = CLOCK_MONOTONIC - counter_ns (raw counter at frq Hz, no rebase) from a dstr_cal_point bracket, taken at start,
 * every 10 s and at the end; drift = off - off(start). The per-line clock rebases on every record, so a drift only
 * matters to readers that compare row_t_ns with their own CLOCK_MONOTONIC; the gate is |drift| < 0.1 ms. */
typedef struct { int64_t off0, off_last, drift_max; uint64_t n; uint32_t bad; } dstr_clk_t;
static inline uint64_t dstr_cnt_ns(uint64_t c, uint64_t frq)
{
    return (c / frq) * 1000000000ull + ((c % frq) * 1000000000ull) / frq;   /* no overflow for any uptime */
}
static inline int64_t dstr_clk_add(dstr_clk_t *k, const dstr_cal_pt_t *pt, uint64_t frq)
{
    int64_t o = (int64_t)pt->n - (int64_t)dstr_cnt_ns(pt->c, frq);
    if (!k->n) k->off0 = o;
    int64_t dr = o - k->off0, a = dr < 0 ? -dr : dr;
    if (a > k->drift_max) k->drift_max = a;
    if (a >= DSTR_CLK_GATE_NS) k->bad++;
    k->off_last = o; k->n++;
    return dr;
}
static inline char *dstr_put_s(char *p, int64_t v)
{
    if (v < 0) { p = dstr_put(p, "-"); return dstr_put_u(p, (uint64_t)(-v)); }
    return dstr_put_u(p, (uint64_t)v);
}
/* stdout line: "clk t_s=10 off_ns=... drift_ns=... ok|DRIFT" */
static inline char *dstr_clk_line(char *p, const dstr_clk_t *k, uint64_t t_s)
{
    int64_t dr = k->off_last - k->off0;
    p = dstr_put(p, "clk t_s="); p = dstr_put_u(p, t_s);
    p = dstr_put(p, " off_ns="); p = dstr_put_s(p, k->off_last);
    p = dstr_put(p, " drift_ns="); p = dstr_put_s(p, dr);
    p = dstr_put(p, (dr < DSTR_CLK_GATE_NS && dr > -DSTR_CLK_GATE_NS) ? " ok\n" : " DRIFT\n");
    return p;
}
/* status keys of round 7 step 3 (period or run window H) */
static inline char *dstr_status_r7(char *p, const dstr_t *d, const dstr_hist_t *H, const dstr_clk_t *k)
{
    p = dstr_kv(p, "off_win_ms", d->off_win_ns / 1000000u);
    p = dstr_kv(p, "hold_p50_us", dstr_hist_pct(&H[DSTR_H_HOLD], 50) / 1000u);
    p = dstr_kv(p, "hold_p95_us", dstr_hist_pct(&H[DSTR_H_HOLD], 95) / 1000u);
    p = dstr_kv(p, "hold_n", H[DSTR_H_HOLD].n);
    p = dstr_kv(p, "hold_unknown", d->hold_unknown);
    p = dstr_kv(p, "shm_ext", d->ext_on);
    if (!k) return p;
    p = dstr_kv(p, "clk_samples", k->n);
    p = dstr_put(p, "clk_off0_ns="); p = dstr_put_s(p, k->off0); p = dstr_put(p, "\n");
    p = dstr_put(p, "clk_drift_ns="); p = dstr_put_s(p, k->off_last - k->off0); p = dstr_put(p, "\n");
    p = dstr_kv(p, "clk_drift_max_ns", (uint64_t)k->drift_max);
    p = dstr_kv(p, "clk_drift_bad", k->bad);
    return dstr_kv(p, "clk_drift_ok", k->n >= 2u && !k->bad ? 1u : 0u);
}

#ifdef DSTR_HAS_R8
/* round 8 status keys: the clean options in use (after the preset), their run counters, and the `ant` line of the
 * same window (ant = the line without "ant ", ending in "\n"; 0 = score off) */
static inline char *dstr_status_r8(char *p, const dstr_t *d, uint32_t clean, const char *ant)
{
    p = dstr_kv(p, "clean", clean);
    p = dstr_kv(p, "cl_drop10", d->cl_drop10);
    p = dstr_kv(p, "cl_hold", d->cl_hold);
    p = dstr_kv(p, "cl_hlp", d->cl_hlp);
    p = dstr_kv(p, "cl_vlp", d->cl_vlp);
    p = dstr_kv(p, "cl_score", d->cl_score);
    p = dstr_kv(p, "rec_drop10", d->rec_drop10);
    p = dstr_kv(p, "drop10_samples", d->drop10_samples);
    p = dstr_kv(p, "drop10_ms", d->fs_hz ? d->drop10_samples * 1000u / d->fs_hz : 0u);
    p = dstr_kv(p, "hold_rows", d->hold_rows);
    p = dstr_kv(p, "hold_cap_rows", d->hold_cap_rows);
    p = dstr_kv(p, "vlp_rows", d->vlp_rows);
    if (d->cl_fmask) {                                              /* w4 fmask counters; absent when off (status unchanged) */
        p = dstr_kv(p, "cl_fmask", d->cl_fmask);
        p = dstr_kv(p, "fw_ok", d->fw_ok);
        p = dstr_kv(p, "fw_lo", d->fw_lo);
        p = dstr_kv(p, "fw_span", d->fw_span);
        p = dstr_kv(p, "fw_rec", d->fw_rec);
        p = dstr_kv(p, "fw_samples", d->fw_samples);
        p = dstr_kv(p, "fw_resets", d->fw_resets);
    }
    if (ant) { p = dstr_put(p, "ant="); p = dstr_put(p, ant); }
    return p;
}
#endif

#endif /* DAEMON_STREAM_H */
