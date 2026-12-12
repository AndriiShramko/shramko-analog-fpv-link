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
    int bot;                                        /* bar rows [top, bot); dst_h, or above the bottom tear code */
    int cw;                                         /* content width: picture, bar, flash in columns [0, cw) */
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

static void pc_geom_xmap(pc_geom_t *g) {          /* the src_w decoder columns onto [0, cw) */
    int src_w = g->src_w, cw = g->cw;
    for (int x = 0; x < cw; x++) {
        /* centre-aligned: src = (x + 0.5) * src_w / cw - 0.5, in 1/256 */
        int64_t pos = ((int64_t)(2 * x + 1) * src_w * 256) / (2 * cw) - 128;
        if (pos < 0) pos = 0;
        int i = (int)(pos >> 8), w = (int)(pos & 255);
        if (i >= src_w - 1) { i = src_w - 2; w = 256; }
        g->x0[x] = (uint16_t)i; g->wx[x] = (uint16_t)w;
    }
}

static int pc_geom_init(pc_geom_t *g, int src_w, int src_h, int dst_w, int dst_h, int stride) {
    if (src_w < 2 || src_w > (int)SDR_ROWS_W || src_h < 1 || src_h > (int)SDR_ROWS_H_MAX || dst_w < 2 ||
        dst_w > PC_MAX_DST_W || dst_h < src_h || stride < dst_w)
        return -1;
    g->src_w = src_w; g->src_h = src_h; g->dst_w = dst_w; g->dst_h = dst_h; g->stride = stride;
    g->top = dst_h / 8; g->bot = dst_h; g->cw = dst_w;
    pc_geom_xmap(g);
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
    for (int x = 0; x < g->cw; x++) {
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
        for (int y = a; y < b; y++) memcpy(luma + (size_t)y * g->stride, line, (size_t)g->cw);
        applied[r] = s;
        uint64_t t = m->row_t_ns[r];
        if (newest_t && t > *newest_t) *newest_t = t;
        n++;
    }
    return n;
}

/* ---- round 5 step 3 (PLAN step 5, lane C): --front --shm rows, --ruler, --flash.
 * --ruler: the right PC_RULER_W columns of the plane are a fixed scale, PC_RULER_BANDS bands alternating PC_BAR /
 * PC_BLACK (54 rows = 5 % of a 1080-row plane each): filmed through the eyepiece it tells at which panel row a tear,
 * the scan front or a flash edge sits. Picture, bar and flash use columns [0, cw) only and never touch it.
 * --flash: [0, cw) x every row set to PC_BAR for one panel period (the GoPro glass-to-glass method: the frame where the
 * white shows, against the flash's mono/realtime log line). Luma only; the chroma plane stays at its one-time 128. */
#define PC_FRONT 1
#define PC_RULER_W     64
#define PC_RULER_BANDS 20
static int pc_geom_ruler(pc_geom_t *g, int w) {     /* reserve the right w columns; the picture is scaled into cw */
    if (w < 0 || g->dst_w - w < 2) return -1;
    g->cw = g->dst_w - w;
    pc_geom_xmap(g);
    return 0;
}
static void pc_ruler_draw(const pc_geom_t *g, uint8_t *luma) {
    int w = g->dst_w - g->cw;
    if (w <= 0) return;
    for (int y = 0; y < g->dst_h; y++)
        memset(luma + (size_t)y * g->stride + g->cw, (y * PC_RULER_BANDS / g->dst_h) & 1 ? PC_BLACK : PC_BAR, (size_t)w);
}
static void pc_flash_fill(const pc_geom_t *g, uint8_t *luma) {           /* top to bottom, one row write each */
    for (int y = 0; y < g->dst_h; y++) memset(luma + (size_t)y * g->stride, PC_BAR, (size_t)g->cw);
}

/* --front: one buffer, drawn in place while it is scanned. Bob: row r of field f covers frame lines 2r+f, 2r+f+1 =
 * dst rows [l0[2r+f], l0[2r+f+2]) (4 or 5 panel rows, 4.5 on average for NTSC 240 -> 1080). Copies the rows the
 * field tracker classified since the last call (row_seq in (done, ft->seen]), oldest row_seq first: where two rows
 * share a frame line the newer one is written last and stays, so no neighbour checks are needed (pc_apply_shm needs
 * them because a push-mode buffer skips the rows it already holds). fr->primed == 0: every classified row (start,
 * after a flash, after a geometry change). Returns rows copied; *newest_t = largest row_t_ns copied. */
typedef struct { uint32_t done; int primed; } pc_front_t;
static int pc_front_rows(const pc_geom_t *g, const sdr_rows_shm_t *m, const pc_fields_t *ft, pc_front_t *fr,
                         uint8_t *luma, uint8_t *line, uint64_t *newest_t) {
    if (ft->last_row < 0) return 0;                             /* nothing classified yet */
    uint32_t S = ft->seen, sq[SDR_ROWS_H_MAX];
    int idx[SDR_ROWS_H_MAX], n = 0, h = g->src_h;
    for (int r = 0; r < h; r++) {
        uint32_t s = __atomic_load_n(&m->row_seq[r], __ATOMIC_ACQUIRE);
        if (!s || s != ft->fseq[r] || (int32_t)(s - S) > 0 || (fr->primed && (int32_t)(s - fr->done) <= 0)) continue;
        int j = n++;                                            /* insertion sort, oldest first */
        while (j > 0 && (int32_t)(sq[j - 1] - s) > 0) { sq[j] = sq[j - 1]; idx[j] = idx[j - 1]; j--; }
        sq[j] = s; idx[j] = r;
    }
    for (int i = 0; i < n; i++) {
        int r = idx[i], a, b;
        pc_span(g, r, ft->fld[r], &a, &b);
        pc_scale_row(g, (const uint8_t *)m->rows[r], line);
        for (int y = a; y < b; y++) memcpy(luma + (size_t)y * g->stride, line, (size_t)g->cw);
        uint64_t t = m->row_t_ns[r];
        if (newest_t && t > *newest_t) *newest_t = t;
    }
    fr->done = S; fr->primed = 1;
    return n;
}

/* fill a whole luma plane: grey ramp (16 steps) above g->top, background below; the ruler if there is one */
static void pc_pattern_full(const pc_geom_t *g, uint8_t *luma, uint8_t *line) {
    for (int x = 0; x < g->cw; x++) line[x] = (uint8_t)(PC_BLACK + (x * 16 / g->cw) * (PC_BAR - PC_BLACK) / 15);
    for (int y = 0; y < g->top; y++) memcpy(luma + (size_t)y * g->stride, line, (size_t)g->cw);
    memset(line, PC_BG, (size_t)g->cw);
    for (int y = g->top; y < g->dst_h; y++) memcpy(luma + (size_t)y * g->stride, line, (size_t)g->cw);
    pc_ruler_draw(g, luma);
}

/* move the bar (width bw) from old_x (<0: none drawn yet) to new_x: rewrites only the union of both spans */
static void pc_bar_move(const pc_geom_t *g, uint8_t *luma, int old_x, int new_x, int bw, uint8_t *line) {
    int a = new_x, b = new_x + bw;
    if (old_x >= 0) { if (old_x < a) a = old_x; if (old_x + bw > b) b = old_x + bw; }
    if (a < 0) a = 0;
    if (b > g->cw) b = g->cw;
    if (a >= b) return;
    for (int x = a; x < b; x++) line[x] = (x >= new_x && x < new_x + bw) ? PC_BAR : PC_BG;
    for (int y = g->top; y < g->bot; y++) memcpy(luma + (size_t)y * g->stride + a, line + a, (size_t)(b - a));
}

/* bar position at time t_us for speed px/s, wrapping over [0, cw - bw] */
static int pc_bar_x(const pc_geom_t *g, uint64_t t_us, int speed, int bw) {
    uint64_t span = (uint64_t)(g->cw - bw);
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

/* ---- C3 push pacing against the panel's latch grid (100.08 Hz, P = 9992 us; hardware 2026-12-08).
 * A pop comes at a latch plus a delay that varies by up to ~2 ms. The writer feeds every pop time it sees: the interval
 * to the previous pop is folded to the nearest multiple k of P (on the grid if within P/4; k > 1 = latches without a
 * new frame), the last PC_PACE_RING on-grid pops are kept (an off-grid pop re-anchors the ring) and the phase is the
 * earliest of them projected onto the grid next to the newest one (= latch + least delay). A push is due `margin`
 * before the first latch after the one the previous push aimed at, so the push time is tied to the grid and cannot
 * drift. (The EMA pacing of 3d21291 pushed at previous push + period: every frame a little later, until a frame missed
 * its latch; the EMA then accepted the 20 ms interval and the loop locked at 50 Hz.) Pure: no clock, no syscalls.
 * The period is not fixed: DJI switches the panel mode with the app state (100.08 Hz on 2026-12-08, 59.91 Hz on
 * 2026-12-09), so P comes from /proc/display/timing (pc_parse_timing) or --panel-us. P = 0: unknown, measured here:
 * push after every pop until PC_PACE_MEAS intervals are in, P = their median, then refined by the mean folded
 * interval (telescoping: (last pop - first pop) / periods, error <= pop jitter / periods). */
#define PC_PACE_RING  8
#define PC_PACE_GUARD 1000u     /* a push closer than this to the estimated latch is taken to miss it (cutoff ~500 us) */
#define PC_PACE_MEAS  15        /* pop intervals for the first estimate when P is unknown */
#define PC_PACE_NOPOP 20000u    /* P unknown and no pop since the last push: push again after this long */
#define PC_PACE_HOLD_UNKNOWN 20500u   /* C4 hold while P is unknown: one period of a 49 Hz panel */
typedef struct {
    uint32_t P, margin;
    uint64_t ring[PC_PACE_RING];
    int n, head;                /* valid ring entries, next slot */
    uint64_t last, phase;       /* newest pop fed; earliest projected pop (latch + least delay) */
    uint64_t aimed;             /* estimated latch the last push aims at (0: no push yet) */
    uint64_t pushed_t;          /* time of the last push */
    uint32_t k1, kn, off;       /* pop intervals of one period, of k > 1 periods, off the grid (for the log) */
    uint64_t fold_sum;          /* sum of interval / k over fold_n on-grid intervals: the measured period */
    uint32_t fold_n;
    int measured;               /* P came from the pops (P = 0 at init) */
    uint32_t miv[PC_PACE_MEAS], nm;
    uint64_t msum;              /* measured P: sum of interval / k over mcnt on-grid intervals */
    uint32_t mcnt;
    uint64_t fix_aimed;         /* aimed latch at the last backlog correction: older frames are not counted again */
    uint32_t late;              /* latches skipped to drain a backlog (for the log) */
} pc_pace_t;

static void pc_pace_init(pc_pace_t *p, uint32_t P, uint32_t margin) {
    memset(p, 0, sizeof *p);
    p->P = P; p->margin = margin;
}
/* first estimated latch (phase + nP, n of any sign) after t */
static uint64_t pc_pace_latch_after(const pc_pace_t *p, uint64_t t) {
    if (t >= p->phase) return p->phase + ((t - p->phase) / p->P + 1u) * p->P;
    return p->phase - ((p->phase - t - 1u) / p->P) * p->P;
}
/* t: pop time; aimed_f: the latch the frame that replaced the popped one was pushed for (pc_pace_pushed's return,
 * 0 = unknown). That frame should latch there; latching m periods later means m frames were queued ahead of it (pushed
 * before the display started latching, or a push that missed its latch after the next one was aimed): one push per
 * latch would keep that backlog, and its latency, for good, so m latches are skipped once. (A latch without a new
 * frame only delays the pop of the old one, not the latch of the new one: no skip.) */
static void pc_pace_pop(pc_pace_t *p, uint64_t t, uint64_t aimed_f) {
    if (!p->P) {                                          /* period unknown: collect intervals */
        if (p->last && t <= p->last) return;
        if (p->last && t - p->last >= 4000u && t - p->last <= 50000u) p->miv[p->nm++] = (uint32_t)(t - p->last);
        p->last = t;
        if (p->nm < PC_PACE_MEAS) return;
        pc_sort_u32(p->miv, (int)p->nm);
        p->P = p->miv[p->nm / 2];
        p->measured = 1;
        p->n = 0; p->ring[0] = t; p->head = 1; p->n = 1; p->phase = t;   /* anchor the grid at this pop */
        return;
    }
    uint64_t P = p->P;
    int on = 0;
    if (p->n) {
        if (t <= p->last) return;                           /* nothing new */
        uint64_t iv = t - p->last, k = (iv + P / 2) / P, d = iv > k * P ? iv - k * P : k * P - iv;
        if (d <= P / 4) {
            on = 1;
            if (k == 1) p->k1++;
            else if (k > 1) p->kn++;
            if (k) { p->fold_sum += iv / k; p->fold_n++; }
            if (k && p->measured) {
                p->msum += iv / k;
                if (++p->mcnt >= 32u) p->P = (uint32_t)((p->msum + p->mcnt / 2) / p->mcnt);
            }
        } else p->off++;
    }
    if (!on) p->n = 0;                                      /* first pop, or off the grid: re-anchor here */
    p->ring[p->head] = t;
    p->head = (p->head + 1) % PC_PACE_RING;
    if (p->n < PC_PACE_RING) p->n++;
    p->last = t;
    uint64_t ph = t;
    for (int j = 1; j < p->n; j++) {
        uint64_t ti = p->ring[(p->head - 1 - j + 2 * PC_PACE_RING) % PC_PACE_RING];
        uint64_t pr = ti + ((t - ti + P / 2) / P) * P;
        if (pr < ph) ph = pr;
    }
    p->phase = ph;
    if (aimed_f && aimed_f > p->fix_aimed && t > aimed_f) {
        uint64_t m = (t - aimed_f + P / 2) / P;
        if (m >= 1) {
            p->aimed = (p->aimed > aimed_f ? p->aimed : aimed_f) + m * P;
            p->fix_aimed = p->aimed;
            p->late += (uint32_t)m;
        }
    }
}
/* when the next push is due at time t (may be <= t: push now) */
static uint64_t pc_pace_due(const pc_pace_t *p, uint64_t t) {
    if (!p->P) return !p->pushed_t || p->last > p->pushed_t ? t : p->pushed_t + PC_PACE_NOPOP;   /* push per pop */
    if (!p->n) return p->aimed ? p->aimed + p->P - p->margin : t;   /* no pop yet: one push per period */
    uint64_t L = pc_pace_latch_after(p, t);
    while (p->aimed && L <= p->aimed + p->P / 2) L += p->P;          /* that latch already has its frame */
    return L > p->margin ? L - p->margin : 0;
}
/* a push went out at t; returns the latch it aims at (0: no grid yet), to be handed back with its pop */
static uint64_t pc_pace_pushed(pc_pace_t *p, uint64_t t) {
    p->pushed_t = t;
    int grid = p->P && p->n;
    p->aimed = grid ? pc_pace_latch_after(p, t + PC_PACE_GUARD) : t + p->margin;
    return grid ? p->aimed : 0;
}
static uint64_t pc_pace_hold(const pc_pace_t *p) { return p->P ? p->P : PC_PACE_HOLD_UNKNOWN; }   /* C4 hold */

/* ---- C4 buffer picking: a buffer to render into must not be held by any VOP (refs 0: neither shown nor queued), and
 * the display may still scan a popped buffer until the next latch, so it must have popped at least hold_us (one panel
 * period) ago; t_free 0 = never popped. Oldest pop first. Returns the index, -1 if none is free yet. */
static int pc_pick(const int *refs, const uint64_t *t_free, int n, uint64_t now, uint64_t hold_us) {
    int best = -1;
    for (int i = 0; i < n; i++) {
        if (refs[i] != 0) continue;
        if (t_free[i] && (now < t_free[i] || now - t_free[i] < hold_us)) continue;
        if (best < 0 || t_free[i] < t_free[best]) best = i;
    }
    return best;
}

/* ---- blending state of one plane from /proc/display/plane (dji display driver, format of the 2026-12-08 capture):
 *   "VOP 0 - vop_lcdc0:"  /  "\tplane 4 - video:"  /  "\t\tblending : pos: 0-0, order: 0, alpha: 0, alg: 0"
 * alpha is "pixel" on the GUI planes (-> -1); "blending : disabled" sets disabled. Returns 0 if the block was found.
 * C5: release_plane resets pos and alpha but keeps the order, so sdr_plane_out reads this at start and sets it back
 * before the release. */
typedef struct { int order, alpha, alg, h, v, disabled; } pc_blend_t;

static int pc_at(const char *p, const char *e, const char *key) {          /* [p, e) starts with key */
    for (; *key; p++, key++) if (p >= e || *p != *key) return 0;
    return 1;
}
static const char *pc_find(const char *p, const char *e, const char *key) { /* first char after key in [p, e) */
    for (; p < e; p++)
        if (pc_at(p, e, key)) { while (*key) { p++; key++; } return p; }
    return 0;
}
static const char *pc_num(const char *p, const char *e, int *v) {          /* spaces, then decimal digits */
    if (!p) return 0;
    while (p < e && *p == ' ') p++;
    if (p >= e || *p < '0' || *p > '9') return 0;
    int x = 0;
    while (p < e && *p >= '0' && *p <= '9' && x < 100000000) x = x * 10 + (*p++ - '0');
    *v = x;
    return p;
}
static int pc_parse_blend(const char *s, size_t n, int vop, int plane, pc_blend_t *out) {
    int cv = -1, cp = -1, x;
    for (const char *p = s, *end = s + n; p < end;) {
        const char *e = p, *q = p, *k;
        while (e < end && *e != '\n') e++;
        while (q < e && (*q == ' ' || *q == '\t')) q++;
        if (pc_at(q, e, "VOP ") && pc_num(q + 4, e, &x)) { cv = x; cp = -1; }
        else if (pc_at(q, e, "plane ") && pc_num(q + 6, e, &x)) cp = x;
        else if (cv == vop && cp == plane && pc_at(q, e, "blending")) {
            memset(out, 0, sizeof *out);
            if (!pc_num(pc_find(q, e, "order:"), e, &out->order)) { out->disabled = 1; return 0; }
            if ((k = pc_find(q, e, "alpha:")) && !pc_num(k, e, &out->alpha)) out->alpha = -1;
            pc_num(pc_find(q, e, "alg:"), e, &out->alg);
            if ((k = pc_num(pc_find(q, e, "pos:"), e, &out->h)) && k < e && *k == '-') pc_num(k + 1, e, &out->v);
            return 0;
        }
        p = e + 1;
    }
    return -1;
}

/* ---- panel period from /proc/display/timing (dji display driver; goggles capture 2026-12-09 13:07, CRLF via adb):
 *   "\t       CLK         FPS  HAC  HFP  HBP  HSW  VAC  VFP  VBP  VSW  RES TYPE"
 *   "VOP 0:\t 237600000   59.912491 1920  120 1243   44 1080   96   14    2 1938 active"
 *   "\t 237600000  100.079187 1920  120   51   44 1080   16   14    2 2011 seeya_049_re[native]"
 *   "VOP 1:\t  62526000   59.912382 1280   64   12   10  720   28   14    2    0 active"
 * After a power cycle (hardware 2026-12-09 17:14) the mode in use is the native one and its TYPE is
 *   "VOP 0:\t 237600000  100.079187 1920  120   51   44 1080   16   14    2 2011 active[native]".
 * A row belongs to the VOP of the last "VOP N:" line; the row whose last word (TYPE) is "active" or "active[...]" is
 * the mode in use (the first row of the block or a later one); other types ("seeya_049_re[native]", "probe-0[native]",
 * "inactive") are not. Returns 0 with the period in us (rounded) and the FPS in micro-Hz; -1 if
 * there is no active row for vop or its FPS is outside 25..200 Hz. */
static int pc_parse_timing(const char *s, size_t n, int vop, uint32_t *period_us, uint64_t *fps_uhz) {
    int cv = -1, x;
    for (const char *p = s, *end = s + n; p < end;) {
        const char *e = p, *q = p, *le, *k;
        while (e < end && *e != '\n') e++;
        for (le = e; le > p && (le[-1] == '\r' || le[-1] == ' ' || le[-1] == '\t'); le--) {}
        while (q < le && (*q == ' ' || *q == '\t')) q++;
        if (pc_at(q, le, "VOP ")) {                     /* "VOP 0:" opens a timing block; "VOP 0 - vop_lcdc0:" does not */
            k = pc_num(q + 4, le, &x);
            cv = k && k < le && *k == ':' ? x : -1;
            if (cv >= 0) q = k + 1;
        }
        const char *w = le;                                     /* last word = the TYPE column */
        while (w > q && w[-1] != ' ' && w[-1] != '\t') w--;
        int act = w > q && pc_at(w, le, "active") &&
                  (le - w == 6 || (le - w > 7 && w[6] == '[' && le[-1] == ']'));   /* "active" or "active[...]" */
        if (cv == vop && act) {
            const char *a = q;
            while (a < le && (*a == ' ' || *a == '\t')) a++;
            while (a < le && *a != ' ' && *a != '\t') a++;          /* CLK */
            while (a < le && (*a == ' ' || *a == '\t')) a++;
            uint64_t ip = 0, fr = 0, sc = 1000000u;
            int nd = 0;
            for (; a < le && *a >= '0' && *a <= '9' && ip < 100000u; a++, nd++) ip = ip * 10u + (uint64_t)(*a - '0');
            if (a < le && *a == '.')
                for (a++; a < le && *a >= '0' && *a <= '9'; a++) if (sc > 1u) { sc /= 10u; fr += (uint64_t)(*a - '0') * sc; }
            uint64_t uhz = ip * 1000000u + fr;
            if (!nd || uhz < 25000000u || uhz > 200000000u) return -1;
            *fps_uhz = uhz;
            *period_us = (uint32_t)((1000000000000ull + uhz / 2u) / uhz);
            return 0;
        }
        p = e + 1;
    }
    return -1;
}

/* ---- tear check (round 5). The plane-4 dump of 2026-12-09 17:15 showed the bar 31 px apart in two row bands: a real
 * tear, or the dump reading a buffer while it was rendered again ~3 periods later. Each buffer now carries the frame
 * number F (16 bits) twice: drawn at the top-left (rows PC_TC_Y0..) before the frame's other writes and at the
 * bottom-left after them. A cell row = [white][black] reference pair, F's 16 bits MSB first, then the 16 bits
 * complemented (34 cells of PC_TC_CELL px square, luma PC_BAR / PC_BLACK). Two different numbers in one image: the
 * image holds parts of two renders (a dump across a re-render, or a scan across one). Pattern mode: F = the push
 * sequence the buffer is about to get, so a plane-4 dump with top - bottom = --bufs is a dump across a re-render. */
#define PC_TC_CELL  24
#define PC_TC_CELLS 34
#define PC_TC_X0    16
#define PC_TC_Y0    8
static int pc_tc_ybot(const pc_geom_t *g) { return g->dst_h - PC_TC_Y0 - PC_TC_CELL; }
static void pc_tc_draw(const pc_geom_t *g, uint8_t *luma, int y, uint32_t F, uint8_t *line) {
    for (int c = 0; c < PC_TC_CELLS; c++) {
        int bit = c == 0 ? 1 : c == 1 ? 0 : c < 18 ? (int)((F >> (17 - c)) & 1u) : !((F >> (33 - c)) & 1u);
        memset(line + PC_TC_X0 + c * PC_TC_CELL, bit ? PC_BAR : PC_BLACK, PC_TC_CELL);
    }
    for (int r = 0; r < PC_TC_CELL; r++)
        memcpy(luma + (size_t)(y + r) * g->stride + PC_TC_X0, line + PC_TC_X0, (size_t)(PC_TC_CELLS * PC_TC_CELL));
}

/* a dumped image: plane-4 NV12 luma (bpp 1) or the plane-7 writeback BGRx (bpp 4, the G byte is read); our plane's
 * pixel (x, y) is at (x0 + x, y0 + y) */
typedef struct { const uint8_t *p; size_t n; int stride, bpp, x0, y0; } pc_view_t;
static int pc_view_px(const pc_view_t *v, int x, int y) {
    size_t o = (size_t)(v->y0 + y) * (size_t)v->stride + (size_t)(v->x0 + x) * (size_t)v->bpp + (v->bpp == 4 ? 1u : 0u);
    return o < v->n ? v->p[o] : -1;
}
static int pc_cell_mean(const pc_view_t *v, int y, int c) {          /* mean of the 8x8 centre of cell c */
    int s = 0, x = PC_TC_X0 + c * PC_TC_CELL + PC_TC_CELL / 2 - 4, yy = y + PC_TC_CELL / 2 - 4;
    for (int j = 0; j < 8; j++)
        for (int i = 0; i < 8; i++) { int q = pc_view_px(v, x + i, yy + j); if (q < 0) return -1; s += q; }
    return s / 64;
}
/* 0: *F read; -1: no reference pair (not a code: no tear-check plane, stale or blank image); -2: complement wrong */
static int pc_tc_read(const pc_view_t *v, int y, uint32_t *F) {
    int w = pc_cell_mean(v, y, 0), b = pc_cell_mean(v, y, 1);
    if (w < 0 || b < 0 || w - b < 64) return -1;
    int thr = (w + b) / 2;
    uint32_t f = 0, nf = 0;
    for (int c = 2; c < 18; c++) {
        int m = pc_cell_mean(v, y, c), mn = pc_cell_mean(v, y, c + 16);
        if (m < 0 || mn < 0) return -1;
        f = (f << 1) | (uint32_t)(m > thr); nf = (nf << 1) | (uint32_t)(mn > thr);
    }
    if ((f ^ nf) != 0xffffu) return -2;
    *F = f;
    return 0;
}

/* the bar per row in rows [ya, yb), columns [0, w): first and last column brighter than thr; consecutive rows with
 * the same span form one segment. Returns the number of segments (s[] holds the first max of them). One segment
 * over all rows = a straight bar; two or more = parts of different renders. */
typedef struct { int y0, y1, xa, xb; } pc_seg_t;            /* rows [y0, y1), columns [xa, xb]; xa -1: no bar */
static int pc_bar_segments(const pc_view_t *v, int ya, int yb, int w, int thr, pc_seg_t *s, int max) {
    int n = 0;
    pc_seg_t cur = { 0, 0, -2, -2 };
    for (int y = ya; y < yb; y++) {
        int xa = -1, xb = -1;
        for (int x = 0; x < w; x++) {
            int q = pc_view_px(v, x, y);
            if (q > thr) { if (xa < 0) xa = x; xb = x; }
        }
        if (n && cur.xa == xa && cur.xb == xb) {
            cur.y1 = y + 1;
            if (n <= max) s[n - 1] = cur;
            continue;
        }
        cur = (pc_seg_t){ y, y + 1, xa, xb };
        if (n < max) s[n] = cur;
        n++;
    }
    return n;
}

/* plane 7 (wrb, the composed output) of VOP vop in /proc/display/plane: 1 "actually enabled" (DJI's LcdcWBSource is
 * filling it: a dump is the screen), 0 "actually disabled" (a dump is a stale buffer), -1 not found */
static int pc_parse_wrb(const char *s, size_t n, int vop) {
    char key[] = "VOP 0 - ";
    key[4] = (char)('0' + vop);
    const char *e = s + n, *b = pc_find(s, e, key), *nb, *p, *st, *le;
    if (!b) return -1;
    nb = pc_find(b, e, "VOP ");
    if (nb) e = nb - 4;
    if (!(p = pc_find(b, e, "plane 7 - wrb:")) || !(st = pc_find(p, e, "status"))) return -1;
    for (le = st; le < e && *le != '\n'; le++) {}
    if (pc_find(st, le, "actually enabled")) return 1;
    if (pc_find(st, le, "actually disabled")) return 0;
    return -1;
}

/* ---------------------------------------------------------------- round 6: glass-to-glass loop test
 * (research/ecosystem-2026-12-09/verify-market.md 5.2). The drone camera looks into the eyepiece; the writer flips
 * the picture at known CLOCK_MONOTONIC times (--flip), the picture comes back through camera, radio, M7, USB, daemon
 * and decoder into the shm rows, and the rows probe (read-only) stamps the first row past 60 % of the new level on
 * the same clock (row_t_ns). */
#define PC_FLIP 1
/* --flip: [0, cw) split into two halves of every row. pol +1: left PC_BAR, right PC_BLACK; -1: swapped. The mean
 * brightness stays constant, so the camera's auto exposure never moves, and the probe's S = mean(left) - mean(right)
 * swings symmetrically whatever the camera gain. whole: all of [0, cw) PC_BAR (+1) or PC_BLACK (-1) (juliensnz's
 * black/white flip). Top to bottom in one pass; the ruler columns [cw, dst_w) are not touched.
 * Round 7 (write time on the goggles' uncached ION: p99 575-1273 us for all 1080 rows, criterion 300 us): only the
 * band of rows [y0, y1) flips. full = 1 (the fill before the one push) also sets the rows outside the band to PC_GREY
 * (S = 0; never rewritten); full = 0 (every flip) writes the band only: cw * (y1 - y0) bytes. In split mode every band
 * row keeps its mean (half BAR, half BLACK), so the picture's mean brightness never changes. The probe keeps levels
 * per ROI row, so static rows (grey, or a part of the band the camera does not see) never look like a flip. */
#define PC_FLIP_BAND 1
#define PC_GREY ((PC_BAR + PC_BLACK) / 2)
static void pc_flip_fill(const pc_geom_t *g, uint8_t *luma, int pol, int whole, int y0, int y1, int full) {
    int hw = (g->cw / 2) & ~1;
    uint8_t a = pol > 0 ? PC_BAR : PC_BLACK, b = whole ? a : (pol > 0 ? PC_BLACK : PC_BAR);
    if (y0 < 0) y0 = 0;
    if (y1 > g->dst_h) y1 = g->dst_h;
    for (int y = full ? 0 : y0; y < (full ? g->dst_h : y1); y++) {
        uint8_t *p = luma + (size_t)y * g->stride;
        if (y < y0 || y >= y1) { memset(p, PC_GREY, (size_t)g->cw); continue; }
        memset(p, a, (size_t)hw);
        memset(p + hw, b, (size_t)(g->cw - hw));
    }
}
static uint32_t pc_rng(uint32_t *s) {                    /* xorshift32 */
    uint32_t x = *s ? *s : 0x9e3779b9u;
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    return *s = x;
}
/* next flip: t + HOLD + U(0, DITHER) (integer us; the dither makes the flip phase uniform against the camera field
 * and the panel period) */
static uint64_t pc_flip_next(uint64_t t, uint32_t hold_us, uint32_t dither_us, uint32_t *rng) {
    return t + hold_us + (dither_us ? pc_rng(rng) % (dither_us + 1u) : 0u);
}

/* Rows probe. Per decoded row of the ROI (rows [35 %, 65 %) of h, both fields) S = mean(left half) - mean(right
 * half) of the 640 columns (whole: mean of the row). Two levels are learnt: the one shown now (cur) and the other
 * one. A transition is the first ROI row, in row_seq order, whose S is >= 60 % of the way from the level shown now to
 * the other one, confirmed by the next PC_PROBE_CONF - 1 ROI rows; it is stamped with that row's row_t_ns. Before the
 * other level was seen (the first flip: cal = 1) the target is the shown level +-PC_PROBE_SWING. Levels are learnt
 * (EMA 1/16) only from rows >= one field after the last transition and within 15 % of the level shown now. A hole is a
 * gap > PC_PROBE_HOLE_NS between two ROI rows (no ROI row for a whole field: decoder hole, or the probe fell behind).
 * Round 7: both levels are kept per ROI row (the writer flips only a band of panel rows; the rest is static grey, and a
 * camera off centre gives a static row any S). A row whose two levels are known and less than PC_PROBE_SWING / 2
 * apart does not swing: it is skipped (no learning gate, no run break), like the rows outside the ROI. */
#define PC_PROBE_PCT      60
#define PC_PROBE_CONF     3
#define PC_PROBE_SWING    30.0f           /* luma codes: the smallest swing taken as a flip (verify-market 5.3) */
#define PC_PROBE_SETTLE_NS 20000000ull
#define PC_PROBE_HOLE_NS  25000000ull
#define PC_PROBE_EMA      16.0f
typedef struct {
    int kind;                   /* 0: transition; 1: hole from t_ns to t2_ns without ROI rows */
    uint64_t t_ns, t2_ns, sync;
    uint32_t seq;
    int row, pol, cal;          /* pol: sign of (new level - old level); cal: other level not seen before */
    float s, from, to;
} pc_probe_ev_t;
typedef struct {
    int h, r0, r1, whole;
    uint32_t done; int primed;
    int cur;                    /* index into lvl[row] of the picture shown now */
    float lvl[SDR_ROWS_H_MAX][2]; uint8_t have[SDR_ROWS_H_MAX][2];      /* per ROI row (round 7) */
    uint64_t t_change, last_t;
    int run; pc_probe_ev_t cand;
    uint32_t rows, torn, events, holes;
} pc_probe_t;
static void pc_probe_init(pc_probe_t *p, int h, int whole) {
    memset(p, 0, sizeof *p);
    p->h = h; p->whole = whole;
    p->r0 = h * 35 / 100; p->r1 = (h * 65 + 99) / 100;
    if (p->r1 > (int)SDR_ROWS_H_MAX) p->r1 = (int)SDR_ROWS_H_MAX;
}
static float pc_probe_s(const uint8_t *row, int w, int whole) {
    uint32_t a = 0, b = 0;
    int hw = w / 2;
    for (int x = 0; x < hw; x++) a += row[x];
    for (int x = hw; x < w; x++) b += row[x];
    return whole ? (float)(a + b) / (float)w : ((float)a - (float)b) / (float)hw;
}
static float pc_absf(float v) { return v < 0 ? -v : v; }
/* one ROI row, in row_seq order; returns 1 with *ev filled on a confirmed transition */
static int pc_probe_row(pc_probe_t *p, float s, uint64_t t, int row, uint32_t seq, uint64_t sync, pc_probe_ev_t *ev) {
    int c = p->cur, o = !c;
    float *lv = p->lvl[row];
    uint8_t *hv = p->have[row];
    p->rows++;
    if (!hv[c]) {                       /* start, or the first flip: the level shown now, one field after the change */
        if (t >= p->t_change + PC_PROBE_SETTLE_NS) { lv[c] = s; hv[c] = 1; }
        return 0;
    }
    float from = lv[c], d = s - from, to;
    int cal = !hv[o];
    to = cal ? from + (d >= 0 ? PC_PROBE_SWING : -PC_PROBE_SWING) : lv[o];
    float span = to - from, fr = span != 0 ? d / span : 0;
    if (pc_absf(span) < PC_PROBE_SWING / 2) {           /* a static row (not cal: span is +-SWING there): skipped */
        if (t >= p->t_change + PC_PROBE_SETTLE_NS && pc_absf(d) <= 0.15f * PC_PROBE_SWING) lv[c] += d / PC_PROBE_EMA;
        return 0;
    }
    if (fr * 100.0f >= (float)PC_PROBE_PCT) {
        int pol = span > 0 ? 1 : -1;
        if (p->run && p->cand.pol != pol) p->run = 0;
        if (!p->run) {
            p->cand.kind = 0; p->cand.t_ns = t; p->cand.t2_ns = 0; p->cand.sync = sync; p->cand.seq = seq;
            p->cand.row = row; p->cand.pol = pol; p->cand.cal = cal; p->cand.s = s; p->cand.from = from; p->cand.to = to;
        }
        if (++p->run < PC_PROBE_CONF) return 0;
        *ev = p->cand;
        p->run = 0;
        p->cur = o; p->t_change = ev->t_ns; p->events++;
        return 1;
    }
    p->run = 0;
    if (t >= p->t_change + PC_PROBE_SETTLE_NS && pc_absf(d) <= 0.15f * pc_absf(span)) lv[c] += d / PC_PROBE_EMA;
    return 0;
}
/* one pass over the shm ring (read only): ROI rows with a new row_seq, oldest first. A row whose row_seq changed
 * while it was copied (the decoder rewrote it) is skipped (torn). Returns the events written to ev[] (time order). */
static int pc_probe_pass(pc_probe_t *p, const sdr_rows_shm_t *m, pc_probe_ev_t *ev, int max) {
    uint32_t S = __atomic_load_n(&m->write_seq, __ATOMIC_ACQUIRE), sq[SDR_ROWS_H_MAX];
    int idx[SDR_ROWS_H_MAX], n = 0, ne = 0;
    uint8_t buf[SDR_ROWS_W];
    for (int r = p->r0; r < p->r1; r++) {
        uint32_t s = __atomic_load_n(&m->row_seq[r], __ATOMIC_ACQUIRE);
        if (!s || (int32_t)(s - S) > 0 || (p->primed && (int32_t)(s - p->done) <= 0)) continue;
        int j = n++;
        while (j > 0 && (int32_t)(sq[j - 1] - s) > 0) { sq[j] = sq[j - 1]; idx[j] = idx[j - 1]; j--; }
        sq[j] = s; idx[j] = r;
    }
    for (int i = 0; i < n && ne < max; i++) {
        int r = idx[i];
        uint64_t t = m->row_t_ns[r], sy = m->row_sync_index[r];
        memcpy(buf, (const uint8_t *)m->rows[r], SDR_ROWS_W);
        if (__atomic_load_n(&m->row_seq[r], __ATOMIC_ACQUIRE) != sq[i]) { p->torn++; continue; }
        if (p->last_t && t > p->last_t + PC_PROBE_HOLE_NS) {
            pc_probe_ev_t *h = &ev[ne++];
            memset(h, 0, sizeof *h);
            h->kind = 1; h->t_ns = p->last_t; h->t2_ns = t; h->row = r; h->seq = sq[i];
            p->holes++;
            if (ne >= max) { p->last_t = t; break; }
        }
        if (t > p->last_t) p->last_t = t;
        if (pc_probe_row(p, pc_probe_s(buf, (int)SDR_ROWS_W, p->whole), t, r, sq[i], sy, &ev[ne])) ne++;
    }
    p->done = S; p->primed = 1;
    return ne;
}

#endif
