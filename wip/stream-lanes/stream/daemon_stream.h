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
#define DSTR_NH         4
#define DSTR_PLAUS_BYTES (2u * DSTR_STAGE)   /* after this many resync bytes a header no longer has to fit seq/index */
#ifndef DSTR_MAX_URBS
#define DSTR_MAX_URBS   16u
#endif
#define DSTR_TMPFS_MAGIC 0x01021994ull
#define DSTR_RAMFS_MAGIC 0x858458f6ull
#define DSTR_API_V2     1                    /* round 2: latest wins, URB pass, plausibility, clock calibration */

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
    uint64_t resync_run;         /* bytes dropped since sync was lost */
    uint64_t hdr_implausible;    /* headers with a good format but a seq and sample_index that fit nothing */
    uint64_t partial_dropped;    /* staged partial records thrown away after an error URB */
    uint64_t h_changes;          /* shm h changed (PAL <-> NTSC) */
    int32_t  last_field, last_row;
    uint32_t wseq;
    uint32_t pcur;               /* per[pcur] is written by the decoder thread; the other one belongs to the status
                                  * thread, which reads and clears it before it asks for the next flip */
    /* everything above this line is the scalar part a status thread may copy (offsetof(dstr_t, per)) */
    dstr_hist_t per[2][DSTR_NH]; /* since the last status flip */
    dstr_hist_t tot[DSTR_NH];    /* whole run */
    uint8_t stage[DSTR_STAGE];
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

static const uint32_t dstr_hist_unit[DSTR_NH] = { 10000u, 10000u, 16u, 256u };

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
    dstr_set_std(d, 0u);
    dstr_period_clear(d, 0u);
    dstr_period_clear(d, 1u);
    for (int k = 0; k < DSTR_NH; k++) dstr_hist_reset(&d->tot[k], dstr_hist_unit[k]);
    cvbs_stream_init(dec, fs_hz, dstr_on_line, d);
}

/* ---- one complete record ---- */
static void dstr_record(dstr_t *d, const ph_hdr_t *h, const uint8_t *payload, uint64_t reap_ns)
{
    uint64_t si = h->sample_index + d->idx_add;
    uint32_t n = h->n, seq = h->seq + d->seq_add;
    uint8_t fl = h->flags;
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
    if (d->have_prev && ((fl & PH_HF_LANE_SWITCH) || h->lane != d->lane)) {
        d->lane_switches++;
        cvbs_stream_lane_switch(d->dec);
    }
    d->lane = h->lane; d->q_a = h->q_a; d->q_b = h->q_b;
    if (h->m7_cycles) { d->m7_last = h->m7_cycles; dstr_hist_add2(d, DSTR_H_M7, h->m7_cycles); }
    uint64_t end = si + n;
    d->next_index = end; d->last_seq = seq; d->have_prev = 1u;
    if (d->pace) d->pace(d, end, &reap_ns);
    dstr_off_update(d, reap_ns, end);
    int64_t ex = (int64_t)reap_ns - (dstr_off(d) + (int64_t)dstr_idx_ns(d, end));
    dstr_hist_add2(d, DSTR_H_REC, ex > 0 ? (uint64_t)ex : 0u);
    uint32_t skip = d->skip | d->skip_once;
    d->skip_once = 0u;
    if (skip) { d->drop_records++; d->drop_samples += n; return; }   /* latest wins: the decoder jumps over it */
    d->cur_end = end;
    d->cur_reap_ns = reap_ns;
    DSTR_CLOCK_REBASE();
    uint64_t t0 = DSTR_NOW_NS();
    cvbs_stream_feed(d->dec, (const int8_t *)payload, n, si);
    d->dec_ns += DSTR_NOW_NS() - t0;
}

static int dstr_hdr_ok(const ph_hdr_t *h)
{
    return h->magic == PH_MAGIC && h->n > 0u && h->n <= DSTR_STAGE - 32u && h->lane <= 2u &&
           h->codes_per_pi == PH_CODES_PER_PI;
}

/* A header in garbage can pass the format check and swallow up to 64 KiB (about 4 records). Once a stream is
 * running, accept a header only if its seq follows the last one or its sample_index is within 1 s of the expected
 * index. After DSTR_PLAUS_BYTES of resync (a restarted stream) any well-formed header is accepted again. */
static int dstr_hdr_accept(dstr_t *d, const ph_hdr_t *h)
{
    if (!dstr_hdr_ok(h)) return 0;
    if (!d->have_prev || d->resync_run >= DSTR_PLAUS_BYTES) return 1;
    uint32_t seq = h->seq + d->seq_add;
    uint64_t si = h->sample_index + d->idx_add, lo = d->next_index > d->fs_hz ? d->next_index - d->fs_hz : 0u;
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

static void dstr_push_inner(dstr_t *d, const uint8_t *p, uint32_t len, uint64_t t)
{
    static const uint8_t M[4] = { 0x50u, 0x48u, 0x53u, 0x31u };   /* PH_MAGIC little-endian, "PHS1" */
    while (len) {
        if (d->have == 0u) {
            uint32_t m = len < 4u ? len : 4u, k = 0;
            while (k < m && p[k] == M[k]) k++;
            if (k < m) {                                   /* not a record start: skip to the next 'P' */
                uint32_t j = 1u;
                while (j < len && p[j] != M[0]) j++;
                dstr_drop(d, j); p += j; len -= j;
                continue;
            }
            if (len < 32u) { dstr_cpy(d->stage, p, len); d->have = len; return; }
            const ph_hdr_t *h = (const ph_hdr_t *)p;
            if (!dstr_hdr_accept(d, h)) { d->bad_hdr++; dstr_drop(d, 1u); p++; len--; continue; }
            uint32_t rec = 32u + h->n;
            if (len >= rec) {                              /* whole record in this buffer: feed in place */
                d->lost_sync = 0u;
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
            if (d->have == rec) { d->lost_sync = 0u; d->have = 0u; dstr_record(d, h, d->stage + 32u, t); }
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
    uint32_t skip_n = (q->drop_batch && k >= q->drop_batch) ? k - 1u : 0u;
    uint64_t ni0 = d->next_index;
    int had = (int)d->have_prev;
    for (uint32_t j = 0; j < k; j++) {
        if (stt[j] != 0) { q->err++; dstr_drop_partial(d); }
        else if (got[j] > 0) {
            d->skip = j < skip_n;
            dstr_push(d, buf[j], (uint32_t)got[j], tr[j]);
            q->bytes += (uint64_t)got[j];
            q->t_data = tr[j];
        }
        q->freeb[q->nfree++] = buf[j];                     /* parsed: the buffer may be queued again */
        q->done++;
    }
    d->skip = 0u;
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
