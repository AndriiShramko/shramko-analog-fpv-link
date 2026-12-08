/*
 * daemon_test.c -- host test of stream/daemon_stream.h (lane D): record parser, gap and lane-switch handling,
 * shm writer protocol, the line-age clock model, and (round 2) the URB pass, latest wins, parser hardening,
 * the rows-file and field-parity contract and the per-line clock calibration.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane D, 2026-12-08).
 *
 * A mock decoder (below) replaces cvbs_stream.c: it checks every fed byte against the generator's pattern at its
 * sample index and emits one line per 976 samples, so the parser and the writer are tested without lane A's code.
 * A mock usbfs (mockdev) completes URBs from a generated record stream: always (a decoder slower than real time with
 * the queue always full) or at the 1 ms air rate of the records with a simulated decode cost (latency simulation).
 * Build: zig cc -target x86_64-windows-gnu -O2 -Istream stream/daemon_test.c -o daemon_test.exe
 * Exit code 0 = all checks passed. Against a round-1 daemon_stream.h the round-2 checks fail ("missing").
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

static uint64_t g_now;
static uint64_t g_wakes;
#define DSTR_NOW_NS()       (g_now)
#define DSTR_FUTEX_WAKE(w)  ((void)(w), g_wakes++)
#include "daemon_stream.h"

static int g_fail;
#define CHECK(c, ...) do { if (!(c)) { g_fail++; printf("  FAIL: " __VA_ARGS__); printf("\n"); } } while (0)

/* ---------------- mock usbfs (URB slots complete in submit order) ---------------- */
#define MU_SLOTS 16
static struct {
    uint32_t sz, nu, rec_n;          /* URB bytes, slots, samples per record */
    uint8_t *slot_buf[MU_SLOTS];
    int slot_busy[MU_SLOTS];
    uint32_t fifo[256], fh, ft;      /* submitted slots, oldest first */
    int infinite;                    /* 1 = a completed URB is always waiting */
    uint64_t t0;                     /* air time of sample 0 (simulation) */
    uint32_t cap;                    /* records the device side can hold (URB queue + M7 ring), simulation */
    int64_t err_at;                  /* reap number that completes with an error status */
    uint64_t reaps, rec_next, lost;
    uint8_t rec[32 + 65536];
    uint32_t rec_len, rec_off;
} U;

static uint8_t pat(uint64_t i) { return (uint8_t)((i * 2654435761u) >> 13); }

static void mock_make_record(uint64_t m)
{
    ph_hdr_t h; memset(&h, 0, sizeof(h));
    uint64_t si = m * U.rec_n;
    h.magic = PH_MAGIC; h.seq = (uint32_t)m; h.sample_index = si; h.n = U.rec_n; h.codes_per_pi = PH_CODES_PER_PI;
    memcpy(U.rec, &h, 32);
    for (uint32_t k = 0; k < U.rec_n; k++) U.rec[32 + k] = pat(si + k);
    U.rec_len = 32u + U.rec_n; U.rec_off = 0;
}

static int mock_reap(void *ctx, uint32_t *slot, uint8_t **buf, int32_t *got, int32_t *status)
{
    (void)ctx;
    if (U.fh == U.ft) return 1;                                    /* nothing in flight */
    if (U.rec_off >= U.rec_len) {                                  /* the next record */
        if (!U.infinite) {
            uint64_t avail = g_now > U.t0 ? (g_now - U.t0) / 1000000u : 0u;   /* 1 ms records fully on air */
            if (U.rec_next >= avail) return 1;
            if (avail - U.rec_next > U.cap) { U.lost += avail - U.cap - U.rec_next; U.rec_next = avail - U.cap; }
        }
        mock_make_record(U.rec_next++);
    }
    uint32_t s = U.fifo[U.fh++ % 256u], take = U.rec_len - U.rec_off;
    if (take > U.sz) take = U.sz;
    memcpy(U.slot_buf[s], U.rec + U.rec_off, take);
    U.rec_off += take;
    U.slot_busy[s] = 0;
    *slot = s; *buf = U.slot_buf[s]; *got = (int32_t)take; *status = 0;
    if ((int64_t)U.reaps == U.err_at) *status = -71;               /* EPROTO: this transfer's bytes are lost */
    U.reaps++;
    return 0;
}

static int mock_submit(void *ctx, uint32_t slot, uint8_t *buf)
{
    (void)ctx;
    U.slot_buf[slot] = buf; U.slot_busy[slot] = 1; U.fifo[U.ft++ % 256u] = slot;
    return 0;
}

static void mock_dev(uint32_t sz, uint32_t nu, int infinite)
{
    memset(&U, 0, sizeof(U));
    U.sz = sz; U.nu = nu; U.rec_n = 15360u; U.infinite = infinite; U.err_at = -1;
}

/* ---------------- mock decoder ---------------- */
#define MOCK_LINE 976u
static struct {
    cvbs_line_fn cb; void *ctx;
    uint64_t fed, mism, feeds, lane_sw, next_line;
    uint8_t luma[640];
    uint32_t row_last_line[288];
    int row_used[288];
} M;
static int g_mock_pal;
static int g_sim;                    /* latency simulation: decode costs time, age is measured at each feed */
static uint64_t g_dec_ps_per_sample, g_feed_age_max, g_inflight_reads, g_last_si;

void cvbs_stream_init(cvbs_stream_t *st, uint32_t fs_hz, cvbs_line_fn cb, void *ctx)
{
    (void)st; (void)fs_hz;
    memset(&M, 0, sizeof(M));
    M.cb = cb; M.ctx = ctx;
}
void cvbs_stream_feed(cvbs_stream_t *st, const int8_t *ph, uint32_t n, uint64_t si)
{
    (void)st;
    const uint8_t *p8 = (const uint8_t *)ph;
    for (uint32_t s = 0; s < U.nu && s < MU_SLOTS; s++)           /* reading a buffer the device may be writing */
        if (U.slot_busy[s] && U.slot_buf[s] && p8 >= U.slot_buf[s] && p8 < U.slot_buf[s] + U.sz) g_inflight_reads++;
    M.feeds++;
    g_last_si = si;
    for (uint32_t k = 0; k < n; k++) if ((uint8_t)ph[k] != pat(si + k)) M.mism++;
    M.fed += n;
    if (g_sim) {
        uint64_t air_end = U.t0 + ((si + n) * 1000000000ull) / 15360000u;
        uint64_t age = g_now > air_end ? g_now - air_end : 0u;
        if (age > g_feed_age_max) g_feed_age_max = age;
        g_now += (uint64_t)n * g_dec_ps_per_sample / 1000u;
    }
    uint64_t end = si + n;
    if (M.next_line * MOCK_LINE < si) M.next_line = (si + MOCK_LINE - 1u) / MOCK_LINE;  /* gap: skip lost lines */
    while ((M.next_line + 1u) * MOCK_LINE <= end) {
        uint64_t L = M.next_line++;
        int row = (int)(L % 240u), field = (int)((L / 262u) & 1u);
        for (int x = 0; x < 640; x++) M.luma[x] = (uint8_t)(L + (uint64_t)x);
        M.row_last_line[row] = (uint32_t)L; M.row_used[row] = 1;
        M.cb(M.ctx, row, field, M.luma, L * MOCK_LINE, 0u);
    }
}
void cvbs_stream_lane_switch(cvbs_stream_t *st) { (void)st; M.lane_sw++; }
void cvbs_stream_get_stats(const cvbs_stream_t *st, cvbs_stream_stats_t *o)
{
    (void)st; memset(o, 0, sizeof(*o)); o->is_pal = (uint32_t)g_mock_pal;
}

/* ---------------- stream generator ---------------- */
static uint8_t *g_bs;          /* byte stream */
static size_t g_bn, g_bcap;
static uint32_t g_rng = 12345u;
static uint32_t rnd(void) { g_rng = g_rng * 1664525u + 1013904223u; return g_rng >> 8; }
static void put(const void *p, size_t n)
{
    if (g_bn + n > g_bcap) { g_bcap = (g_bn + n) * 2u; g_bs = (uint8_t *)realloc(g_bs, g_bcap); }
    memcpy(g_bs + g_bn, p, n); g_bn += n;
}

typedef struct { uint64_t records, idx_gaps, gap_samples, seq_gaps, lane_sw, resyncs, samples; } expect_t;

static void gen(expect_t *e, int nrec, int garbage)
{
    g_bn = 0; memset(e, 0, sizeof(*e));
    uint64_t si = 1000u; uint32_t seq = 7u; uint8_t lane = 0;
    static uint8_t pay[65536];
    for (int r = 0; r < nrec; r++) {
        ph_hdr_t h; memset(&h, 0, sizeof(h));
        uint32_t n = (r % 5 == 0) ? 15360u : 1u + rnd() % 20000u;
        uint8_t fl = 0;
        if (r == 50 || r == 200 || r == 333) { uint64_t s = 15360u * (1u + (uint32_t)r % 50u); si += s; e->idx_gaps++; e->gap_samples += s; fl |= PH_HF_GAP; }
        if (r == 120 || r == 400) { lane ^= 1u; fl |= PH_HF_LANE_SWITCH; e->lane_sw++; }
        h.magic = PH_MAGIC; h.seq = seq; h.sample_index = si; h.n = n; h.lane = lane; h.flags = fl;
        h.codes_per_pi = PH_CODES_PER_PI; h.m7_cycles = 100000u + rnd() % 1000u; h.q_a = 1; h.q_b = 2;
        for (uint32_t k = 0; k < n; k++) pay[k] = pat(si + k);
        if (r == 260) {   /* this record is lost in transport: unflagged seq + index gap */
            e->seq_gaps++; e->idx_gaps++; e->gap_samples += n;
        } else {
            put(&h, sizeof(h)); put(pay, n);
            e->records++; e->samples += n;
        }
        si += n; seq++;
        if (garbage && r % 37 == 11 && r + 1 < nrec) {      /* junk between records */
            uint8_t junk[300]; uint32_t jn = 1u + rnd() % 299u;
            for (uint32_t k = 0; k < jn; k++) junk[k] = (uint8_t)rnd();
            if (r % 74 == 11 && jn >= 8u) {                    /* a fake header start that must be rejected */
                ph_hdr_t f; memset(&f, 0, sizeof(f)); f.magic = PH_MAGIC; f.n = 0x00ffffffu;
                memcpy(junk, &f, jn < 32u ? jn : 32u);
            }
            put(junk, jn); e->resyncs++;
        }
    }
}

static dstr_t g_d;
static cvbs_stream_t g_cs;
static sdr_rows_shm_t g_shm;

static void run_parse(const char *name, const expect_t *e, int mode)
{
    memset(&g_shm, 0, sizeof(g_shm));
    dstr_init(&g_d, 15360000u, &g_cs, &g_shm);
    g_d.wseq = dstr_shm_init(&g_shm, 42u);
    g_shm.waiters = 1u; g_wakes = 0;
    size_t pos = 0;
    while (pos < g_bn) {
        size_t f = mode == 0 ? 1u + rnd() % 70000u : mode == 1 ? 1u : 16384u;
        if (f > g_bn - pos) f = g_bn - pos;
        g_now += 1000u;
        dstr_push(&g_d, g_bs + pos, (uint32_t)f, g_now);
        pos += f;
    }
    printf("%-12s records %llu/%llu  mism %llu  idx_gaps %llu (exp %llu) gap_samples %llu (exp %llu)  seq_gaps %llu  "
           "lane_sw %llu/%llu  resyncs %llu (exp %llu) resync_bytes %llu bad_hdr %llu  lines %llu wseq %u wakes %llu\n",
           name, (unsigned long long)g_d.records, (unsigned long long)e->records, (unsigned long long)M.mism,
           (unsigned long long)g_d.idx_gaps, (unsigned long long)e->idx_gaps, (unsigned long long)g_d.gap_samples,
           (unsigned long long)e->gap_samples, (unsigned long long)g_d.seq_gaps, (unsigned long long)g_d.lane_switches,
           (unsigned long long)M.lane_sw, (unsigned long long)g_d.resyncs, (unsigned long long)e->resyncs,
           (unsigned long long)g_d.resync_bytes, (unsigned long long)g_d.bad_hdr, (unsigned long long)g_d.lines,
           g_shm.write_seq, (unsigned long long)g_wakes);
    CHECK(g_d.records == e->records, "%s records", name);
    CHECK(M.fed == e->samples && M.mism == 0, "%s payload fed %llu mism %llu", name, (unsigned long long)M.fed, (unsigned long long)M.mism);
    CHECK(g_d.idx_gaps == e->idx_gaps && g_d.gap_samples == e->gap_samples && g_d.idx_back == 0, "%s gaps", name);
    CHECK(g_d.seq_gaps == e->seq_gaps, "%s seq gaps", name);
    CHECK(g_d.lane_switches == e->lane_sw && M.lane_sw == e->lane_sw, "%s lane switches", name);
    CHECK(g_d.resyncs == e->resyncs && g_d.have == 0u, "%s resyncs / leftover %u", name, g_d.have);
    CHECK(g_shm.write_seq == g_d.lines && g_d.wseq == g_d.lines && g_wakes == g_d.lines, "%s write_seq", name);
    CHECK(g_shm.magic == SDR_ROWS_MAGIC && g_shm.lines_total == g_d.lines && g_shm.gaps_total == e->idx_gaps, "%s shm header", name);
    int bad_rows = 0;
    for (int r = 0; r < 240; r++) {
        if (!M.row_used[r]) continue;
        for (int x = 0; x < 640; x++) if (g_shm.rows[r][x] != (uint8_t)(M.row_last_line[r] + (uint32_t)x)) { bad_rows++; break; }
        if (g_shm.row_seq[r] == 0 || g_shm.row_seq[r] > g_shm.write_seq ||
            g_shm.row_sync_index[r] != (uint64_t)M.row_last_line[r] * MOCK_LINE) bad_rows++;
    }
    CHECK(bad_rows == 0, "%s %d bad shm rows", name, bad_rows);
}

/* timing model: records of 15360 samples, transport 300 us + 2 ms on every 10th record */
static void run_timing(void)
{
    memset(&g_shm, 0, sizeof(g_shm));
    dstr_init(&g_d, 15360000u, &g_cs, &g_shm);
    g_d.wseq = dstr_shm_init(&g_shm, 42u);
    uint64_t T0 = 5000000000ull;
    static uint8_t rec[32 + 15360];
    for (int r = 0; r < 3000; r++) {
        ph_hdr_t h; memset(&h, 0, sizeof(h));
        uint64_t si = (uint64_t)r * 15360u;
        h.magic = PH_MAGIC; h.seq = (uint32_t)r; h.sample_index = si; h.n = 15360u; h.codes_per_pi = PH_CODES_PER_PI;
        memcpy(rec, &h, 32);
        for (uint32_t k = 0; k < 15360u; k++) rec[32 + k] = pat(si + k);
        uint64_t reap = T0 + dstr_idx_ns(&g_d, si + 15360u) + 300000u + (r % 10 == 9 ? 2000000u : 0u);
        g_now = reap + 5000u;       /* the callback runs 5 us after the reap */
        dstr_push(&g_d, rec, sizeof(rec), reap);
    }
    dstr_hist_t *a = &g_d.tot[DSTR_H_AGE], *rl = &g_d.tot[DSTR_H_REC], *lg = &g_d.tot[DSTR_H_LAG];
    printf("timing      off-T0 %lld us  rec_lat p50 %llu p90 %llu p99 %llu us  age p50 %llu p95 %llu max %llu us  "
           "lag p50 %llu max %llu smp  lines %llu\n",
           (long long)(dstr_off(&g_d) - (int64_t)T0) / 1000, (unsigned long long)dstr_hist_pct(rl, 50) / 1000u,
           (unsigned long long)dstr_hist_pct(rl, 90) / 1000u, (unsigned long long)dstr_hist_pct(rl, 99) / 1000u,
           (unsigned long long)dstr_hist_pct(a, 50) / 1000u, (unsigned long long)dstr_hist_pct(a, 95) / 1000u,
           (unsigned long long)a->max / 1000u, (unsigned long long)dstr_hist_pct(lg, 50),
           (unsigned long long)lg->max, (unsigned long long)g_d.lines);
    CHECK(dstr_off(&g_d) - (int64_t)T0 == 300000, "off");
    CHECK(dstr_hist_pct(rl, 50) == 10000u && dstr_hist_pct(rl, 90) == 10000u && dstr_hist_pct(rl, 99) == 2010000u, "rec_lat");
    /* age = (rec_end - line_end)/fs + 5 us (+2 ms): uniform 0..1 ms, so p50 ~ 0.5 ms */
    CHECK(dstr_hist_pct(a, 50) >= 450000u && dstr_hist_pct(a, 50) <= 600000u, "age p50");
    CHECK(a->max <= 1000000u + 5000u + 2000000u + 1000u, "age max");
    CHECK(lg->max < 15360u, "lag max");
}

/* histogram tail: a 150 ms stall must show as 150 ms, not as the 40.96 ms edge of the linear bins */
static void run_hist(void)
{
    dstr_init(&g_d, 15360000u, &g_cs, 0);
    for (int i = 0; i < 900; i++) dstr_hist_add2(&g_d, DSTR_H_AGE, 500000u);
    for (int i = 0; i < 100; i++) dstr_hist_add2(&g_d, DSTR_H_AGE, 150000000u);
    dstr_hist_add2(&g_d, DSTR_H_AGE, 2000000000u);
    dstr_hist_t *h = &g_d.tot[DSTR_H_AGE];
    uint64_t p50 = dstr_hist_pct(h, 50), p95 = dstr_hist_pct(h, 95), p100 = dstr_hist_pct(h, 100);
    printf("hist tail   p50 %llu us  p95 %llu us  p100 %llu us  max %llu us\n", (unsigned long long)p50 / 1000u,
           (unsigned long long)p95 / 1000u, (unsigned long long)p100 / 1000u, (unsigned long long)h->max / 1000u);
    CHECK(p50 == 510000u, "hist p50 %llu", (unsigned long long)p50);
    CHECK(p95 >= 150000000u && p95 <= 150640000u, "hist p95 %llu (stall hidden by the histogram edge)", (unsigned long long)p95);
    CHECK(p100 == 2000000000u, "hist p100 %llu", (unsigned long long)p100);
}

/* ---- round 2, old API only (these run against a round-1 header too) ---- */

/* a well-formed header in garbage at a record boundary (seq and index fit nothing) must not swallow records */
static void run_plausible(void)
{
    g_bn = 0;
    static uint8_t pay[15360];
    for (int r = 0; r < 20; r++) {
        ph_hdr_t h; memset(&h, 0, sizeof(h));
        uint64_t si = 5000u + (uint64_t)r * 15360u;
        h.magic = PH_MAGIC; h.seq = 100u + (uint32_t)r; h.sample_index = si; h.n = 15360u; h.codes_per_pi = PH_CODES_PER_PI;
        for (uint32_t k = 0; k < 15360u; k++) pay[k] = pat(si + k);
        if (r == 10) {
            ph_hdr_t f; memset(&f, 0, sizeof(f));
            f.magic = PH_MAGIC; f.seq = 999999u; f.sample_index = 0xdeadbeef00ull; f.n = 20000u; f.codes_per_pi = PH_CODES_PER_PI;
            uint8_t junk[100];
            for (int k = 0; k < 100; k++) junk[k] = (uint8_t)(0x11 + k);
            put(&f, sizeof(f)); put(junk, sizeof(junk));
        }
        put(&h, sizeof(h)); put(pay, 15360u);
    }
    memset(&g_shm, 0, sizeof(g_shm));
    dstr_init(&g_d, 15360000u, &g_cs, &g_shm);
    g_d.wseq = dstr_shm_init(&g_shm, 42u);
    for (size_t pos = 0; pos < g_bn; pos += 16384u) {
        size_t f = g_bn - pos < 16384u ? g_bn - pos : 16384u;
        g_now += 1000u;
        dstr_push(&g_d, g_bs + pos, (uint32_t)f, g_now);
    }
    unsigned long long impl = 0;
#ifdef DSTR_API_V2
    impl = (unsigned long long)g_d.hdr_implausible;
#endif
    printf("plausible   records %llu/20  idx_gaps %llu  seq_gaps %llu  mism %llu  resyncs %llu  implausible %llu\n",
           (unsigned long long)g_d.records, (unsigned long long)g_d.idx_gaps, (unsigned long long)g_d.seq_gaps,
           (unsigned long long)M.mism, (unsigned long long)g_d.resyncs, impl);
    CHECK(g_d.records == 20u && g_d.idx_gaps == 0u && g_d.seq_gaps == 0u && M.mism == 0u,
          "fake header swallowed data: records %llu idx_gaps %llu", (unsigned long long)g_d.records, (unsigned long long)g_d.idx_gaps);
    CHECK(impl >= 1u, "implausible header not counted");
}

/* shm h must follow the standard both ways (PAL -> NTSC went back to 240 never in round 1); field parity as is */
static void run_shm_contract(void)
{
    static uint8_t luma[640];
    memset(&g_shm, 0, sizeof(g_shm));
    dstr_init(&g_d, 15360000u, &g_cs, &g_shm);
    g_d.wseq = dstr_shm_init(&g_shm, 42u);
    g_mock_pal = 1;
    for (int r = 0; r < 288; r++) dstr_on_line(&g_d, r, 0, luma, (uint64_t)r * 983u, 0u);
    uint32_t h_pal = g_shm.h, f0 = g_shm.field;
    g_mock_pal = 0;
    for (int r = 0; r < 240; r++) dstr_on_line(&g_d, r, 1, luma, 300000u + (uint64_t)r * 976u, 0u);
    uint32_t h_ntsc = g_shm.h, f1 = g_shm.field;
    printf("shm         h PAL %u -> NTSC %u  field0 -> %u  field1 -> %u  path %s\n", h_pal, h_ntsc, f0, f1, SDR_ROWS_PATH);
    CHECK(h_pal == 288u && h_ntsc == 240u, "shm h %u -> %u (expected 288 -> 240)", h_pal, h_ntsc);
    CHECK(f0 == SDR_FIELD_EVEN && f1 == SDR_FIELD_ODD, "field parity: decoder 0 -> %u, 1 -> %u", f0, f1);
    CHECK(strcmp(SDR_ROWS_PATH, "/tmp/odji_rows.shm") == 0, "SDR_ROWS_PATH %s is not the tmpfs path", SDR_ROWS_PATH);
}

#ifdef DSTR_API_V2
/* ---- round 2: URB pass ---- */
static uint8_t g_pool[2u * MU_SLOTS * 16384u];

static void urbq_setup(dstr_urbq_t *q, uint32_t nu, uint32_t sz, uint32_t drop_batch)
{
    memset(&g_shm, 0, sizeof(g_shm));
    dstr_init(&g_d, 15360000u, &g_cs, &g_shm);
    g_d.wseq = dstr_shm_init(&g_shm, 42u);
    dstr_urbq_init(q, nu, g_pool, sz);
    q->reap = mock_reap; q->submit = mock_submit; q->ctx = 0; q->drop_batch = drop_batch;
    for (uint32_t i = 0; i < nu; i++) dstr_urbq_arm(q, i);
}

/* decoder slower than real time: a completed URB is always waiting. Each pass must return after at most nu reaps,
 * honour the stop flag, and with latest wins decode only the newest record of a full batch. */
static void run_bound(void)
{
    dstr_urbq_t q;
    volatile uint32_t stop = 0;
    mock_dev(16384u, 8u, 1);
    g_inflight_reads = 0;
    urbq_setup(&q, 8u, 16384u, 0u);
    q.stop = &stop;
    int k1 = dstr_urbq_pass(&g_d, &q);
    uint64_t feeds1 = M.feeds, si1 = g_last_si;
    q.drop_batch = 3u;
    int k2 = dstr_urbq_pass(&g_d, &q);
    uint64_t feeds2 = M.feeds - feeds1, jump = g_last_si - si1;
    stop = 1u;
    int k3 = dstr_urbq_pass(&g_d, &q);
    printf("urb bound   pass1 reaped %d fed %llu  pass2 (drop_batch 3) reaped %d fed %llu dropped %llu jump %llu smp  "
           "stopped pass reaped %d  idx_gaps %llu  inflight %u free %u  in-flight reads %llu\n",
           k1, (unsigned long long)feeds1, k2, (unsigned long long)feeds2, (unsigned long long)g_d.drop_records,
           (unsigned long long)jump, k3, (unsigned long long)g_d.idx_gaps, q.inflight, q.nfree,
           (unsigned long long)g_inflight_reads);
    CHECK(k1 >= 1 && k1 <= 8 && feeds1 == (uint64_t)k1, "pass not bounded by nu: reaped %d", k1);
    CHECK(k2 == 8 && feeds2 == 1u && g_d.drop_records == 7u && jump == 8u * 15360u, "latest wins: fed %llu dropped %llu",
          (unsigned long long)feeds2, (unsigned long long)g_d.drop_records);
    CHECK(g_d.idx_gaps == 0u && g_d.seq_gaps == 0u, "dropped data counted as transport gaps");
    CHECK(k3 == 0, "stop flag ignored: reaped %d", k3);
    CHECK(q.inflight == 8u && q.nfree == 8u, "queue not refilled: inflight %u free %u", q.inflight, q.nfree);
    CHECK(g_inflight_reads == 0u, "decoder read %llu times from a buffer that was queued again", (unsigned long long)g_inflight_reads);
}

/* an error URB in the middle of a record split over two URBs: the staged half must be dropped, not completed */
static void run_urb_err(void)
{
    dstr_urbq_t q;
    mock_dev(8192u, 8u, 1);
    U.err_at = 5;                                     /* second half of record 2 */
    urbq_setup(&q, 8u, 8192u, 0u);
    for (int p = 0; p < 4; p++) dstr_urbq_pass(&g_d, &q);
    printf("urb error   records %llu/15  mism %llu  partial_dropped %llu  urb_err %llu  seq_gaps %llu\n",
           (unsigned long long)g_d.records, (unsigned long long)M.mism, (unsigned long long)g_d.partial_dropped,
           (unsigned long long)q.err, (unsigned long long)g_d.seq_gaps);
    CHECK(M.mism == 0u, "a corrupt record reached the decoder (%llu bad bytes)", (unsigned long long)M.mism);
    CHECK(g_d.records == 15u && g_d.partial_dropped == 1u && q.err == 1u, "error URB handling");
}

/* latency simulation: records on air every 1 ms, device side holds 8 URBs + a 16-record ring, 2 s */
static void run_sim(const char *name, uint32_t drop_batch, uint64_t ps_per_sample, uint64_t *age_max, uint64_t *drops,
                    uint64_t *lost)
{
    dstr_urbq_t q;
    mock_dev(16384u, 8u, 0);
    U.cap = 8u + 16u;
    g_now = 1000000000ull; U.t0 = g_now;
    g_inflight_reads = 0;
    urbq_setup(&q, 8u, 16384u, drop_batch);
    g_sim = 1; g_dec_ps_per_sample = ps_per_sample; g_feed_age_max = 0;
    uint64_t tend = U.t0 + 2000000000ull;
    while (g_now < tend) {
        int k = dstr_urbq_pass(&g_d, &q);
        if (k == 0) { g_now = U.t0 + ((g_now - U.t0) / 1000000u + 1u) * 1000000u; }   /* ppoll */
    }
    g_sim = 0;
    *age_max = g_feed_age_max; *drops = g_d.drop_records; *lost = U.lost;
    printf("sim %-8s decode %.2fx real time, drop_batch %u: fed age max %llu us  dropped %llu  lost in the device %llu  "
           "batch max %llu  span max %llu us  records %llu  mism %llu  in-flight reads %llu\n",
           name, (double)ps_per_sample / 65104.0, drop_batch, (unsigned long long)g_feed_age_max / 1000u,
           (unsigned long long)g_d.drop_records, (unsigned long long)U.lost, (unsigned long long)q.batch_max,
           (unsigned long long)(q.span_max * 1000000u / 15360000u), (unsigned long long)g_d.records,
           (unsigned long long)M.mism, (unsigned long long)g_inflight_reads);
    CHECK(M.mism == 0u && g_inflight_reads == 0u, "sim %s data", name);
}

static void run_latest_wins(void)
{
    uint64_t a_slow, d_slow, l_slow, a_off, d_off, l_off, a_fast, d_fast, l_fast;
    /* 65104 ps/sample = real time at 15.36 MS/s */
    run_sim("slow", 3u, 84600u, &a_slow, &d_slow, &l_slow);       /* 1.30x slower than real time */
    run_sim("slow-off", 0u, 84600u, &a_off, &d_off, &l_off);      /* same, latest wins off (round-1 behaviour) */
    run_sim("fast", 3u, 32600u, &a_fast, &d_fast, &l_fast);       /* 0.50x: normal operation */
    CHECK(a_slow <= 5000000u, "latest wins: age max %llu us with a slow decoder", (unsigned long long)a_slow / 1000u);
    CHECK(a_off > 20000000u, "scenario check: without latest wins the backlog should pass 20 ms (got %llu us)",
          (unsigned long long)a_off / 1000u);
    CHECK(d_fast == 0u && l_fast == 0u && a_fast <= 2000000u, "normal operation must not drop: dropped %llu lost %llu",
          (unsigned long long)d_fast, (unsigned long long)l_fast);
}

/* ---- round 2: per-line clock calibration ---- */
static uint64_t g_ct, g_cal_calls, g_cal_preempt_at, g_cal_hz = 24000000u;
static uint64_t cal_cnt(void) { g_ct += 300u; return g_ct * g_cal_hz / 1000000000u; }
static uint64_t cal_mono(void)
{
    g_ct += 300u;
    if (g_cal_calls++ == g_cal_preempt_at) g_ct += 50000u;        /* preempted for 50 us between the two reads */
    return g_ct;
}
static int cal_run(uint64_t hz, uint64_t preempt_at, uint64_t *err)
{
    dstr_cal_pt_t a, b;
    g_ct = 1000000000u; g_cal_calls = 0; g_cal_preempt_at = preempt_at; g_cal_hz = hz;
    dstr_cal_point(cal_cnt, cal_mono, &a);
    g_ct += 20000000u;                                              /* sleep_ms(20) */
    dstr_cal_point(cal_cnt, cal_mono, &b);
    return dstr_cal_ok(&a, &b, 24000000u, err);
}
static void run_clock_cal(void)
{
    uint64_t e0, e1, e2;
    int ok_clean = cal_run(24000000u, ~0ull, &e0);
    int ok_pre = cal_run(24000000u, 0u, &e1);                      /* first clock read of the first end point */
    int ok_bad = cal_run(24240000u, ~0ull, &e2);                   /* counter really 1 % off */
    printf("clock cal   clean ok %d err %llu ns  preempted 50 us ok %d err %llu ns  1%% wrong counter ok %d err %llu ns\n",
           ok_clean, (unsigned long long)e0, ok_pre, (unsigned long long)e1, ok_bad, (unsigned long long)e2);
    CHECK(ok_clean && ok_pre, "calibration failed on a good counter (preempted: %d, err %llu ns)", ok_pre, (unsigned long long)e1);
    CHECK(!ok_bad, "a counter 1 %% off passed the calibration");
    CHECK(dstr_shm_fs_ok(DSTR_TMPFS_MAGIC) && !dstr_shm_fs_ok(0xef53u), "tmpfs check");
}
#else
static void run_v2_missing(void)
{
    CHECK(0, "round-2 API missing: URB pass with a bound and latest wins, error-URB partial drop, clock calibration, tmpfs check");
}
#endif

int main(void)
{
    expect_t e;
    gen(&e, 500, 0);
    printf("clean stream: %zu bytes, %llu records\n", g_bn, (unsigned long long)e.records);
    run_parse("clean/rand", &e, 0);
    run_parse("clean/1B", &e, 1);
    gen(&e, 500, 1);
    printf("junk stream: %zu bytes, %llu records, %llu junk blocks\n", g_bn, (unsigned long long)e.records,
           (unsigned long long)e.resyncs);
    run_parse("junk/rand", &e, 0);
    run_parse("junk/1B", &e, 1);
    run_parse("junk/16K", &e, 2);
    run_timing();
    run_hist();
    run_plausible();
    run_shm_contract();
#ifdef DSTR_API_V2
    run_bound();
    run_urb_err();
    run_latest_wins();
    run_clock_cal();
#else
    run_v2_missing();
#endif
    printf(g_fail ? "DAEMON_TEST FAIL (%d)\n" : "DAEMON_TEST PASS\n", g_fail);
    return g_fail ? 1 : 0;
}
