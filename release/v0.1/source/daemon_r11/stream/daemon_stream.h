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
 *     off   = min over the last 1-2 s of (reap_ns(record) - t(record_end_index)),   t(i) = i / fs in ns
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
#define DSTR_NH         9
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
    uint32_t wseq;
    uint32_t pcur;               /* per[pcur] is written by the decoder thread; the other one belongs to the status
                                  * thread, which reads and clears it before it asks for the next flip */
    /* everything above this line is the scalar part a status thread may copy (offsetof(dstr_t, per)) */
    dstr_hist_t per[2][DSTR_NH]; /* since the last status flip */
    dstr_hist_t tot[DSTR_NH];    /* whole run */
    uint8_t stage[DSTR_STAGE];
    int8_t conv[DSTR_STAGE];     /* ABS8 -> lag-1 differences for the decoder */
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
    if (reap_ns - d->off_win_start >= 1000000000ull) { d->off_prev = d->off_cur; d->off_cur = o; d->off_win_start = reap_ns; }
    else if (o < d->off_cur) d->off_cur = o;
}

static void dstr_set_std(dstr_t *d, uint32_t is_pal)
{
    d->line_len = is_pal ? d->fs_hz / 15625u : (uint32_t)(((uint64_t)d->fs_hz * 1001u) / 15750000u);
}

static const uint32_t dstr_hist_unit[DSTR_NH] = { 10000u, 10000u, 16u, 256u, 1000u, 1000u, 1000u, 1000u, 1000u };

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

static void dstr_on_line(void *ctx, int row, int field, const uint8_t *luma, uint64_t sync_index, uint32_t flags)
{
    dstr_t *d = (dstr_t *)ctx;
    if (row < 0 || row >= (int)SDR_ROWS_H_MAX) { d->rows_bad++; return; }
    uint64_t t = DSTR_NOW_NS();
    sdr_rows_shm_t *s = d->shm;
    if (s) {
        uint8_t *dst = s->rows[row];
        for (uint32_t x = 0; x < SDR_ROWS_W; x++) dst[x] = luma[x];
        s->row_t_ns[row] = t;
        s->row_sync_index[row] = sync_index;
        uint32_t q = ++d->wseq;
        __atomic_store_n(&s->row_seq[row], q, __ATOMIC_RELEASE);
        s->field = (uint32_t)field;
        s->lines_total = (uint32_t)(d->lines + 1u);
        if (row >= 240 && s->h != 288u) s->h = 288u;
        __atomic_store_n(&s->write_seq, q, __ATOMIC_RELEASE);
        __atomic_thread_fence(__ATOMIC_SEQ_CST);   /* store write_seq before load waiters (no lost wake-up) */
        if (__atomic_load_n(&s->waiters, __ATOMIC_RELAXED)) DSTR_FUTEX_WAKE(&s->write_seq);
    }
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
    dstr_set_std(d, 0u);
    dstr_period_clear(d, 0u);
    dstr_period_clear(d, 1u);
    for (int k = 0; k < DSTR_NH; k++) dstr_hist_reset(&d->tot[k], dstr_hist_unit[k]);
    cvbs_stream_init(dec, fs_hz, dstr_on_line, d);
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
    d->cur_end = end;
    d->cur_reap_ns = reap_ns;
    DSTR_CLOCK_REBASE();
    uint64_t t0 = DSTR_NOW_NS();
    const int8_t *in = (const int8_t *)payload;
    if (a8) { dstr_abs8_to_diff(d->conv, payload, n, a8p); in = d->conv; }
    cvbs_stream_feed(d->dec, in, n, si);
    d->dec_ns += DSTR_NOW_NS() - t0;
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
} dstr_live_t;

static inline void dstr_live_take(dstr_live_t *v, const dstr_t *d, const cvbs_stream_stats_t *cs, uint64_t t)
{
    v->t = t; v->records = d->records; v->lane0 = d->rec_lane[0]; v->lane1 = d->rec_lane[1]; v->sw = d->lane_switches;
    v->lines = d->lines; v->fields = d->fields; v->dead = d->rec_dead; v->foreign = d->rec_foreign;
    v->pauses = dstr_pauses(d); v->samples = d->samples; v->next_index = d->next_index;
#ifdef DSTR_LOCKED_FIELDS
    v->lockf = DSTR_LOCKED_FIELDS(cs);
#else
    (void)cs; v->lockf = 0u;
#endif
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

#endif /* DAEMON_STREAM_H */
