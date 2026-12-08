/*
 * test_plane_host.c -- host test of plane_core.h (row geometry, shm row copy, moving bar). No HAL, no device.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 * Every destination byte is checked against an independent reference; stride padding must stay untouched.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "plane_core.h"

#ifdef PC_FIELDS
#define APPLY(g, m, ft, ap, luma, line, nw) pc_apply_shm(g, m, ft, ap, luma, line, nw)
#else   /* plane_core.h before round 2 (negative control): no field tracker, every row drawn as field 0 */
typedef struct { uint8_t fld[SDR_ROWS_H_MAX]; uint32_t deferred, resync; } pc_fields_t;
static void pc_fields_init(pc_fields_t *ft) { memset(ft, 0, sizeof *ft); }
static int pc_fields_update(pc_fields_t *ft, const sdr_rows_shm_t *m, int h) { (void)ft; (void)m; (void)h; return 0; }
static void pc_span(const pc_geom_t *g, int r, int f, int *a, int *b) { (void)f; *a = g->r0[r]; *b = g->r0[r + 1]; }
#define APPLY(g, m, ft, ap, luma, line, nw) pc_apply_shm(g, m, ap, luma, line, nw)
#endif

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL "); } else printf("ok   "); printf(__VA_ARGS__); printf("\n"); } while (0)

/* reference: dst row y shows src row floor(y*S/D); column x = linear interp at (x+0.5)*W/Dw-0.5, clamped */
static int ref_px(const uint8_t *src, int sw, int dw, int x) {
    double p = (x + 0.5) * sw / dw - 0.5;
    if (p < 0) p = 0;
    if (p > sw - 1) p = sw - 1;
    int i = (int)p;
    if (i >= sw - 1) return src[sw - 1];
    double w = p - i;
    return (int)(src[i] * (1 - w) + src[i + 1] * w + 0.5);
}

static int check_frame(const pc_geom_t *g, const sdr_rows_shm_t *m, const uint8_t *luma, int *maxerr) {
    int bad = 0;
    *maxerr = 0;
    for (int y = 0; y < g->dst_h; y++) {
        int r = (int)((long)y * g->src_h / g->dst_h);
        const uint8_t *d = luma + (size_t)y * g->stride;
        for (int x = 0; x < g->dst_w; x++) {
            int e = abs(d[x] - ref_px((const uint8_t *)m->rows[r], g->src_w, g->dst_w, x));
            if (e > *maxerr) *maxerr = e;
            if (e > 1) bad++;
        }
        for (int x = g->dst_w; x < g->stride; x++) if (d[x] != 0xEE) bad++;
    }
    return bad;
}

static int run_geom(int src_h, int dst_w, int dst_h) {
    static pc_geom_t g;
    static uint8_t line[PC_MAX_DST_W];
    int stride = (dst_w + 255) & ~255;
    int f0 = fails;
    CHECK(pc_geom_init(&g, 640, src_h, dst_w, dst_h, stride) == 0, "geom 640x%d -> %dx%d stride %d", src_h, dst_w, dst_h, stride);
    int cover = 0, ok_rows = 1;
    for (int r = 0; r < src_h; r++) {
        cover += g.r0[r + 1] - g.r0[r];
        for (int y = g.r0[r]; y < g.r0[r + 1]; y++) if ((long)y * src_h / dst_h != r) ok_rows = 0;
    }
    CHECK(cover == dst_h && g.r0[0] == 0 && g.r0[src_h] == dst_h && ok_rows, "every dst row owned by exactly floor(y*S/D)");

    sdr_rows_shm_t *m = calloc(1, sizeof *m);
    uint8_t *luma = malloc((size_t)stride * dst_h);
    memset(luma, 0xEE, (size_t)stride * dst_h);
    uint32_t applied[SDR_ROWS_H_MAX] = { 0 };
    srand(7);
    for (int r = 0; r < src_h; r++) {
        for (int x = 0; x < 640; x++) m->rows[r][x] = (uint8_t)((r & 1) ? rand() : (x * 255 / 639 + r) & 255);
        m->row_seq[r] = 1 + r; m->row_t_ns[r] = 1000 + r;
    }
    uint64_t newest = 0;
    int n = APPLY(&g, m, NULL, applied, luma, line, &newest);
    int maxerr, bad = check_frame(&g, m, luma, &maxerr);
    CHECK(n == src_h && newest == (uint64_t)(1000 + src_h - 1), "first pass copies all %d rows (n=%d), newest t ok", src_h, n);
    CHECK(bad == 0, "frame == reference (max abs err %d, bad px %d), stride padding untouched", maxerr, bad);

    /* nothing changed -> nothing written (poison the frame and check it stays poisoned) */
    memset(luma, 0x55, (size_t)stride * dst_h);
    n = APPLY(&g, m, NULL, applied, luma, line, NULL);
    int touched = 0;
    for (size_t i = 0; i < (size_t)stride * dst_h; i++) touched += luma[i] != 0x55;
    CHECK(n == 0 && touched == 0, "unchanged seqs: 0 rows copied, 0 bytes written (n=%d, touched=%d)", n, touched);

    /* change 5 rows -> exactly their dst rows are rewritten */
    int rows[5] = { 0, 1, src_h / 2, src_h - 2, src_h - 1 };
    for (int k = 0; k < 5; k++) { memset(m->rows[rows[k]], 200 + k, 640); m->row_seq[rows[k]] += 1000; }
    n = APPLY(&g, m, NULL, applied, luma, line, NULL);
    int wrong = 0;
    for (int y = 0; y < dst_h; y++) {
        int r = (int)((long)y * src_h / dst_h), chg = -1;
        for (int k = 0; k < 5; k++) if (rows[k] == r) chg = k;
        const uint8_t *d = luma + (size_t)y * stride;
        for (int x = 0; x < stride; x++) {
            int want = (chg >= 0 && x < dst_w) ? 200 + chg : 0x55;
            if (d[x] != want) wrong++;
        }
    }
    CHECK(n == 5 && wrong == 0, "5 changed rows: n=%d, wrong bytes %d", n, wrong);
    free(m); free(luma);
    return fails == f0;
}

static int run_bar(void) {
    static pc_geom_t g;
    static uint8_t line[PC_MAX_DST_W];
    int dw = 1440, dh = 1080, stride = 1536, bw = 48;
    pc_geom_init(&g, 640, 240, dw, dh, stride);
    uint8_t *luma = malloc((size_t)stride * dh), *ref = malloc((size_t)stride * dh);
    memset(luma, 0xEE, (size_t)stride * dh);
    pc_pattern_full(&g, luma, line);
    int ramp_ok = luma[0] == PC_BLACK && luma[dw - 1] == PC_BAR && luma[(size_t)g.top * stride] == PC_BG &&
                  luma[(size_t)g.top * stride + dw] == 0xEE;
    CHECK(ramp_ok, "pattern: ramp 16..235 above row %d, background below, padding untouched", g.top);
    int xs[] = { 100, 130, 120, 1300, 1392, 0 }, prev = -1, bad = 0;
    for (int k = 0; k < 6; k++) {
        memcpy(ref, luma, (size_t)stride * dh);
        pc_bar_move(&g, luma, prev, xs[k], bw, line);
        for (int y = 0; y < dh; y++)
            for (int x = 0; x < stride; x++) {
                int want = ref[(size_t)y * stride + x];
                if (y >= g.top && x < dw) want = (x >= xs[k] && x < xs[k] + bw) ? PC_BAR : PC_BG;
                if (luma[(size_t)y * stride + x] != want) bad++;
            }
        prev = xs[k];
    }
    CHECK(bad == 0, "bar moves (6 positions incl. wrap and both edges): %d wrong bytes", bad);
    int x0 = pc_bar_x(&g, 0, 960, bw), x1 = pc_bar_x(&g, 500000, 960, bw), x2 = pc_bar_x(&g, 2000000, 960, bw);
    CHECK(x0 == 0 && x1 == 480 && x2 == (1920 % (dw - bw)), "bar position 0 / 0.5 s / 2 s -> %d %d %d", x0, x1, x2);
    free(luma); free(ref);
    return 1;
}

/* ---- field placement. A synthetic shm written in the daemon's writer order (stream/daemon_stream.h dstr_on_line:
 * rows, row_t_ns, row_seq = ++seq, field, write_seq). Every row is one constant value, so the scaled line is exact. */
typedef struct { sdr_rows_shm_t *m; uint32_t seq, sq[SDR_ROWS_H_MAX]; int fld[SDR_ROWS_H_MAX]; uint8_t v[SDR_ROWS_H_MAX]; } syn_t;
static void syn_row(syn_t *s, int r, int f, int gen, int publish) {
    uint8_t v = (uint8_t)(2 + (2 * r + f + 37 * gen) % 251);
    memset((void *)s->m->rows[r], v, SDR_ROWS_W);
    s->m->row_t_ns[r] = 1000u + s->seq;
    uint32_t q = ++s->seq;
    __atomic_store_n(&s->m->row_seq[r], q, __ATOMIC_RELEASE);
    s->m->field = (uint32_t)f;
    if (publish) __atomic_store_n(&s->m->write_seq, q, __ATOMIC_RELEASE);
    s->fld[r] = f; s->sq[r] = q; s->v[r] = v;
}
/* independent reference: frame line l = 2r + field; row covers dst rows ceil(l*D/2h) .. ceil((l+2)*D/2h)-1; where
 * two rows cover a dst row the newer one shows. -1: no current row covers y (not checked). */
static int ref_field_px(const syn_t *s, int h, int D, int y) {
    int best = -1;
    uint32_t bs = 0;
    for (int r = 0; r < h; r++) {
        if (!s->sq[r]) continue;
        long l = 2 * r + s->fld[r], a = (l * D + 2 * h - 1) / (2 * h), b = ((l + 2) * D + 2 * h - 1) / (2 * h);
        if (b > D) b = D;
        if (y >= a && y < b && s->sq[r] > bs) { bs = s->sq[r]; best = s->v[r]; }
    }
    return best;
}
static int bad_field_rows(const syn_t *s, int h, int W, int D, int stride, const uint8_t *luma) {
    int bad = 0;
    for (int y = 0; y < D; y++) {
        int want = ref_field_px(s, h, D, y);
        if (want < 0) continue;
        for (int x = 0; x < W; x++) if (luma[(size_t)y * stride + x] != want) { bad++; break; }
    }
    return bad;
}
typedef struct { pc_fields_t ft; uint32_t applied[SDR_ROWS_H_MAX]; uint8_t *luma; } rdr_t;
static int rd_pass(rdr_t *R, const pc_geom_t *g, const sdr_rows_shm_t *m, uint8_t *line) {
    int c = pc_fields_update(&R->ft, m, g->src_h);
    APPLY(g, m, &R->ft, R->applied, R->luma, line, NULL);
    return c;
}
static int cls_wrong(const rdr_t *R, const syn_t *s, int h) {
    int w = 0;
    for (int r = 0; r < h; r++) if (s->sq[r] && R->ft.fld[r] != s->fld[r]) w++;
    return w;
}

static void run_fields(int h, int W, int D) {
    static pc_geom_t g;
    static uint8_t line[PC_MAX_DST_W];
    static rdr_t X, Y;                          /* X: pass after every row (front mode); Y: rare passes */
    int stride = (W + 255) & ~255, bx, by;
    pc_geom_init(&g, 640, h, W, D, stride);
    syn_t s;
    memset(&s, 0, sizeof s);
    s.m = calloc(1, sizeof *s.m);
    rdr_t *rs[2] = { &X, &Y };
    for (int k = 0; k < 2; k++) {
        memset(rs[k]->applied, 0, sizeof rs[k]->applied);
        pc_fields_init(&rs[k]->ft);
        rs[k]->luma = malloc((size_t)stride * D);
        memset(rs[k]->luma, 0xEE, (size_t)stride * D);
    }
    const int split = h - 40, half = h / 2, tail = h - 10;
    /* 1. field 0 alone */
    for (int r = 0; r < h; r++) { syn_row(&s, r, 0, 0, 1); rd_pass(&X, &g, s.m, line); }
    rd_pass(&Y, &g, s.m, line);
    int a0, b0, a1, b1;
    pc_span(&g, 10, 0, &a0, &b0);
    bx = bad_field_rows(&s, h, W, D, stride, X.luma); by = bad_field_rows(&s, h, W, D, stride, Y.luma);
    CHECK(bx == 0 && by == 0 && X.luma[(size_t)a0 * stride] == s.v[10] && (D != 1080 || h != 240 || (a0 == 45 && b0 == 50)),
          "h=%d %dx%d field 0: row 10 -> dst rows %d..%d; wrong dst rows X %d Y %d", h, W, D, a0, b0 - 1, bx, by);
    /* 2. field 1: rows one frame line lower */
    for (int r = 0; r < h; r++) { syn_row(&s, r, 1, 0, 1); rd_pass(&X, &g, s.m, line); }
    pc_span(&g, 10, 1, &a1, &b1);
    bx = bad_field_rows(&s, h, W, D, stride, X.luma);
    int at = 0;
    for (int y = a1; y < b1; y++) at += X.luma[(size_t)y * stride] == s.v[10];
    CHECK(bx == 0 && at == b1 - a1 && a1 == (int)((2L * 10 + 1) * D + 2 * h - 1) / (2 * h) && a1 > a0,
          "h=%d field 1: row 10 -> dst rows %d..%d (field 0 row 10 starts at %d: %.2f dst rows = one frame line lower); "
          "wrong dst rows X %d", h, a1, b1 - 1, a0, D / (2.0 * h), bx);
    /* 3. one pass straddling a field boundary: field 1 rows split..h-1 and field 0 rows 0..half since Y's last pass */
    for (int r = 0; r <= half; r++) { syn_row(&s, r, 0, 1, 1); rd_pass(&X, &g, s.m, line); }
    int ny = rd_pass(&Y, &g, s.m, line);
    bx = bad_field_rows(&s, h, W, D, stride, X.luma); by = bad_field_rows(&s, h, W, D, stride, Y.luma);
    int cy = cls_wrong(&Y, &s, h);
    CHECK(bx == 0 && by == 0 && cy == 0 && ny == h,
          "h=%d straddle: one pass classifies %d rows (field 0 rows 0..%d, field 1 rows %d..%d), wrong class %d, "
          "wrong dst rows X %d Y %d", h, ny, half, half + 1, h - 1, cy, bx, by);
    (void)split;
    /* 4. writer between its field store and its write_seq store at a field boundary: Y must not trust that field */
    for (int r = half + 1; r < h; r++) { syn_row(&s, r, 0, 1, 1); rd_pass(&X, &g, s.m, line); }
    syn_row(&s, 0, 1, 1, 0);                                   /* row_seq + field stored, write_seq not yet */
    int nr = pc_fields_update(&Y.ft, s.m, h);
    uint32_t dfr = Y.ft.deferred;
    __atomic_store_n(&s.m->write_seq, s.seq, __ATOMIC_RELEASE);
    rd_pass(&X, &g, s.m, line); rd_pass(&Y, &g, s.m, line);
    bx = bad_field_rows(&s, h, W, D, stride, X.luma); by = bad_field_rows(&s, h, W, D, stride, Y.luma);
    cy = cls_wrong(&Y, &s, h);
    CHECK(nr == 0 && dfr == 1 && cy == 0 && bx == 0 && by == 0,
          "h=%d race (field word ahead of write_seq): pass deferred (classified %d, deferred %u), then wrong class %d, "
          "wrong dst rows X %d Y %d", h, nr, dfr, cy, bx, by);
    /* 5. a lost field (field 1 twice in a row): X defers once, then follows the writer's parity */
    for (int r = 1; r < h; r++) { syn_row(&s, r, 1, 1, 1); rd_pass(&X, &g, s.m, line); }
    for (int r = 0; r <= 60; r++) { syn_row(&s, r, 1, 2, 1); rd_pass(&X, &g, s.m, line); }
    bx = bad_field_rows(&s, h, W, D, stride, X.luma);
    int cx = cls_wrong(&X, &s, h);
    CHECK(bx == 0 && cx == 0 && X.ft.resync == 1, "h=%d lost field: resync %u, deferred %u, wrong class %d, wrong dst rows X %d",
          h, X.ft.resync, X.ft.deferred, cx, bx);
    (void)tail;
    free(s.m); free(X.luma); free(Y.luma);
}

int main(void) {
    run_fields(240, 1440, 1080);  /* NTSC: 480 frame lines on 1080 dst rows */
    run_fields(288, 1440, 1080);  /* PAL: 576 frame lines */
    run_geom(240, 1440, 1080);   /* NTSC field -> 4:3 full height */
    run_geom(288, 1440, 1080);   /* PAL field */
    run_geom(240, 1920, 1080);   /* full panel width */
    run_geom(240, 640, 480);     /* 1:1 horizontal */
    run_bar();
    uint32_t v[7] = { 9, 3, 7, 1, 5, 2, 8 };
    pc_sort_u32(v, 7);
    CHECK(v[0] == 1 && v[6] == 9 && pc_pct(v, 7, 50) == 5 && pc_pct(v, 7, 99) == 9, "sort + percentiles");
    printf("test_plane_host: %s (%d failed)\n", fails ? "FAIL" : "PASS", fails);
    return fails ? 1 : 0;
}
