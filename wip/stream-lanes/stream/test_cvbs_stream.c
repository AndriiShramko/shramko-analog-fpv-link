/*
 * test_cvbs_stream.c -- replay harness for cvbs_stream.c: feeds a .ph file in chunks, records every callback,
 * checks against ground truth (gen_ntsc_fm.py) or against cvbs_snap on the same capture, writes PGM fields,
 * prints stats, emission lag and speed.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane A, 2026-12-08).
 *
 * usage: test_cvbs_stream in.ph [--chunk N] [--truth in.ph.truth] [--pgm prefix] [--snap file.iq s|a|b]
 *                               [--bench R] [--pll a b] [--quiet]
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include "stream_ph.h"
#include "cvbs_stream.h"
#include "../cvbs_snap.h"

typedef struct { int row, field; uint64_t sync; uint32_t flags; int gray; } cbrec_t;

static cvbs_stream_t g_st;
static cvbs_snap_t g_snap;
static uint8_t g_iq[0x200000], g_rot[0x200000];
static cbrec_t *g_cb;
static size_t g_ncb, g_capcb;
static uint64_t g_hash = 1469598103934665603ull;
static uint8_t g_field[2][CVBS_STREAM_H_MAX * CVBS_STREAM_W];
static uint8_t g_rows[CVBS_STREAM_H_MAX * CVBS_STREAM_W];
static int g_rows_set[CVBS_STREAM_H_MAX];

static uint64_t clk_ns(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
}

static void fnv(const void *p, size_t n)
{
    const uint8_t *b = (const uint8_t *)p;
    for (size_t i = 0; i < n; i++) { g_hash ^= b[i]; g_hash *= 1099511628211ull; }
}

/* Gray-code pattern of gen_ntsc_fm.py: 9 blocks from 10.0 us, 52/12 us each; render starts 9.5 us, 52.6 us wide */
static int decode_gray(const uint8_t *l)
{
    int g = 0;
    for (int b = 0; b < 9; b++) {
        double t = 10.0 + (b + 0.5) * 52.0 / 12.0;
        int px = (int)((t - 9.5) / 52.6 * CVBS_STREAM_W), m = 0;
        for (int d = -4; d <= 4; d++) m += l[px + d];      /* 9-px mean: one click pixel cannot flip a bit */
        g = (g << 1) | (m > 87 * 9);
    }
    int v = g;
    for (int s = 1; s < 16; s <<= 1) v ^= v >> s;
    return v;
}

/* index attacks (round 2): g_off is added to every record's sample_index (free-running counter) and subtracted
   from every callback's sync_index, so an offset run must give the same hash; g_garb_rec gets index g_garb_idx
   (one corrupted header); records from g_jump_rec on get g_jump_amt added (a jump with no data lost) */
static uint64_t g_off, g_garb_idx;
static long g_garb_rec = -1, g_jump_rec = -1;
static int64_t g_jump_amt;
static uint64_t g_feed_max_ns, g_feed_calls;
static FILE *g_dump;

static void on_line(void *ctx, int row, int field, const uint8_t *luma, uint64_t sync_index, uint32_t flags)
{
    (void)ctx;
    sync_index -= g_off;
    if (g_dump) {
#ifdef CVS_HAS_BASE
        double e = (double)g_st.base + g_st.e_fit;
#else
        double e = g_st.e_fit;
#endif
        fprintf(g_dump, "%d %d %llu %u %.4f %.4f %.5f\n", row, field, (unsigned long long)sync_index, flags, e - (double)g_off,
                (double)g_st.thr, g_st.L);
    }
    if (g_ncb == g_capcb) { g_capcb = g_capcb ? 2 * g_capcb : 65536; g_cb = (cbrec_t *)realloc(g_cb, g_capcb * sizeof(cbrec_t)); }
    cbrec_t *c = &g_cb[g_ncb++];
    c->row = row; c->field = field; c->sync = sync_index; c->flags = flags; c->gray = decode_gray(luma);
    int32_t r = row, f = field;
    fnv(&r, 4); fnv(&f, 4); fnv(&sync_index, 8); fnv(&flags, 4); fnv(luma, CVBS_STREAM_W);
    if (row >= 0 && row < CVBS_STREAM_H_MAX && (field == 0 || field == 1)) {
        memcpy(&g_field[field][row * CVBS_STREAM_W], luma, CVBS_STREAM_W);
        if (!(flags & CVBS_LF_NOISY)) { memcpy(&g_rows[row * CVBS_STREAM_W], luma, CVBS_STREAM_W); g_rows_set[row] = 1; }
    }
}

typedef struct { const int8_t *p; uint64_t idx; uint32_t n; uint8_t flags; } rec_t;
static rec_t *g_rec;
static size_t g_nrec;
static uint64_t g_nsamp;

static int load_ph(const char *fn)
{
    FILE *f = fopen(fn, "rb");
    if (!f) { perror(fn); return -1; }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *buf = (uint8_t *)malloc((size_t)sz);
    if (fread(buf, 1, (size_t)sz, f) != (size_t)sz) { fclose(f); return -1; }
    fclose(f);
    size_t cap = 1024;
    g_rec = (rec_t *)malloc(cap * sizeof(rec_t));
    long o = 0;
    while (o + 32 <= sz) {
        ph_hdr_t h;
        memcpy(&h, buf + o, 32);
        if (h.magic != PH_MAGIC) { o++; continue; }   /* resync on magic */
        if (o + 32 + (long)h.n > sz) break;
        if (g_nrec == cap) { cap *= 2; g_rec = (rec_t *)realloc(g_rec, cap * sizeof(rec_t)); }
        g_rec[g_nrec].p = (const int8_t *)(buf + o + 32);
        g_rec[g_nrec].idx = h.sample_index;
        g_rec[g_nrec].n = h.n;
        g_rec[g_nrec].flags = h.flags;
        g_nrec++;
        g_nsamp += h.n;
        o += 32 + (long)h.n;
    }
    return 0;
}

static uint32_t g_fs = 15360000u;
static int g_vpre = 0;
static uint32_t g_vpre_off;
static void decode_all(uint32_t chunk, double pa, double pb)
{
    cvbs_stream_init(&g_st, g_fs, on_line, 0);
    if (g_vpre) { g_st.v_locked = 1; g_st.v_off = g_vpre_off; }   /* test only: V phase known from pass 1 */
    if (pa >= 0) { g_st.pll_a = pa; g_st.pll_b = pb; }
    g_feed_max_ns = g_feed_calls = 0;
    for (size_t r = 0; r < g_nrec; r++) {
        if (g_rec[r].flags & PH_HF_LANE_SWITCH) cvbs_stream_lane_switch(&g_st);
        uint64_t idx = g_rec[r].idx + g_off;
        if (g_jump_rec >= 0 && (long)r >= g_jump_rec) idx += (uint64_t)g_jump_amt;
        if ((long)r == g_garb_rec) idx = g_garb_idx;
        for (uint32_t o = 0; o < g_rec[r].n; o += chunk) {
            uint32_t m = g_rec[r].n - o < chunk ? g_rec[r].n - o : chunk;
            uint64_t a = clk_ns();
            cvbs_stream_feed(&g_st, g_rec[r].p + o, m, idx + o);
            uint64_t d = clk_ns() - a;
            if (d > g_feed_max_ns) g_feed_max_ns = d;
            g_feed_calls++;
        }
    }
}

static void write_pgm(const char *fn, const uint8_t *p, int w, int h)
{
    FILE *o = fopen(fn, "wb");
    if (!o) return;
    fprintf(o, "P5\n%d %d\n255\n", w, h);
    fwrite(p, 1, (size_t)w * (size_t)h, o);
    fclose(o);
}

/* ---- ground truth ---- */
typedef struct { double sp; int n, fabs, field, row, vdel, gap, got, ok; } truth_t;

static int cmp_sync(const void *a, const void *b)
{
    double x = ((const truth_t *)a)->sp, y = ((const truth_t *)b)->sp;
    return x < y ? -1 : x > y;
}

static void check_truth(const char *fn)
{
    FILE *f = fopen(fn, "r");
    if (!f) { perror(fn); return; }
    char line[512];
    double L = 976.0;
    size_t cap = 1 << 16, nt = 0;
    truth_t *t = (truth_t *)malloc(cap * sizeof(truth_t));
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#') { char *p = strstr(line, "L="); if (p) L = atof(p + 2); continue; }
        if (nt == cap) { cap *= 2; t = (truth_t *)realloc(t, cap * sizeof(truth_t)); }
        truth_t *x = &t[nt];
        if (sscanf(line, "%lf %d %d %d %d %d %d", &x->sp, &x->n, &x->fabs, &x->field, &x->row, &x->vdel, &x->gap) == 7) {
            x->got = x->ok = 0;
            nt++;
        }
    }
    fclose(f);
    qsort(t, nt, sizeof(truth_t), cmp_sync);
    /* segments (gen_ntsc_fm.py: field_abs + 1000000 after a middle noise): each one is judged from its own first
       matched callback, so a decoder that never re-locks shows every line of segment 1 as missing */
    enum { SEGM = 1000000, NSEG = 2 };
    size_t correct = 0, wrong = 0, misal = 0, misal_clean = 0, pix_bad = 0, pix_n = 0;
    size_t s_cb[NSEG] = {0}, s_wrong[NSEG] = {0};
    long first[NSEG] = {-1, -1};
    double seg_start[NSEG] = {-1, -1};
    for (size_t i = 0; i < nt; i++) { int sg = t[i].fabs / SEGM; if (sg < NSEG && seg_start[sg] < 0) seg_start[sg] = t[i].sp; }
    for (size_t c = 0; c < g_ncb; c++) {
        double s = (double)g_cb[c].sync;
        size_t lo = 0, hi = nt;
        while (hi - lo > 1) { size_t mid = (lo + hi) / 2; if (t[mid].sp <= s) lo = mid; else hi = mid; }
        size_t i = lo;
        if (i + 1 < nt && fabs(t[i + 1].sp - s) < fabs(t[i].sp - s)) i++;
        if (fabs(t[i].sp - s) > 3.0) { misal++; misal_clean += !(g_cb[c].flags & CVBS_LF_NOISY); continue; }
        int sg = t[i].fabs / SEGM;
        if (sg >= NSEG) sg = NSEG - 1;
        if (first[sg] < 0) first[sg] = (long)i;
        s_cb[sg]++;
        t[i].got = 1;
        if (t[i].row == g_cb[c].row && t[i].field == g_cb[c].field) { correct++; t[i].ok = 1; }
        else {
            if (wrong < 5) printf("  WRONG: sync %.1f truth n=%d f=%d row=%d  got f=%d row=%d flags=%x\n", t[i].sp, t[i].n,
                                  t[i].field, t[i].row, g_cb[c].field, g_cb[c].row, g_cb[c].flags);
            wrong++;
            s_wrong[sg]++;
        }
        if (!(g_cb[c].flags & CVBS_LF_NOISY)) { pix_n++; pix_bad += g_cb[c].gray != g_cb[c].field * 256 + g_cb[c].row; }
    }
    cvbs_stream_stats_t sst;
    cvbs_stream_get_stats(&g_st, &sst);
    double end = (double)(sst.samples - g_off);
    int fmax = -1;
    for (size_t i = 0; i < nt; i++) if (t[i].fabs % SEGM > fmax) fmax = t[i].fabs % SEGM;
    size_t nfa = (size_t)NSEG * ((size_t)fmax + 2);
    int *fbad = (int *)calloc(nfa, sizeof(int)), *fhas = (int *)calloc(nfa, sizeof(int)), *fvd = (int *)calloc(nfa, sizeof(int));
#define FIX(fa) ((size_t)((fa) / SEGM < NSEG ? (fa) / SEGM : NSEG - 1) * ((size_t)fmax + 2) + (size_t)((fa) % SEGM))
    size_t exp = 0, miss = 0, miss_gap = 0, fields = 0, fields_ok = 0, fields_vdel = 0, fields_vdel_ok = 0;
    size_t s_exp[NSEG] = {0}, s_miss[NSEG] = {0}, s_fields[NSEG] = {0}, s_fok[NSEG] = {0};
    for (size_t i = 0; i < nt; i++) {
        int sg = t[i].fabs / SEGM;
        if (sg >= NSEG) sg = NSEG - 1;
        int f0 = first[sg] >= 0 ? t[first[sg]].fabs : -1;   /* never locked in this segment: every line counts */
        if (t[i].fabs <= f0 || t[i].row < 0 || t[i].sp + L + 50 > end) continue;
        if (t[i].gap) { if (!t[i].got) miss_gap++; continue; }
        fhas[FIX(t[i].fabs)] = 1;    /* round 2: a field entirely inside a gap is not counted as a right field */
        exp++; s_exp[sg]++;
        if (!t[i].got) {
            miss++; s_miss[sg]++; fbad[FIX(t[i].fabs)] = 1;
            if (miss <= 5) printf("  MISSING: sync %.1f n=%d f=%d row=%d\n", t[i].sp, t[i].n, t[i].field, t[i].row);
        } else if (!t[i].ok) fbad[FIX(t[i].fabs)] = 1;
    }
    for (size_t i = 0; i < nt; i++) {
        if (t[i].got && !t[i].ok) fbad[FIX(t[i].fabs)] = 1;
        if (t[i].vdel) fvd[FIX(t[i].fabs)] = 1;
    }
    for (int sg = 0; sg < NSEG; sg++) {
        for (int k = 0; k <= fmax; k++) {
            size_t x = (size_t)sg * ((size_t)fmax + 2) + (size_t)k;
            if (!fhas[x]) continue;
            fields++; s_fields[sg]++;
            fields_ok += !fbad[x]; s_fok[sg] += !fbad[x];
            if (fvd[x]) { fields_vdel++; fields_vdel_ok += !fbad[x]; }
        }
    }
#undef FIX
    if (first[0] < 0 && first[1] < 0) printf("truth: no callback matched\n");
    else printf("truth: callbacks matched %zu (correct %zu, wrong %zu, misaligned %zu of them not NOISY %zu); first lock in field %d at n=%d\n",
                correct + wrong, correct, wrong, misal, misal_clean, first[0] >= 0 ? t[first[0]].fabs : -1, first[0] >= 0 ? t[first[0]].n : -1);
    printf("truth: after lock %zu fields, %zu with every line right (%.2f %%); V-deleted fields %zu, right %zu\n", fields,
           fields_ok, fields ? 100.0 * fields_ok / fields : 0.0, fields_vdel, fields_vdel_ok);
    printf("truth: active lines expected %zu, missing %zu (+%zu touching a gap, excused); pixel Gray code wrong %zu of %zu clean lines\n",
           exp, miss, miss_gap, pix_bad, pix_n);
    for (int sg = 0; sg < NSEG; sg++) {
        if (seg_start[sg] < 0) continue;
        double d = first[sg] >= 0 ? (t[first[sg]].sp - seg_start[sg]) / ((double)g_fs * 1e-3) : -1.0;
        printf("truth seg %d: video from sample %.0f, first placed line +%.2f ms%s; callbacks %zu wrong %zu; fields after it %zu, right %zu; "
               "lines expected %zu missing %zu\n", sg, seg_start[sg], d, first[sg] < 0 ? " (NEVER LOCKED)" : "", s_cb[sg], s_wrong[sg],
               s_fields[sg], s_fok[sg], s_exp[sg], s_miss[sg]);
    }
    free(t); free(fbad); free(fhas); free(fvd);
}

static void check_snap(const char *fn, char lane, const char *pgm)
{
    FILE *f = fopen(fn, "rb");
    if (!f) { perror(fn); return; }
    uint32_t nb = (uint32_t)fread(g_iq, 1, sizeof g_iq, f);
    fclose(f);
    memcpy(g_rot, g_iq, nb);
    uint32_t start = 0;
    int pair = lane != 's';
    uint32_t len = cvbs_snap_find_run(g_rot, nb, 0, pair, 0x28000u, 0xA0000u, &start);
    cvbs_snap_init(&g_snap);
    int lines = cvbs_snap_decode_i16(&g_snap, (const int16_t *)(g_rot + start), len / 8u, 4u, lane == 'b' ? 1u : 0u, 15360000u);
    int snap_rows = 0, mine_rows = 0, common = 0;
    double se = 0.0, worst = 1e9, bias = 0.0;
    static uint8_t diff[CVBS_STREAM_H_MAX * CVBS_STREAM_W];
    for (int r = 0; r < g_snap.out_h; r++) {
        int s = g_snap.row_seq[r] == g_snap.seq;
        snap_rows += s;
        mine_rows += g_rows_set[r];
        if (!s || !g_rows_set[r]) continue;
        common++;
        double rse = 0.0;
        for (int x = 0; x < CVBS_STREAM_W; x++) {
            int d = (int)g_rows[r * CVBS_STREAM_W + x] - (int)g_snap.luma[r * CVBS_STREAM_W + x];
            rse += (double)d * d;
            int v = 128 + 4 * d;
            diff[r * CVBS_STREAM_W + x] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
        }
        se += rse;
        for (int x = 0; x < CVBS_STREAM_W; x++) bias += (double)g_rows[r * CVBS_STREAM_W + x] - (double)g_snap.luma[r * CVBS_STREAM_W + x];
        double rp = rse > 0 ? 10.0 * log10(255.0 * 255.0 * CVBS_STREAM_W / rse) : 99.0;
        if (rp < worst) worst = rp;
    }
    double mse = common ? se / ((double)common * CVBS_STREAM_W) : 0.0;
    printf("snap: run %u steps, snap placed %d lines (rows written %d, rejected %u, vref=%d), stream placed %llu lines "
           "(clean rows %d); common rows %d, PSNR %.2f dB (worst row %.2f dB); mean bias %.2f; snap tip %.2f blank %.2f codes\n",
           len / 8u, lines, snap_rows, g_snap.lines_rejected, g_snap.vref, (unsigned long long)g_st.s_lines_out, mine_rows,
           common, mse > 0 ? 10.0 * log10(255.0 * 255.0 / mse) : 99.0, worst,
           common ? bias / ((double)common * CVBS_STREAM_W) : 0.0, g_snap.tip * 127.0 / 3.14159265, g_snap.blank * 127.0 / 3.14159265);
    if (pgm) {
        char b[512];
        snprintf(b, sizeof b, "%s_snap.pgm", pgm); write_pgm(b, g_snap.luma, CVBS_STREAM_W, g_snap.out_h);
        snprintf(b, sizeof b, "%s_mine.pgm", pgm); write_pgm(b, g_rows, CVBS_STREAM_W, g_snap.out_h);
        snprintf(b, sizeof b, "%s_diff.pgm", pgm); write_pgm(b, diff, CVBS_STREAM_W, g_snap.out_h);
    }
}

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "usage: %s in.ph [--chunk N] [--truth f] [--pgm prefix] [--snap f.iq s|a|b] [--bench R] [--pll a b]\n", argv[0]); return 1; }
    uint32_t chunk = PH_CHUNK_SAMPLES;
    const char *truth = 0, *pgm = 0, *snap = 0;
    char lane = 's';
    int bench = 0;
    double pa = -1, pb = 0;
    for (int i = 2; i < argc; i++) {
        if (!strcmp(argv[i], "--chunk") && i + 1 < argc) chunk = (uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i], "--truth") && i + 1 < argc) truth = argv[++i];
        else if (!strcmp(argv[i], "--pgm") && i + 1 < argc) pgm = argv[++i];
        else if (!strcmp(argv[i], "--snap") && i + 2 < argc) { snap = argv[++i]; lane = argv[++i][0]; }
        else if (!strcmp(argv[i], "--bench") && i + 1 < argc) bench = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--fs") && i + 1 < argc) g_fs = (uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i], "--vpreset")) g_vpre = 1;
        else if (!strcmp(argv[i], "--pll") && i + 2 < argc) { pa = atof(argv[++i]); pb = atof(argv[++i]); }
        else if (!strcmp(argv[i], "--offset") && i + 1 < argc) g_off = strtoull(argv[++i], 0, 0);
        else if (!strcmp(argv[i], "--garbage") && i + 2 < argc) { g_garb_rec = atol(argv[++i]); g_garb_idx = strtoull(argv[++i], 0, 0); }
        else if (!strcmp(argv[i], "--jump") && i + 2 < argc) { g_jump_rec = atol(argv[++i]); g_jump_amt = strtoll(argv[++i], 0, 0); }
        else if (!strcmp(argv[i], "--dump") && i + 1 < argc) g_dump = fopen(argv[++i], "w");
    }
    if (chunk == 0) chunk = 1;
    if (load_ph(argv[1])) return 1;
    if (g_vpre) {
        /* pass 1 finds the V phase of this run; pass 2 decodes with it preset, as a stream that saw the previous
           field's V would: lines before the V inside the run get placed too (for the comparison with cvbs_snap) */
        g_vpre = 0;
        decode_all(chunk, pa, pb);
        g_vpre = g_st.v_locked;
        g_vpre_off = g_st.v_off;
        printf("vpreset: pass 1 placed %llu lines, V %s (v_off %u)\n", (unsigned long long)g_st.s_lines_out,
               g_vpre ? "found" : "not found", g_vpre_off);
        g_ncb = 0; g_hash = 1469598103934665603ull; memset(g_rows_set, 0, sizeof g_rows_set);
    }
    uint64_t t0 = clk_ns();
    decode_all(chunk, pa, pb);
    uint64_t t1 = clk_ns();
    cvbs_stream_stats_t s;
    cvbs_stream_get_stats(&g_st, &s);
    size_t nfly = 0, ngap = 0, nnoisy = 0;
    for (size_t c = 0; c < g_ncb; c++) { nfly += !!(g_cb[c].flags & CVBS_LF_FLYWHEEL); ngap += !!(g_cb[c].flags & CVBS_LF_AFTER_GAP); nnoisy += !!(g_cb[c].flags & CVBS_LF_NOISY); }
    printf("%s: records %zu samples %llu chunk %u | lines out %llu fields %llu vsync seen %llu missed(flywheel) %llu "
           "gaps %llu noisy %llu | hlocks %llu vrelocks %llu vdrop %llu thr-redo %llu edge-miss %llu unplaced %llu | locked %u pal %u L=%.4f\n",
           argv[1], g_nrec, (unsigned long long)g_nsamp, chunk, (unsigned long long)s.lines_out, (unsigned long long)s.fields,
           (unsigned long long)s.vsync_seen, (unsigned long long)s.vsync_missed_flywheel, (unsigned long long)s.gaps,
           (unsigned long long)s.lines_noisy, (unsigned long long)g_st.s_hlocks, (unsigned long long)g_st.s_vrelocks,
           (unsigned long long)g_st.s_vdrop, (unsigned long long)g_st.s_thr_redo,
           (unsigned long long)g_st.s_edge_miss, (unsigned long long)g_st.s_unplaced, s.locked, s.is_pal, (double)s.line_samples);
    printf("CB n=%zu hash=%016llx flywheel %zu after_gap %zu noisy %zu\n", g_ncb, (unsigned long long)g_hash, nfly, ngap, nnoisy);
#ifdef CVS_HAS_BASE
    unsigned long long nrs = (unsigned long long)g_st.s_restarts;
#else
    unsigned long long nrs = 0;
#endif
    printf("feed: %llu calls, longest %.3f ms; restarts %llu\n", (unsigned long long)g_feed_calls, (double)g_feed_max_ns * 1e-6, nrs);
    if (g_dump) fclose(g_dump);
    if (g_st.lag_n)
        printf("lag (emission index - line end e+L), samples: min %lld mean %.1f max %lld (line = %.1f); decode %.2f ns/sample\n",
               (long long)g_st.lag_min, (double)g_st.lag_sum / (double)g_st.lag_n, (long long)g_st.lag_max, g_st.L,
               (double)(t1 - t0) / (double)g_nsamp);
    if (truth) check_truth(truth);
    if (snap) check_snap(snap, lane, pgm);
    if (pgm && !snap) {
        char b[512];
        snprintf(b, sizeof b, "%s_f0.pgm", pgm); write_pgm(b, g_field[0], CVBS_STREAM_W, g_st.out_h);
        snprintf(b, sizeof b, "%s_f1.pgm", pgm); write_pgm(b, g_field[1], CVBS_STREAM_W, g_st.out_h);
    }
    if (bench > 0) {
        uint64_t best = ~0ull;
        for (int r = 0; r < bench; r++) {
            g_ncb = 0;
            uint64_t a = clk_ns();
            decode_all(PH_CHUNK_SAMPLES, pa, pb);
            uint64_t b = clk_ns() - a;
            if (b < best) best = b;
        }
        g_ncb = 0;
        cvbs_stream_clock_ns = clk_ns;
        uint64_t a = clk_ns();
        decode_all(PH_CHUNK_SAMPLES, pa, pb);
        uint64_t tp = clk_ns() - a;
        cvbs_stream_clock_ns = 0;
        double ns = (double)g_nsamp;
        const uint64_t *p = g_st.prof_ns;
        printf("bench: best of %d %.2f ns/sample (%.1f x real time at 65.1 ns) | profiled run %.2f ns/sample: hot %.2f edge %.2f "
               "levels+V %.2f render+cb %.2f acq %.2f; per line %.0f ns\n",
               bench, (double)best / ns, 65.104 / ((double)best / ns), (double)tp / ns, p[0] / ns, p[1] / ns, p[2] / ns,
               p[3] / ns, p[4] / ns, g_st.s_lines ? (double)(p[1] + p[2] + p[3]) / (double)g_st.s_lines : 0.0);
    }
    return 0;
}
