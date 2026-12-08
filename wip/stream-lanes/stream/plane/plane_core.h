/*
 * plane_core.h -- pure logic of sdr_plane_out (no syscalls, no HAL), shared by the device build and the host test.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 *
 * - geometry: 640 x 240/288 decoder rows -> dst_w x dst_h luma (no plane scaler on this display), horizontal linear
 *   interpolation in 8.8 fixed point; vertically the field's rows sit on a frame of 2*h lines (480 NTSC, 576 PAL);
 * - field placement (STREAM-SPEC callback contract, cvbs_stream.c): field 0 = V in phase with H (NTSC field 1, the
 *   upper one), row r on frame line 2r; field 1 = V at mid-line, row r one frame line lower, on frame line 2r+1.
 *   Each row is drawn two frame lines tall (dst rows l0[2r+f] .. l0[2r+f+2]-1), so every field repaints the whole
 *   picture and no panel row is older than one field (weave would leave half the rows a frame old). Where the spans
 *   of rows r and r+1 overlap (one frame line), the newer row (larger row_seq) wins, in every buffer alike;
 * - pc_fields_update(): the shm carries one field word for the newest row only, so the reader classifies every row
 *   itself: anchor = shm field of row write_seq, then one toggle per row-number wrap going back in seq order (rows
 *   rise within a field). A disagreement with the previous pass's parity is deferred once (writer between its field
 *   store and its write_seq store) and accepted on the next pass (a field was lost);
 * - pc_apply_shm(): copy only rows whose row_seq changed since this buffer last saw them (latest wins);
 * - moving-bar test pattern that rewrites only the columns the bar leaves or enters.
 * Plane memory is uncached ION: these functions only ever WRITE the destination, sequentially per row.
 */
#ifndef PLANE_CORE_H
#define PLANE_CORE_H

#ifndef BIONIC_MIN_H
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#endif
#include "../sdr_rows_shm.h"

#define PC_MAX_DST_W 1920
#define PC_BG        40      /* pattern background luma */
#define PC_BAR       235     /* pattern bar luma */
#define PC_BLACK     16

typedef struct {
    int src_w, src_h, dst_w, dst_h, stride, top;    /* top: first dst row below the pattern's grey ramp */
    uint16_t x0[PC_MAX_DST_W];
    uint16_t wx[PC_MAX_DST_W];                      /* 0..256 weight of src[x0+1] */
    uint16_t r0[SDR_ROWS_H_MAX + 1];
    uint16_t l0[2 * SDR_ROWS_H_MAX + 1];            /* first dst row of frame line l; l0[2h] = dst_h */
} pc_geom_t;

#define PC_FIELDS 1                                 /* field-aware placement (pc_fields_t, pc_apply_shm(.., ft, ..)) */

typedef struct {
    uint32_t seen;                      /* write_seq up to which rows are classified */
    uint32_t fseq[SDR_ROWS_H_MAX];      /* the row_seq that fld[r] was decided for */
    uint8_t fld[SDR_ROWS_H_MAX];        /* 0 / 1 */
    int last_row, last_f, pending;      /* newest classified row and its field; anchor disagreed once */
    uint32_t deferred, resync;          /* passes deferred; parity jumps accepted (lost field, gap) */
} pc_fields_t;

static int pc_geom_init(pc_geom_t *g, int src_w, int src_h, int dst_w, int dst_h, int stride) {
    if (src_w < 2 || src_w > (int)SDR_ROWS_W || src_h < 1 || src_h > (int)SDR_ROWS_H_MAX || dst_w < 2 ||
        dst_w > PC_MAX_DST_W || dst_h < src_h || stride < dst_w)
        return -1;
    g->src_w = src_w; g->src_h = src_h; g->dst_w = dst_w; g->dst_h = dst_h; g->stride = stride;
    g->top = dst_h / 8;
    for (int x = 0; x < dst_w; x++) {
        /* centre-aligned: src = (x + 0.5) * src_w / dst_w - 0.5, in 1/256 */
        int64_t pos = ((int64_t)(2 * x + 1) * src_w * 256) / (2 * dst_w) - 128;
        if (pos < 0) pos = 0;
        int i = (int)(pos >> 8), w = (int)(pos & 255);
        if (i >= src_w - 1) { i = src_w - 2; w = 256; }
        g->x0[x] = (uint16_t)i; g->wx[x] = (uint16_t)w;
    }
    for (int r = 0; r <= src_h; r++) g->r0[r] = (uint16_t)((r * dst_h + src_h - 1) / src_h);
    for (int l = 0, fl = 2 * src_h; l <= fl; l++) g->l0[l] = (uint16_t)((l * dst_h + fl - 1) / fl);
    return 0;
}

/* dst rows [*a, *b) of row r of field f: frame lines 2r+f and 2r+f+1 */
static void pc_span(const pc_geom_t *g, int r, int f, int *a, int *b) {
    int l = 2 * r + (f & 1), fl = 2 * g->src_h;
    *a = g->l0[l < fl ? l : fl];
    *b = l + 2 <= fl ? g->l0[l + 2] : g->dst_h;
}

static void pc_fields_init(pc_fields_t *ft) {
    memset(ft, 0, sizeof *ft);
    ft->last_row = -1;
}

/* Classify the rows written since the last call. Returns rows classified (0: nothing new, or deferred). */
static int pc_fields_update(pc_fields_t *ft, const sdr_rows_shm_t *m, int h) {
    uint32_t S = 0, S2 = 1, F = 0;
    for (int k = 0; k < 4 && S != S2; k++) {
        S = __atomic_load_n(&m->write_seq, __ATOMIC_ACQUIRE);
        F = __atomic_load_n(&m->field, __ATOMIC_ACQUIRE) & 1u;
        S2 = __atomic_load_n(&m->write_seq, __ATOMIC_ACQUIRE);
    }
    int first = ft->last_row < 0;
    if (S != S2 || (!first && S == ft->seen)) return 0;
    int idx[SDR_ROWS_H_MAX], n = 0;
    uint32_t sq[SDR_ROWS_H_MAX];
    for (int r = 0; r < h; r++) {
        uint32_t s = __atomic_load_n(&m->row_seq[r], __ATOMIC_ACQUIRE);
        if (!s || (!first && (int32_t)(s - ft->seen) <= 0) || (int32_t)(s - S) > 0) continue;
        int j = n++;                                            /* insertion sort, newest first */
        while (j > 0 && (int32_t)(sq[j - 1] - s) < 0) { sq[j] = sq[j - 1]; idx[j] = idx[j - 1]; j--; }
        sq[j] = s; idx[j] = r;
    }
    if (!n || sq[0] != S) return 0;                 /* row S not visible (rewritten since): next pass */
    int wraps = 0;
    for (int i = 0; i + 1 < n; i++) wraps += idx[i + 1] >= idx[i];
    if (!first) {
        int pred = ft->last_f ^ ((wraps + (idx[n - 1] <= ft->last_row)) & 1);
        if (pred != (int)F && !ft->pending) { ft->pending = 1; ft->deferred++; return 0; }
        if (pred != (int)F) ft->resync++;
    }
    ft->pending = 0;
    int f = (int)F;
    for (int i = 0; i < n; i++) {
        ft->fld[idx[i]] = (uint8_t)f;
        ft->fseq[idx[i]] = sq[i];
        if (i + 1 < n && idx[i + 1] >= idx[i]) f ^= 1;  /* older row not below the newer one: previous field */
    }
    ft->seen = S; ft->last_row = idx[0]; ft->last_f = (int)F;
    return n;
}

static void pc_scale_row(const pc_geom_t *g, const uint8_t *src, uint8_t *line) {
    for (int x = 0; x < g->dst_w; x++) {
        int i = g->x0[x], w = g->wx[x];
        line[x] = (uint8_t)((src[i] * (256 - w) + src[i + 1] * w + 128) >> 8);
    }
}

/* Copy every shm row whose seq differs from applied[r] onto its field's dst rows. ft == NULL: every row as field 0
 * (plain line doubling, no overlap). With ft, rows not yet classified wait for the next pass. Returns rows copied;
 * *newest_t = largest row_t_ns copied. */
static int pc_apply_shm(const pc_geom_t *g, const sdr_rows_shm_t *m, const pc_fields_t *ft, uint32_t *applied,
                        uint8_t *luma, uint8_t *line, uint64_t *newest_t) {
    int n = 0, h = g->src_h;
    for (int r = 0; r < h; r++) {
        uint32_t s = __atomic_load_n(&m->row_seq[r], __ATOMIC_ACQUIRE);
        if (s == applied[r]) continue;
        int f = 0, a, b;
        if (ft) { if (ft->fseq[r] != s) continue; f = ft->fld[r]; }
        pc_span(g, r, f, &a, &b);
        for (int d = -1; ft && d <= 1; d += 2) {                /* a newer neighbour keeps the shared frame line */
            int q = r + d, qa, qb;
            if (q < 0 || q >= h) continue;
            uint32_t sn = __atomic_load_n(&m->row_seq[q], __ATOMIC_ACQUIRE);
            if (!sn || sn != ft->fseq[q] || (int32_t)(sn - s) <= 0) continue;
            pc_span(g, q, ft->fld[q], &qa, &qb);
            if (d < 0 && qb > a) a = qb;
            if (d > 0 && qa < b) b = qa;
        }
        pc_scale_row(g, (const uint8_t *)m->rows[r], line);
        for (int y = a; y < b; y++) memcpy(luma + (size_t)y * g->stride, line, (size_t)g->dst_w);
        applied[r] = s;
        uint64_t t = m->row_t_ns[r];
        if (newest_t && t > *newest_t) *newest_t = t;
        n++;
    }
    return n;
}

/* fill a whole luma plane: grey ramp (16 steps) above g->top, background below */
static void pc_pattern_full(const pc_geom_t *g, uint8_t *luma, uint8_t *line) {
    for (int x = 0; x < g->dst_w; x++) line[x] = (uint8_t)(PC_BLACK + (x * 16 / g->dst_w) * (PC_BAR - PC_BLACK) / 15);
    for (int y = 0; y < g->top; y++) memcpy(luma + (size_t)y * g->stride, line, (size_t)g->dst_w);
    memset(line, PC_BG, (size_t)g->dst_w);
    for (int y = g->top; y < g->dst_h; y++) memcpy(luma + (size_t)y * g->stride, line, (size_t)g->dst_w);
}

/* move the bar (width bw) from old_x (<0: none drawn yet) to new_x: rewrites only the union of both spans */
static void pc_bar_move(const pc_geom_t *g, uint8_t *luma, int old_x, int new_x, int bw, uint8_t *line) {
    int a = new_x, b = new_x + bw;
    if (old_x >= 0) { if (old_x < a) a = old_x; if (old_x + bw > b) b = old_x + bw; }
    if (a < 0) a = 0;
    if (b > g->dst_w) b = g->dst_w;
    if (a >= b) return;
    for (int x = a; x < b; x++) line[x] = (x >= new_x && x < new_x + bw) ? PC_BAR : PC_BG;
    for (int y = g->top; y < g->dst_h; y++) memcpy(luma + (size_t)y * g->stride + a, line + a, (size_t)(b - a));
}

/* bar position at time t_us for speed px/s, wrapping over [0, dst_w - bw] */
static int pc_bar_x(const pc_geom_t *g, uint64_t t_us, int speed, int bw) {
    uint64_t span = (uint64_t)(g->dst_w - bw);
    if (!span) return 0;
    return (int)((t_us * (uint64_t)speed / 1000000u) % span);
}

static void pc_sort_u32(uint32_t *v, int n) {                     /* shell sort, n <= a few thousand */
    for (int gap = n / 2; gap > 0; gap /= 2)
        for (int i = gap; i < n; i++) {
            uint32_t t = v[i]; int j = i;
            for (; j >= gap && v[j - gap] > t; j -= gap) v[j] = v[j - gap];
            v[j] = t;
        }
}
static uint32_t pc_pct(const uint32_t *sorted, int n, int pct) {
    if (n <= 0) return 0;
    int i = (int)((int64_t)n * pct / 100);
    return sorted[i >= n ? n - 1 : i];
}

#endif
