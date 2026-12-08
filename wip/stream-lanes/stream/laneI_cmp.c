/*
 * laneI_cmp.c -- integration check: the rows a goggles run of s2_sdr_daemon --replay left in its shm file
 * against (1) a host decode of the same .ph with cvbs_stream.c, fed the way test_cvbs_stream feeds it,
 * (2) test_cvbs_stream's own field PGMs, (3) cvbs_snap on the source capture.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (integration lane I, 2026-12-08).
 *
 * usage: laneI_cmp in.ph rows.shm [--pgm out.pgm] [--tcs prefix] [--snap file.iq s|a|b]
 *   The daemon (stream/daemon_stream.h dstr_on_line) writes every callback with 0 <= row < 288 into rows[row],
 *   whatever its field or flags, so after the run rows[r] holds the luma of the LAST callback with row r.
 *   --tcs prefix: prefix_f0.pgm / prefix_f1.pgm written by "test_cvbs_stream in.ph --pgm prefix"; each shm row must
 *   equal the row of the field that wrote it last.
 *   The callback hash is the same FNV-1a test_cvbs_stream prints ("CB n=.. hash=.."), so the host decode here is
 *   shown to be the test_cvbs_stream decode.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "stream_ph.h"
#include "cvbs_stream.h"
#include "sdr_rows_shm.h"
#include "../cvbs_snap.h"

static cvbs_stream_t g_st;
static cvbs_snap_t g_snap;
static uint8_t g_iq[0x200000];
static uint64_t g_hash = 1469598103934665603ull;
static uint64_t g_ncb, g_nvalid;
static uint8_t g_last[SDR_ROWS_H_MAX][SDR_ROWS_W];
static uint64_t g_last_sync[SDR_ROWS_H_MAX];
static int g_last_field[SDR_ROWS_H_MAX], g_last_set[SDR_ROWS_H_MAX], g_last_noisy[SDR_ROWS_H_MAX];

static void fnv(const void *p, size_t n)
{
    const uint8_t *b = (const uint8_t *)p;
    for (size_t i = 0; i < n; i++) { g_hash ^= b[i]; g_hash *= 1099511628211ull; }
}

static void on_line(void *ctx, int row, int field, const uint8_t *luma, uint64_t sync_index, uint32_t flags)
{
    (void)ctx;
    g_ncb++;
    int32_t r = row, f = field;
    fnv(&r, 4); fnv(&f, 4); fnv(&sync_index, 8); fnv(&flags, 4); fnv(luma, CVBS_STREAM_W);
    if (row < 0 || row >= (int)SDR_ROWS_H_MAX) return;          /* the daemon counts these as rows_bad */
    g_nvalid++;
    memcpy(g_last[row], luma, SDR_ROWS_W);
    g_last_sync[row] = sync_index;
    g_last_field[row] = field;
    g_last_set[row] = 1;
    g_last_noisy[row] = !!(flags & CVBS_LF_NOISY);
}

static uint8_t *load(const char *fn, long *sz)
{
    FILE *f = fopen(fn, "rb");
    if (!f) { perror(fn); return 0; }
    fseek(f, 0, SEEK_END);
    *sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *b = (uint8_t *)malloc((size_t)*sz + 1);
    if (fread(b, 1, (size_t)*sz, f) != (size_t)*sz) { fclose(f); free(b); return 0; }
    fclose(f);
    return b;
}

static uint8_t *read_pgm(const char *fn, int *w, int *h)
{
    long sz;
    uint8_t *b = load(fn, &sz);
    if (!b) return 0;
    int mx, off = 0;
    if (sscanf((const char *)b, "P5 %d %d %d%n", w, h, &mx, &off) != 3) { free(b); return 0; }
    off++;                                                       /* one whitespace byte after maxval */
    if (off + (long)*w * *h > sz) { free(b); return 0; }
    return b + off;
}

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: %s in.ph rows.shm [--pgm out.pgm] [--tcs prefix] [--snap f.iq s|a|b]\n", argv[0]); return 2; }
    const char *pgm = 0, *tcs = 0, *snap = 0;
    char lane = 's';
    for (int i = 3; i < argc; i++) {
        if (!strcmp(argv[i], "--pgm") && i + 1 < argc) pgm = argv[++i];
        else if (!strcmp(argv[i], "--tcs") && i + 1 < argc) tcs = argv[++i];
        else if (!strcmp(argv[i], "--snap") && i + 2 < argc) { snap = argv[++i]; lane = argv[++i][0]; }
    }
    /* 1. host decode, fed like test_cvbs_stream (records in order, lane switch first, 15360-sample chunks) */
    long sz;
    uint8_t *ph = load(argv[1], &sz);
    if (!ph) return 2;
    cvbs_stream_init(&g_st, 15360000u, on_line, 0);
    long o = 0;
    uint64_t nrec = 0;
    while (o + 32 <= sz) {
        ph_hdr_t h;
        memcpy(&h, ph + o, 32);
        if (h.magic != PH_MAGIC) { o++; continue; }
        if (o + 32 + (long)h.n > sz) break;
        if (h.flags & PH_HF_LANE_SWITCH) cvbs_stream_lane_switch(&g_st);
        for (uint32_t k = 0; k < h.n; k += PH_CHUNK_SAMPLES) {
            uint32_t m = h.n - k < PH_CHUNK_SAMPLES ? h.n - k : PH_CHUNK_SAMPLES;
            cvbs_stream_feed(&g_st, (const int8_t *)(ph + o + 32 + k), m, h.sample_index + k);
        }
        nrec++;
        o += 32 + (long)h.n;
    }
    int host_rows = 0;
    for (int r = 0; r < (int)SDR_ROWS_H_MAX; r++) host_rows += g_last_set[r];
    printf("host: records %llu callbacks %llu (rows in range %llu) hash=%016llx out_h %d rows set %d\n",
           (unsigned long long)nrec, (unsigned long long)g_ncb, (unsigned long long)g_nvalid,
           (unsigned long long)g_hash, (int)g_st.out_h, host_rows);

    /* 2. the shm file from the goggles */
    long ssz;
    uint8_t *sb = load(argv[2], &ssz);
    if (!sb) return 2;
    if (ssz < (long)sizeof(sdr_rows_shm_t)) { printf("shm: file too short (%ld < %zu)\n", ssz, sizeof(sdr_rows_shm_t)); return 1; }
    const sdr_rows_shm_t *s = (const sdr_rows_shm_t *)sb;
    int shm_rows = 0, both = 0, only_shm = 0, only_host = 0, luma_bad = 0, sync_bad = 0;
    long px_bad = 0;
    for (int r = 0; r < (int)SDR_ROWS_H_MAX; r++) {
        int ss = s->row_seq[r] != 0;
        shm_rows += ss;
        if (ss && !g_last_set[r]) { only_shm++; continue; }
        if (!ss && g_last_set[r]) { only_host++; continue; }
        if (!ss) continue;
        both++;
        if (memcmp((const void *)s->rows[r], g_last[r], SDR_ROWS_W)) {
            luma_bad++;
            for (int x = 0; x < (int)SDR_ROWS_W; x++) px_bad += s->rows[r][x] != g_last[r][x];
        }
        if (s->row_sync_index[r] != g_last_sync[r]) sync_bad++;
    }
    int exact = s->magic == SDR_ROWS_MAGIC && only_shm == 0 && only_host == 0 && luma_bad == 0 && sync_bad == 0 &&
                (uint64_t)s->lines_total == (g_nvalid & 0xffffffffu);
    printf("shm: magic %s h %u write_seq %u lines_total %u fields_total %u gaps_total %u | rows set %d\n",
           s->magic == SDR_ROWS_MAGIC ? "ok" : "BAD", s->h, s->write_seq, s->lines_total, s->fields_total,
           s->gaps_total, shm_rows);
    printf("EXACT vs host decode: %s | rows in both %d, only shm %d, only host %d, luma rows differing %d (%ld px), "
           "sync_index differing %d, lines_total %u vs host %llu\n", exact ? "MATCH" : "MISMATCH", both, only_shm,
           only_host, luma_bad, px_bad, sync_bad, s->lines_total, (unsigned long long)g_nvalid);

    int H = s->h ? (int)s->h : 240;
    if (pgm) {
        FILE *f = fopen(pgm, "wb");
        if (f) { fprintf(f, "P5\n%d %d\n255\n", (int)SDR_ROWS_W, H); fwrite((const void *)s->rows, 1, (size_t)H * SDR_ROWS_W, f); fclose(f); }
    }
    /* 3. against test_cvbs_stream's field PGMs */
    if (tcs) {
        char fn[512];
        int w0, h0, w1, h1;
        snprintf(fn, sizeof fn, "%s_f0.pgm", tcs);
        uint8_t *f0 = read_pgm(fn, &w0, &h0);
        snprintf(fn, sizeof fn, "%s_f1.pgm", tcs);
        uint8_t *f1 = read_pgm(fn, &w1, &h1);
        if (!f0 || !f1 || w0 != (int)SDR_ROWS_W || w1 != (int)SDR_ROWS_W) { printf("tcs: cannot read %s_f0/f1.pgm\n", tcs); }
        else {
            int ok = 0, bad = 0, outside = 0;
            for (int r = 0; r < (int)SDR_ROWS_H_MAX; r++) {
                if (!s->row_seq[r]) continue;
                int hh = g_last_field[r] ? h1 : h0;
                if (r >= hh || !g_last_set[r]) { outside++; continue; }
                const uint8_t *t = (g_last_field[r] ? f1 : f0) + (size_t)r * SDR_ROWS_W;
                if (memcmp((const void *)s->rows[r], t, SDR_ROWS_W)) bad++; else ok++;
            }
            printf("EXACT vs test_cvbs_stream PGMs (%s_f0/f1, %dx%d): %s | rows equal %d, differing %d, not comparable %d\n",
                   tcs, w0, h0, (bad == 0 && outside == 0 && ok > 0) ? "MATCH" : "MISMATCH", ok, bad, outside);
        }
    }
    /* 4. against cvbs_snap on the source capture (rows written by both) */
    if (snap) {
        FILE *f = fopen(snap, "rb");
        if (!f) { perror(snap); return 2; }
        uint32_t nb = (uint32_t)fread(g_iq, 1, sizeof g_iq, f);
        fclose(f);
        uint32_t start = 0;
        int pair = lane != 's';
        uint32_t len = cvbs_snap_find_run(g_iq, nb, 0, pair, 0x28000u, 0xA0000u, &start);
        cvbs_snap_init(&g_snap);
        int lines = cvbs_snap_decode_i16(&g_snap, (const int16_t *)(g_iq + start), len / 8u, 4u, lane == 'b' ? 1u : 0u, 15360000u);
        for (int pass = 0; pass < 2; pass++) {               /* pass 0: every shm row; pass 1: rows not NOISY */
            int snap_rows = 0, common = 0;
            double se = 0.0, worst = 1e9;
            for (int r = 0; r < g_snap.out_h && r < (int)SDR_ROWS_H_MAX; r++) {
                int sr = g_snap.row_seq[r] == g_snap.seq;
                snap_rows += sr;
                if (!sr || !s->row_seq[r] || (pass && g_last_noisy[r])) continue;
                common++;
                double rse = 0.0;
                for (int x = 0; x < (int)SDR_ROWS_W; x++) {
                    int d = (int)s->rows[r][x] - (int)g_snap.luma[r * SDR_ROWS_W + x];
                    rse += (double)d * d;
                }
                se += rse;
                double rp = rse > 0 ? 10.0 * log10(255.0 * 255.0 * SDR_ROWS_W / rse) : 99.0;
                if (rp < worst) worst = rp;
            }
            double mse = common ? se / ((double)common * SDR_ROWS_W) : 0.0;
            printf("snap(%s): run %u steps, snap placed %d lines (rows %d, rejected %u), shm rows %d; common rows %d, "
                   "PSNR %.2f dB (worst row %.2f dB)\n", pass ? "clean rows" : "all rows", len / 8u, lines, snap_rows,
                   g_snap.lines_rejected, shm_rows, common, common ? (mse > 0 ? 10.0 * log10(255.0 * 255.0 / mse) : 99.0) : 0.0,
                   common ? worst : 0.0);
        }
    }
    return exact ? 0 : 1;
}
