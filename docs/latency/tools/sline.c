/* SPDX-License-Identifier: AGPL-3.0-or-later
 * sline.c - prototype STREAMING line decoder for FM-CVBS (NTSC/PAL) at 15.36 MSPS.
 * Chunks of samples in (any size, e.g. one USB URB), finished video lines out as soon
 * as the last sample of a line's active part has been processed.
 * Scratch prototype for latency/CPU estimates (ggl-lat e3t-linux lane), not production.
 *
 * Pipeline per sample : FM discriminator (or int8 phase input) -> click clamp ->
 *                       2-tap video LPF -> causal 1 us boxcar -> sync slicer.
 * Per pulse           : classify H / EQ / broad, H PLL (phase + period), V reference.
 * Per line            : render as soon as pos + act0 + actd + half + 3 has been processed,
 *                       per-line gate (clicks, sync height), levels tracking.
 */
#include <stdint.h>
#include <string.h>

#define RING   16384
#define RMASK  (RING - 1)
#define SW     640
#define SHMAX  288

typedef struct {
    float    d[RING];        /* discriminator, rad/sample, clicks clamped */
    float    v[RING];        /* 2-tap video low-pass */
    uint32_t cps[RING];      /* prefix count of clicks */
    uint64_t n;              /* absolute index of next sample */
    /* discriminator state */
    int      have_prev;
    float    pa_i, pa_q, pb_i, pb_q;
    float    dc[4];
    int      dc_ok;
    float    last_good, prevd;
    uint32_t clicks;
    /* sync slicer */
    double   box_acc;
    int      blen;
    float    inv_blen;
    float    s_prev;
    int      in_p;
    double   p_start;
    uint64_t p_k0;
    float    thr, tip, blank;
    int      lev_ok;
    float    hist_buf[8192];
    int      hist_n;
    /* H PLL */
    double   L, Lnom, next_h, last_h;
    int      locked, good_run, miss;
    uint64_t fly_deadline;
    /* V */
    double   vref, last_broad;
    int      vref_ok;
    /* render queue */
    double   q_pos[32];
    uint32_t q_h, q_t;
    uint64_t rq_deadline;
    /* field */
    uint8_t  luma[SHMAX * SW];
    uint8_t  row_ok[SHMAX];
    int      out_h, first_active;
    float    fs, us, act0, actd, half, step, field_lines;
    /* stats */
    uint32_t h_found, lines_out, lines_rej, lines_fly, v_found;
} sline_t;

/* atan polynomial: our own minimax fit, the same as in demod/cvbs_snap/cvbs_snap.c (tools/atan_fit.py). */
static inline float f_atan2(float y, float x)
{
    float ax = __builtin_fabsf(x), ay = __builtin_fabsf(y);
    int swap = ay > ax;
    float mn = swap ? ax : ay;
    float mx = swap ? ay : ax;
    float a = mn / (mx + 1e-20f);
    float s = a * a;
    float r = (((-3.898638114e-02f * s + 1.462642699e-01f) * s - 3.211748898e-01f) * s + 9.992138147e-01f) * a;
    r = swap ? 1.57079632679489f - r : r;
    r = (x < 0.0f) ? 3.14159265358979f - r : r;
    r = (y < 0.0f) ? -r : r;
    return r;
}

void sline_init(sline_t *st, float fs, int pal)
{
    memset(st, 0, sizeof(*st));
    st->fs = fs;
    st->us = fs * 1e-6f;
    st->Lnom = pal ? fs / 15625.0 : fs / 15734.2657;
    st->L = st->Lnom;
    st->blen = (int)(st->us + 0.5f);
    st->inv_blen = 1.0f / (float)st->blen;
    st->out_h = pal ? 288 : 240;
    st->first_active = pal ? 22 : 17;
    st->field_lines = pal ? 312.5f : 262.5f;
    st->act0 = (pal ? 10.5f : 9.5f) * st->us;
    st->actd = (pal ? 52.0f : 52.6f) * st->us;
    st->half = 0.5f * fs / (pal ? 4433618.75f : 3579545.45f);
    st->step = st->actd / (float)SW;
    st->thr = -1e9f;
    st->rq_deadline = ~0ull;
    st->fly_deadline = ~0ull;
    for (int i = 0; i < SHMAX * SW; i++) st->luma[i] = 16;
}

static float ring_mean(const sline_t *st, int64_t a0, int64_t a1)
{
    float acc = 0.0f;
    for (int64_t a = a0; a < a1; a++) acc += st->d[a & RMASK];
    return a1 > a0 ? acc / (float)(a1 - a0) : 0.0f;
}

static void set_rq_deadline(sline_t *st)
{
    if (st->q_h == st->q_t) { st->rq_deadline = ~0ull; return; }
    double e = st->q_pos[st->q_t & 31u] + st->act0 + st->actd + st->half + 3.0;
    st->rq_deadline = (uint64_t)e;
}

static void enqueue_line(sline_t *st, double pos)
{
    if (st->q_h - st->q_t < 32u) st->q_pos[st->q_h++ & 31u] = pos;
    set_rq_deadline(st);
}

static void render_line(sline_t *st, double pos)
{
    const float us = st->us;
    int64_t pi = (int64_t)pos;
    float lt = ring_mean(st, pi + (int64_t)(1.0f * us), pi + (int64_t)(3.5f * us));
    float lb = ring_mean(st, pi + (int64_t)(5.6f * us), pi + (int64_t)(8.6f * us));
    float sh = lb - lt;
    float sync_glob = st->blank - st->tip;
    /* levels tracking (also drives the slicer threshold) */
    if (sh > 0.5f * sync_glob && sh < 2.0f * sync_glob) {
        st->tip += 0.05f * (lt - st->tip);
        st->blank += 0.05f * (lb - st->blank);
        st->thr = 0.5f * (st->tip + st->blank);
    }
    if (!st->vref_ok || pos < st->vref) return;
    double ln = (pos - st->vref) / st->L;
    while (ln >= st->field_lines + 5.0) {           /* V missed: flywheel one field */
        st->vref += st->field_lines * st->L;
        ln = (pos - st->vref) / st->L;
    }
    int row = (int)(ln + 0.5) - st->first_active;
    if (row < 0 || row >= st->out_h) return;
    int64_t ce = pi + (int64_t)(st->act0 + st->actd + st->half) + 2;
    uint32_t nc = st->cps[ce & RMASK] - st->cps[pi & RMASK];
    if (nc > 3u || !(sh > 0.6f * sync_glob && sh < 1.6f * sync_glob)) { st->lines_rej++; return; }
    float gain = 102.0f / sh;
    float bias = -lb * gain + 0.5f;
    uint8_t *dst = &st->luma[row * SW];
    /* positions relative to an integer base keep float precision */
    const float *v = st->v;
    float base = (float)(pos - (double)pi) + st->act0;
    for (int x = 0; x < SW; x++) {
        float p = base + (float)x * st->step;
        float pm = p - st->half, pp = p + st->half;
        int i0 = (int)p, im = (int)pm, ip = (int)pp;
        float f0 = p - (float)i0, fm = pm - (float)im, fp = pp - (float)ip;
        int64_t a0 = pi + i0, am = pi + im, ap = pi + ip;
        float c  = v[a0 & RMASK] + f0 * (v[(a0 + 1) & RMASK] - v[a0 & RMASK]);
        float cm = v[am & RMASK] + fm * (v[(am + 1) & RMASK] - v[am & RMASK]);
        float cp = v[ap & RMASK] + fp * (v[(ap + 1) & RMASK] - v[ap & RMASK]);
        float y = 0.5f * c + 0.25f * (cm + cp);
        float val = y * gain + bias;
        val = val < 0.0f ? 0.0f : val;
        val = val > 255.0f ? 255.0f : val;
        dst[x] = (uint8_t)(int)val;
    }
    st->row_ok[row] = 1;
    st->lines_out++;
}

static void render_due(sline_t *st, uint64_t avail)
{
    while (st->q_h != st->q_t) {
        double pos = st->q_pos[st->q_t & 31u];
        if ((double)avail < pos + st->act0 + st->actd + st->half + 3.0) break;
        st->q_t++;
        render_line(st, pos);
    }
    set_rq_deadline(st);
}

static void set_fly_deadline(sline_t *st)
{
    st->fly_deadline = st->locked
        ? (uint64_t)(st->next_h + 0.04 * st->L + 6.5 * st->us + (double)st->blen + 2.0)
        : ~0ull;
}

static void hpll_hit(sline_t *st, double p)
{
    if (!st->locked) {
        double sp = p - st->last_h;
        if (st->last_h > 0.0 && __builtin_fabs(sp - st->L) < 0.03 * st->L) {
            if (++st->good_run >= 4) {
                st->locked = 1;
                st->miss = 0;
                enqueue_line(st, p);
                st->next_h = p + st->L;
                set_fly_deadline(st);
            }
        } else {
            st->good_run = 0;
        }
        st->last_h = p;
        return;
    }
    double err = p - st->next_h;
    if (__builtin_fabs(err) < 0.04 * st->L) {
        double pos = st->next_h + 0.6 * err;
        st->L += 0.02 * err;
        if (st->L > 1.03 * st->Lnom) st->L = 1.03 * st->Lnom;
        if (st->L < 0.97 * st->Lnom) st->L = 0.97 * st->Lnom;
        enqueue_line(st, pos);
        st->next_h = pos + st->L;
        st->h_found++;
        st->miss = 0;
        set_fly_deadline(st);
    }
}

static void flywheel(sline_t *st)
{
    enqueue_line(st, st->next_h);
    st->lines_fly++;
    st->next_h += st->L;
    if (++st->miss > 40) { st->locked = 0; st->good_run = 0; }
    set_fly_deadline(st);
}

static void on_pulse(sline_t *st, double p, int w)
{
    float wu = (float)w / st->us;
    if (wu >= 3.5f && wu <= 6.5f) {
        hpll_hit(st, p);
    } else if (wu >= 18.0f) {
        if (!st->vref_ok || p - st->last_broad > 100.0 * st->L) {
            st->vref = p;
            st->vref_ok = 1;
            st->v_found++;
        }
        st->last_broad = p;
    }
}

/* 2-percentile pick over the first samples: initial tip / blank / slicer threshold */
static void prime_levels(sline_t *st)
{
    enum { NB = 2048 };
    static uint32_t h[NB];
    memset(h, 0, sizeof(h));
    const float sc = (float)NB / 6.2831853f;
    for (int k = 0; k < st->hist_n; k++) {
        int b = (int)((st->hist_buf[k] + 3.14159265f) * sc);
        b = b < 0 ? 0 : (b >= NB ? NB - 1 : b);
        h[b]++;
    }
    uint32_t ta = (uint32_t)(st->hist_n * 0.015f), tb = (uint32_t)(st->hist_n * 0.5f), acc = 0;
    float a = 0, b = 0;
    int got = 0;
    for (int i = 0; i < NB; i++) {
        acc += h[i];
        if (!got && acc > ta) { a = ((float)i + 0.5f) / sc - 3.14159265f; got = 1; }
        if (acc > tb) { b = ((float)i + 0.5f) / sc - 3.14159265f; break; }
    }
    st->tip = a;
    st->blank = a + (b - a) * 0.75f;   /* rough; the per-line tracker converges in ~20 lines */
    st->thr = a + 0.3f * (b - a);
    st->lev_ok = 1;
}

/* Scalar per-sample stage: click clamp, video LPF, boxcar, slicer, deadlines. */
static void post_chunk(sline_t *st, const float *tmp, int m)
{
    uint64_t a = st->n;
    float last_good = st->last_good, prevd = st->prevd, s_prev = st->s_prev, thr = st->thr;
    uint32_t cl = st->clicks;
    const int blen = st->blen;
    /* re-sum the boxcar from the ring each chunk: no drift */
    double acc = 0.0;
    for (int i = 1; i <= blen; i++) acc += st->d[(a - (uint64_t)i) & RMASK];
    for (int k = 0; k < m; k++, a++) {
        float d = tmp[k];
        int c = __builtin_fabsf(d) > 2.6f;
        d = c ? last_good : d;
        last_good = d;
        cl += (uint32_t)c;
        acc += (double)d - (double)st->d[(a - (uint64_t)blen) & RMASK];
        st->d[a & RMASK] = d;
        st->cps[a & RMASK] = cl;
        st->v[a & RMASK] = 0.5f * (d + prevd);
        prevd = d;
        float s = (float)acc * st->inv_blen;
        int b = s < thr;
        if (b && !st->in_p) {
            st->in_p = 1;
            float fr = (s_prev != s) ? (s_prev - thr) / (s_prev - s) : 0.0f;
            st->p_start = (double)(a - 1) + fr - 0.5 * (double)(blen - 1);
            st->p_k0 = a;
        } else if (!b && st->in_p) {
            st->in_p = 0;
            st->thr = thr;
            on_pulse(st, st->p_start, (int)(a - st->p_k0));
            thr = st->thr;
        }
        s_prev = s;
        if (a >= st->fly_deadline) flywheel(st);
        if (a >= st->rq_deadline) {
            st->n = a + 1;
            st->thr = thr;
            render_due(st, a + 1);
            thr = st->thr;
        }
        if (!st->lev_ok && st->hist_n < 8192 && (k & 3) == 0) st->hist_buf[st->hist_n++] = s;
    }
    st->n = a;
    st->last_good = last_good;
    st->prevd = prevd;
    st->s_prev = s_prev;
    st->clicks = cl;
    st->thr = thr;
    if (!st->lev_ok && st->hist_n >= 8000) prime_levels(st);
}

/* Discriminator over one chunk of [I,Q,(I2,Q2)] int16 steps (stride 4).
 * mode 0: lane li only, mode 1: MRC of lanes 0+1. Output tmp[0..m). */
static void disc_chunk(sline_t *st, const int16_t *q, int m, int mode, int li, float *tmp)
{
    if (!st->dc_ok) {
        int64_t s0 = 0, s1 = 0, s2 = 0, s3 = 0;
        for (int k = 0; k < m; k++) { s0 += q[4 * k]; s1 += q[4 * k + 1]; s2 += q[4 * k + 2]; s3 += q[4 * k + 3]; }
        st->dc[0] = (float)s0 / m; st->dc[1] = (float)s1 / m; st->dc[2] = (float)s2 / m; st->dc[3] = (float)s3 / m;
        st->dc_ok = 1;
    }
    if (mode == 0) {
        const float di = st->dc[li], dq = st->dc[li + 1];
        const int16_t *u = q + li;
        float pi = st->have_prev ? st->pa_i : (float)u[0] - di;
        float pq = st->have_prev ? st->pa_q : (float)u[1] - dq;
        float bi = (float)u[0] - di, bq = (float)u[1] - dq;
        tmp[0] = f_atan2(pi * bq - pq * bi, pi * bi + pq * bq);
        for (int k = 1; k < m; k++) {
            float ai = (float)u[4 * (k - 1)] - di, aq = (float)u[4 * (k - 1) + 1] - dq;
            float ci = (float)u[4 * k] - di, cq = (float)u[4 * k + 1] - dq;
            tmp[k] = f_atan2(ai * cq - aq * ci, ai * ci + aq * cq);
        }
        st->pa_i = (float)u[4 * (m - 1)] - di;
        st->pa_q = (float)u[4 * (m - 1) + 1] - dq;
    } else {
        const float d0 = st->dc[0], d1 = st->dc[1], d2 = st->dc[2], d3 = st->dc[3];
        float a0i = st->have_prev ? st->pa_i : (float)q[0] - d0;
        float a0q = st->have_prev ? st->pa_q : (float)q[1] - d1;
        float b0i = st->have_prev ? st->pb_i : (float)q[2] - d2;
        float b0q = st->have_prev ? st->pb_q : (float)q[3] - d3;
        {
            float a1i = (float)q[0] - d0, a1q = (float)q[1] - d1, b1i = (float)q[2] - d2, b1q = (float)q[3] - d3;
            float re = (a0i * a1i + a0q * a1q) + (b0i * b1i + b0q * b1q);
            float im = (a0i * a1q - a0q * a1i) + (b0i * b1q - b0q * b1i);
            tmp[0] = f_atan2(im, re);
        }
        for (int k = 1; k < m; k++) {
            const int16_t *u = q + 4 * (k - 1), *v = q + 4 * k;
            float x0i = (float)u[0] - d0, x0q = (float)u[1] - d1, y0i = (float)u[2] - d2, y0q = (float)u[3] - d3;
            float x1i = (float)v[0] - d0, x1q = (float)v[1] - d1, y1i = (float)v[2] - d2, y1q = (float)v[3] - d3;
            float re = (x0i * x1i + x0q * x1q) + (y0i * y1i + y0q * y1q);
            float im = (x0i * x1q - x0q * x1i) + (y0i * y1q - y0q * y1i);
            tmp[k] = f_atan2(im, re);
        }
        st->pa_i = (float)q[4 * (m - 1)] - d0;
        st->pa_q = (float)q[4 * (m - 1) + 1] - d1;
        st->pb_i = (float)q[4 * (m - 1) + 2] - d2;
        st->pb_q = (float)q[4 * (m - 1) + 3] - d3;
    }
    st->have_prev = 1;
}

/* int8 phase-difference input (AP-side discriminator): scale only. */
static void phase_chunk(const int8_t *p, int m, float *tmp)
{
    const float k = 3.14159265f / 128.0f;
    for (int i = 0; i < m; i++) tmp[i] = (float)p[i] * k;
}

static float g_tmp[65536];

void sline_feed_i16(sline_t *st, const int16_t *q, int m, int mode, int li)
{
    disc_chunk(st, q, m, mode, li, g_tmp);
    post_chunk(st, g_tmp, m);
}

void sline_feed_s8(sline_t *st, const int8_t *p, int m)
{
    phase_chunk(p, m, g_tmp);
    post_chunk(st, g_tmp, m);
}

#ifdef SLINE_TEST
#include <stdio.h>
#include <stdlib.h>
#include "cvbs_snap.h"
#ifdef _WIN32
#include <windows.h>
static uint64_t clk_ns(void)
{
    static LARGE_INTEGER f;
    LARGE_INTEGER c;
    if (!f.QuadPart) QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&c);
    return (uint64_t)((double)c.QuadPart * 1e9 / (double)f.QuadPart);
}
#else
#include <time.h>
static uint64_t clk_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec; }
#endif
static uint64_t clk_us(void) { return clk_ns() / 1000u; }

static sline_t g_sl;
static cvbs_snap_t g_snap;
static uint8_t g_raw[0x200000];
static int8_t g_ph[0x80000];

/* usage: sline_test file.iq mode(single|mrc|s8) chunk_steps reps [out.pgm] */
int main(int argc, char **argv)
{
    if (argc < 5) { fprintf(stderr, "usage: %s file.iq single|mrc|s8 chunk reps [out.pgm]\n", argv[0]); return 1; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    uint32_t nb = (uint32_t)fread(g_raw, 1, sizeof(g_raw), f);
    fclose(f);
    const char *mode = argv[2];
    int chunk = atoi(argv[3]), reps = atoi(argv[4]);
    int mrc = mode[0] == 'm', s8 = mode[1] == '8';
    uint32_t start = 0, len = nb;
    if (mrc) len = cvbs_snap_find_run(g_raw, nb, 0, 1, 0, 0, &start);
    const int16_t *iq = (const int16_t *)(g_raw + start);
    uint32_t n = len / 8u;
    if (n > CVBS_SNAP_MAX_N) n = CVBS_SNAP_MAX_N;
    printf("%s: run %u B @%u = %u steps (%.2f ms of signal)\n", argv[1], len, start, n, n / 15360.0);

    /* reference: snapshot decoder on the same samples */
    uint64_t t0 = clk_ns();
    int lines_snap = 0;
    for (int r = 0; r < reps; r++) {
        cvbs_snap_init(&g_snap);
        lines_snap = cvbs_snap_decode_i16(&g_snap, iq, n, 4u, mrc ? CVBS_SNAP_LANE_MRC : 0u, 15360000u);
    }
    double snap_ns = (double)(clk_ns() - t0) / reps / n;
    cvbs_snap_clock_us = clk_us;
    cvbs_snap_init(&g_snap);
    cvbs_snap_decode_i16(&g_snap, iq, n, 4u, mrc ? CVBS_SNAP_LANE_MRC : 0u, 15360000u);
    cvbs_snap_clock_us = 0;
    printf("snap : %.2f ns/sample  lines=%d H=%u BR=%u L=%.2f tip=%.3f blank=%.3f prof_us disc %u rate %u levels %u vfilt %u render %u\n",
           snap_ns, lines_snap, g_snap.n_h, g_snap.n_broad, g_snap.line_samples, g_snap.tip, g_snap.blank,
           g_snap.prof_us[0], g_snap.prof_us[1], g_snap.prof_us[2], g_snap.prof_us[3], g_snap.prof_us[4]);

    if (s8) {  /* AP-side discriminator emulation: int8 phase from the same IQ */
        for (uint32_t k = 0; k + 1 < n; k++) {
            float ai = iq[4 * k], aq = iq[4 * k + 1], bi = iq[4 * (k + 1)], bq = iq[4 * (k + 1) + 1];
            float ph = f_atan2(ai * bq - aq * bi, ai * bi + aq * bq) * (128.0f / 3.14159265f);
            int v = (int)(ph >= 0 ? ph + 0.5f : ph - 0.5f);
            g_ph[k] = (int8_t)(v > 127 ? 127 : (v < -128 ? -128 : v));
        }
    }
    double worst_chunk_ns = 0;
    t0 = clk_ns();
    for (int r = 0; r < reps; r++) {
        sline_init(&g_sl, 15360000.0f, 0);
        for (uint32_t k = 0; k < n; k += (uint32_t)chunk) {
            int m = (int)((n - k) < (uint32_t)chunk ? (n - k) : (uint32_t)chunk);
            uint64_t c0 = clk_ns();
            if (s8) sline_feed_s8(&g_sl, g_ph + k, m);
            else sline_feed_i16(&g_sl, iq + 4 * k, m, mrc ? 1 : 0, 0);
            double dt = (double)(clk_ns() - c0);
            if (r == reps - 1 && k > 0 && dt > worst_chunk_ns) worst_chunk_ns = dt;
        }
    }
    double sl_ns = (double)(clk_ns() - t0) / reps / n;
    int rows = 0, both = 0;
    double mad = 0;
    for (int r = 0; r < g_sl.out_h; r++) {
        rows += g_sl.row_ok[r];
        if (g_sl.row_ok[r] && g_snap.row_seq[r] == g_snap.seq) {
            both++;
            for (int x = 0; x < SW; x++) mad += abs((int)g_sl.luma[r * SW + x] - (int)g_snap.luma[r * SW + x]);
        }
    }
    printf("sline: %.2f ns/sample  chunk=%d worst_chunk=%.1f us  locked=%d H=%u fly=%u V=%u lines_out=%u rej=%u rows=%d L=%.2f tip=%.3f blank=%.3f\n",
           sl_ns, chunk, worst_chunk_ns / 1000.0, g_sl.locked, g_sl.h_found, g_sl.lines_fly, g_sl.v_found,
           g_sl.lines_out, g_sl.lines_rej, rows, g_sl.L, g_sl.tip, g_sl.blank);
    printf("compare: rows in both=%d  mean |sline-snap| = %.2f (8-bit)\n", both, both ? mad / both / SW : -1.0);
    printf("ratio sline/snap = %.3f\n", sl_ns / snap_ns);
    if (argc > 5) {
        FILE *o = fopen(argv[5], "wb");
        fprintf(o, "P5\n%d %d\n255\n", SW, g_sl.out_h);
        fwrite(g_sl.luma, 1, (size_t)SW * g_sl.out_h, o);
        fclose(o);
    }
    return 0;
}
#endif
