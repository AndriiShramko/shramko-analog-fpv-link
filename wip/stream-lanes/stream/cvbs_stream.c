/*
 * cvbs_stream.c -- streaming NTSC/PAL luma decoder from FM phase increments (stream_ph.h payload), one callback per
 * active line as soon as the line's last needed sample has been fed. See cvbs_stream.h for the contract.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane A, 2026-12-08). Clean-room. Ideas (no code copied):
 *   - free-running line counter + H flywheel on measured sync edges, coasting through noise: SDRangel ATV demod
 *     (processSample, 0.2 proportional correction), sigutils tvproc (su_tv_processor_do_hsync), SDR++ atv_decoder;
 *   - vertical sync decided per half line from window means (2.35-27.3/64 and 34.35-59.3/64 of a line): SDRangel
 *     processEOLClassic; field rhythm and "accept a new rhythm after disagreements": kepyur FieldRhythm (idea only);
 *   - level slicer from a histogram, TBC-style clamp, per-line click gate, 8 MHz boxcar, half-subcarrier notch and
 *     the field-parity rule: our own cvbs_snap.c, restructured for a stream.
 *
 * Pipeline per sample (hot loop): click clamp (|code| > 2.6 rad holds the previous value), then prefix sums of the
 * clamped code and of the click flags into a ring. Every window mean below (sync boxcar, tip, porch, V half-lines,
 * video boxcar) is a difference of two prefix sums, so the per-sample cost is ~8 instructions.
 * Per line (events by absolute sample index, so the output does not depend on how the input is chunked):
 *   1. edge: search the falling sync edge within +-0.08 L of the PLL prediction, update the PLL;
 *   2. line: tip/porch levels, click count, causal median clamp, V detection on two half-line windows, row from the
 *      frame line counter, render 640 px (fixed point), callback.
 * Gaps: a jump of sample_index advances the PLL prediction and the line counter by whole lines; nothing is guessed.
 * A backwards jump, or a forward jump longer than CVS_RESTART_FRAMES frames (a garbage index costs no more than a
 * real gap), is a full restart at O(1) cost. All positions are relative to st->base (the sample_index at the start
 * or the last restart), so a free-running 64-bit sample_index loses no precision in the double-valued positions.
 * Freestanding: no libc, no libm, no malloc.
 */
#include "cvbs_stream.h"

#ifndef CVS_JUMP
#define CVS_JUMP 0           /* click jump rule: 0 off, 1 hold + count as click, 2 hold only */
#endif
#ifndef CVS_JUMP_RAD
#define CVS_JUMP_RAD 1.9     /* jump rule threshold, rad per sample step */
#endif
#define CVS_HOLD_MAX 3       /* longest run of held samples the jump rule may cause */

uint64_t (*cvbs_stream_clock_ns)(void) = 0;

#define MODE_HIST   0
#define MODE_SLICE  1
#define MODE_TRACK  2
#define EV_EDGE     0
#define EV_LINE     1
#define ACQ_HIST_N  16384u   /* samples in the start-up level histogram (~1 ms) */
#define ACQ_RUN     6        /* consecutive nominal H spacings to lock */
#define MISS_UNLOCK 16       /* consecutive missing H edges before re-acquisition */
#define LINE_CLICKS_MAX 3
#define V_RUN       4        /* broad half-lines in a row that make a V sync (NTSC has 6, PAL 5) */

static inline int64_t ifl(double x) { int64_t i = (int64_t)x; return i - (int64_t)(x < (double)i); }
static inline int32_t iround(double x) { return (int32_t)(x >= 0.0 ? x + 0.5 : x - 0.5); }
static inline double dabs(double x) { return x < 0.0 ? -x : x; }

static void cvs_zero(void *p, uint32_t n)
{
    volatile uint8_t *b = (volatile uint8_t *)p;   /* volatile: never turned into a memset call */
    for (uint32_t i = 0; i < n; i++) b[i] = 0;
}

static inline uint32_t PRE(const cvbs_stream_t *st, uint64_t i) { return st->pre[i & CVS_MASK]; }
/* sum of the clamped codes over [a, b) */
static inline int32_t wsum(const cvbs_stream_t *st, uint64_t a, uint64_t b) { return (int32_t)(PRE(st, b - 1u) - PRE(st, a - 1u)); }
static inline int32_t wclk(const cvbs_stream_t *st, uint64_t a, uint64_t b)
{
    return (int32_t)(uint16_t)(st->cpre[(b - 1u) & CVS_MASK] - st->cpre[(a - 1u) & CVS_MASK]);
}
/* centred ~1 us box sum at k: codes [k-hb, k-hb+W) (same window as cvbs_snap's boxcar) */
static inline int32_t Sbox(const cvbs_stream_t *st, uint64_t k)
{
    return (int32_t)(PRE(st, k + (uint64_t)(st->W - st->hb - 1)) - PRE(st, k - (uint64_t)st->hb - 1u));
}

static float median_small(float *a, int n)
{
    for (int i = 1; i < n; i++) {
        float t = a[i];
        int j = i;
        while (j > 0 && a[j - 1] > t) { a[j] = a[j - 1]; j--; }
        a[j] = t;
    }
    return a[n / 2];
}

static void set_std(cvbs_stream_t *st, int pal)
{
    const double us = st->us, fs = (double)st->fs_hz;
    st->is_pal = pal;
    st->NL = pal ? 625 : 525;
    st->first_active = pal ? 22 : 17;
    st->out_h = pal ? 288 : 240;
    st->Lnom = pal ? st->Ln_pal : st->Ln_ntsc;
    st->act0 = (pal ? 10.5 : 9.5) * us;
    st->actd = (pal ? 52.0 : 52.6) * us;
    st->half = 0.5 * fs / (pal ? 4433618.75 : 3579545.45);
    st->step = st->actd / (double)CVBS_STREAM_W;
    st->step_q = iround(st->step * 65536.0);
    st->half_q = iround(st->half * 65536.0);
    st->ce = (int32_t)(st->act0 + st->actd + st->half) + 2;
    st->span = (int32_t)(st->act0 + 639.0 * st->step + 2.0 * st->half) - (int32_t)(st->act0 - st->half) + 6;
    if (st->span > CVS_SPAN_MAX) st->span = CVS_SPAN_MAX;
}

/* line-geometry offsets that depend on the current L */
static void set_line_offsets(cvbs_stream_t *st)
{
    const double L = st->L;
    st->va0 = (int32_t)(2.35 / 64.0 * L);
    st->va1 = (int32_t)(27.3 / 64.0 * L);
    st->vb0 = (int32_t)(34.35 / 64.0 * L);
    st->vb1 = (int32_t)(59.3 / 64.0 * L);
    st->R = 0.08 * L;
    /* last sample index (relative to floor(edge)) that the line event reads, +1 */
    int32_t r_render = (int32_t)(st->act0 - st->half) + st->span + (st->vlen - st->vh - 1) + 1;
    int32_t t = r_render;
    if (st->ce > t) t = st->ce;
    if (st->vb1 > t) t = st->vb1;
    if (st->o_por1 > t) t = st->o_por1;
    st->tr = t + 1;
}

/* start a new level-histogram window at sample k (used in MODE_HIST and, rolling, in MODE_SLICE) */
static void hist_reset(cvbs_stream_t *st, uint64_t k)
{
    cvs_zero(st->hist, sizeof(st->hist));
    st->hist_cnt = 0;
    st->hist_end = k + ACQ_HIST_N;
}

/* slicer level from the window histogram: 30 % of the way from the sync tip (1.5 % point) to the median */
static float hist_thr(const cvbs_stream_t *st)
{
    uint32_t ta = (uint32_t)((double)st->hist_cnt * 0.015), tb = st->hist_cnt / 2u, acc = 0;
    int ia = -1, ib = 255;
    for (int i = 0; i < 256; i++) {
        acc += st->hist[i];
        if (ia < 0 && acc > ta) ia = i;
        if (acc > tb) { ib = i; break; }
    }
    if (ia < 0) ia = 0;
    double tip = (double)ia - 127.5, med = (double)ib - 127.5;
    return (float)(tip + 0.3 * (med - tip));
}

static void acq_restart(cvbs_stream_t *st, int keep_thr)
{
    st->acq_k = st->acq_k0 = st->valid_from + (uint64_t)st->hb + 1u;
    st->sl_below = 0;
    st->acq_run = 0;
    st->acq_have_prev = 0;
    st->mode = keep_thr ? MODE_SLICE : MODE_HIST;
    hist_reset(st, st->acq_k);
}

static void base_init(cvbs_stream_t *st, uint32_t fs_hz, cvbs_line_fn cb, void *ctx, int32_t click_thr,
                      int32_t jump_thr, double pll_a, double pll_b)
{
    cvs_zero(st, (uint32_t)sizeof(*st));
    if (fs_hz == 0u) fs_hz = 15360000u;
    st->cb = cb;
    st->ctx = ctx;
    st->fs_hz = fs_hz;
    st->click_thr = click_thr;
    st->jump_thr = jump_thr;
    st->pll_a = pll_a;
    st->pll_b = pll_b;
    st->us = (double)fs_hz * 1.0e-6;
    st->W = iround(st->us);
    if (st->W < 2) st->W = 2;
    st->hb = st->W / 2;
    st->vlen = iround((double)fs_hz / 8.0e6);
    if (st->vlen < 1) st->vlen = 1;
    st->vh = st->vlen / 2;
    st->Ln_ntsc = (double)fs_hz / 15734.2657;
    st->Ln_pal = (double)fs_hz / 15625.0;
    st->o_tip0 = (int32_t)(1.0 * st->us);
    st->o_tip1 = (int32_t)(3.5 * st->us);
    st->o_por0 = (int32_t)(5.6 * st->us);
    st->o_por1 = (int32_t)(8.6 * st->us);
    st->wH0 = (int32_t)(3.5 * st->us);
    st->wH1 = (int32_t)(6.5 * st->us) + 1;
    set_std(st, 0);
    st->L = st->Lnom;
    set_line_offsets(st);
    st->lag_min = (int64_t)1 << 62;
    st->lag_max = -((int64_t)1 << 62);
    st->v_seen_fidx = st->last_fidx = st->chk_fidx = -1;
    st->thr_jump = 1;
}

void cvbs_stream_init(cvbs_stream_t *st, uint32_t fs_hz, cvbs_line_fn cb, void *ctx)
{
    base_init(st, fs_hz, cb, ctx, 105 /* 2.6 rad at 127 codes per pi */,
              (int32_t)(CVS_JUMP_RAD * 127.0 / 3.14159265358979 + 0.5), 0.25, 0.02);
}

void cvbs_stream_set_codes_per_pi(cvbs_stream_t *st, uint32_t codes_per_pi)
{
    int32_t t = iround(2.6 * (double)codes_per_pi / 3.14159265358979);
    st->click_thr = t > 126 ? 126 : t;
    st->jump_thr = iround(CVS_JUMP_RAD * (double)codes_per_pi / 3.14159265358979);
}

void cvbs_stream_lane_switch(cvbs_stream_t *st)
{
    /* another antenna has another discriminator scale: forget the level history, keep H/V lock */
    st->lv_n = st->lv_i = 0;
    st->sg_valid = st->sg_n = 0;
    st->thr_jump = 1;
}

/* ---------------- hot loop ---------------- */
static void hot(cvbs_stream_t *st, const int8_t *ph, uint32_t n)
{
    uint32_t P = st->P;
    uint32_t C = st->C;
    int32_t last = st->last;
    const int32_t ct = st->click_thr;
    uint32_t r = (uint32_t)st->pos & CVS_MASK;
    uint32_t *pre = st->pre;
    uint16_t *cpre = st->cpre;
#if CVS_JUMP
    /* jump rule: a step of more than jump_thr from the held value is a click too (a 2-sample click on bright video,
       +pi on +1.3 rad, wraps to -1.84 rad and passes the |code| rule); at most CVS_HOLD_MAX samples in a row, so a
       real step is never held for long */
    const int32_t jt = st->jump_thr;
    int32_t run = st->hold_run;
#endif
    for (uint32_t i = 0; i < n; i++) {
        int32_t c = ph[i];
        int32_t cl = (c > ct) | (c < -ct);
#if CVS_JUMP
        int32_t d = c - last;
        int32_t hj = ((d > jt) | (d < -jt)) & (run < CVS_HOLD_MAX);
        int32_t v = (cl | hj) ? last : c;
        run = (cl | hj) ? run + 1 : 0;
#if CVS_JUMP == 1
        cl |= hj;
#endif
#else
        int32_t v = cl ? last : c;
#endif
        last = v;
        P += (uint32_t)v;
        C += (uint32_t)cl;
        pre[r] = P;
        cpre[r] = (uint16_t)C;
        r = (r + 1u) & CVS_MASK;
    }
    st->P = P;
    st->C = (uint16_t)C;
    st->last = last;
#if CVS_JUMP
    st->hold_run = run;
#endif
    st->pos += n;
}

/* ---------------- tracking ---------------- */
static void sched_edge(cvbs_stream_t *st)
{
    /* the search reads S(k) for k <= E+R and the 1.5 us confirmation, S needs W-hb-1 samples ahead */
    double last = st->E + st->R + 1.5 * st->us + 1.0;
    st->ev_kind = EV_EDGE;
    st->ev_at = (uint64_t)(ifl(last) + (int64_t)(st->W - st->hb) + 2);
}

static void enter_track(cvbs_stream_t *st, double edge, double L)
{
    int pal = dabs((double)st->fs_hz / L - 15625.0) < dabs((double)st->fs_hz / L - 15734.2657);
    if (pal != st->is_pal) { set_std(st, pal); st->v_locked = 0; }
    if (st->have_ref) {
        /* re-lock: project the line counter with the tracked L (the PLL's estimate; the 6-line acquisition L is
           ~1e-4 off, a line of error after 0.5 s). If the new edge is not in line phase with the projection, the
           time base is another one (new source, or drifted too far): drop the V phase and wait for a V. */
        const int settled = st->ls_n >= 2048;
        const double age = edge - st->e_ref;
        const double Lp = settled ? st->L_slow : st->L, q = age / Lp;
        const int64_t n = ifl(q + 0.5);                 /* int64: a long loss of lock must not overflow */
        const double dev = dabs(q - (double)n) * Lp, tol = 8.0 + (settled ? 2.0e-6 : 2.0e-5) * age;
        st->ln_abs = st->ln_ref + n;
        /* tol >= L/4: the projection is too old to tell one line phase from another, so it proves nothing */
        if ((dev > tol || tol >= 0.25 * Lp) && st->v_locked) { st->v_locked = 0; st->s_vdrop++; }
    }
    st->L = st->L_slow = L;
    st->ls_n = 0;
    set_line_offsets(st);
    st->E = st->e_fit = edge;
    st->e_ref = edge;
    st->ln_ref = st->ln_abs;
    st->have_ref = 1;
    st->edge_found = 1;
    st->misses = 0;
    st->n_since = 1;
    st->big_err = 0;
    st->mode = MODE_TRACK;
    st->ev_kind = EV_LINE;
    st->ev_at = (uint64_t)(ifl(edge) + st->tr);
    st->vrun = 0;
    /* (re)lock: the levels may belong to another source or carrier offset now, so the clamp history and the
       tracking threshold start over from this lock's slicer level (same state as at the first lock) */
    st->lv_n = st->lv_i = 0;
    st->sg_valid = st->sg_n = 0;
    st->thr_jump = 1;
    st->good_run = 0;
    st->s_hlocks++;
}

static void do_edge(cvbs_stream_t *st)
{
    const double E = st->E, R = st->R;
    int64_t klo = ifl(E - R) + 1, khi = ifl(E + R) + 1;
    int64_t kmin = (int64_t)(st->valid_from + (uint64_t)st->hb) + 1;
    if (klo < kmin) klo = kmin;
    const int32_t thrS = st->thrS;
    const double conf = 1.5 * st->us;
    double best = 0.0, bd = 1.0e30;
    int found = 0;
    int32_t sp = Sbox(st, (uint64_t)(klo - 1));
    for (int64_t k = klo; k <= khi; k++) {
        int32_t s = Sbox(st, (uint64_t)k);
        if (sp >= thrS && s < thrS) {
            double e = (double)(k - 1) + (double)(sp - thrS) / (double)(sp - s);
            if (Sbox(st, (uint64_t)ifl(e + conf + 0.5)) < thrS) {
                double d = dabs(e - E);
                if (d < bd) { bd = d; best = e; found = 1; }
            }
        }
        sp = s;
    }
    if (found) {
        double err = best - E;
        double L = st->L;
        if (st->n_since >= 8) {
            /* after a gap (>= 8 lines coasted): take the edge, spread the error over the coasted lines, bounded.
               Not after a few missed edges in noise: one false edge there would kick L far off (seen on t_a0c B). */
            st->e_fit = best;
            double dL = 0.5 * err / (double)st->n_since, lim = 0.002 * st->Lnom;
            L += dL < -lim ? -lim : (dL > lim ? lim : dL);
            st->big_err = 0;
        } else if (dabs(err) > 2.0 && ++st->big_err >= 2) {
            st->e_fit = best;                 /* two large errors in a row: the source re-timed, jump */
            st->big_err = 0;
        } else {
            if (dabs(err) <= 2.0) st->big_err = 0;
            st->e_fit = E + st->pll_a * err;
            L += st->pll_b * err;
        }
        st->n_since = 1;
        double lo = 0.97 * st->Lnom, hi = 1.03 * st->Lnom;
        st->L = L < lo ? lo : (L > hi ? hi : L);
        st->misses = 0;
        st->edge_small = dabs(err) <= 2.0;
    } else {
        st->e_fit = E;
        st->edge_small = 0;
        if (st->n_since < (1 << 20)) st->n_since++;
        st->misses++;
        st->s_edge_miss++;
        if (st->misses >= MISS_UNLOCK) {
            /* lost H: re-acquire from here; the line counter is re-projected from e_ref on re-lock */
            st->mode = MODE_SLICE;
            st->acq_k = st->acq_k0 = (uint64_t)ifl(E);
            if (st->acq_k < st->valid_from + (uint64_t)st->hb + 1u) st->acq_k = st->acq_k0 = st->valid_from + (uint64_t)st->hb + 1u;
            st->sl_below = 0;
            st->acq_run = 0;
            st->acq_have_prev = 0;
            st->vrun = 0;
            st->gap_since_v = 1;              /* the time base was lost: the next V may set a new V phase */
            hist_reset(st, st->acq_k);        /* the slicer level is measured again (rolling window) */
            return;
        }
    }
    st->edge_found = found;
    st->ev_kind = EV_LINE;
    st->ev_at = (uint64_t)(ifl(st->e_fit) + st->tr);
}

static int64_t fidx_of(const cvbs_stream_t *st, int64_t ln)
{
    uint64_t f = (uint64_t)ln + st->v_off;
    uint64_t NL = (uint64_t)st->NL;
    return (int64_t)(2u * (f / NL) + ((f % NL) >= (NL + 1u) / 2u));
}

static void v_event(cvbs_stream_t *st, int64_t half_abs)
{
    int64_t ln_v = half_abs >> 1;
    int h = (int)(half_abs & 1);
    const int64_t NL = st->NL;
    int64_t want = h ? (NL - 1) / 2 : 0;                  /* frame line of this V: 0 (field 0) or 262/312 (field 1) */
    uint32_t off = (uint32_t)((((want - ln_v) % NL) + NL) % NL);
    if (!st->v_locked) {
        st->v_off = off;
        st->v_locked = 1;
        st->v_disagree = 0;
    } else if (off == st->v_off) {
        st->v_disagree = 0;
    } else {
        st->v_disagree++;
        if (st->v_disagree >= 2 || st->gap_since_v) {
            st->v_off = off;
            st->v_disagree = 0;
            st->s_vrelocks++;
        } else {
            return;
        }
    }
    st->gap_since_v = 0;
    st->s_vseen++;
    st->v_seen_fidx = fidx_of(st, ln_v + h);
}

static void v_half(cvbs_stream_t *st, int64_t half_abs, int broad)
{
    if (!broad) { st->vrun = 0; return; }
    if (st->vrun == 0) st->vrun_start = half_abs;
    st->vrun++;
    if (st->vrun == V_RUN) v_event(st, st->vrun_start);
}

static void render(cvbs_stream_t *st, double e, float lb, float sh)
{
    const int64_t i0 = ifl(e + st->act0 - st->half) - 1;
    const int32_t span = st->span;
    const uint64_t o_hi = (uint64_t)(st->vlen - st->vh - 1), o_lo = (uint64_t)st->vh + 1u;
    int32_t *vl = st->vl;
    for (int32_t j = 0; j < span; j++) {
        uint64_t k = (uint64_t)(i0 + j);
        vl[j] = (int32_t)(PRE(st, k + o_hi) - PRE(st, k - o_lo));   /* vlen * (video boxcar mean) */
    }
    /* y4 = 2c + cm + cp in units of vlen*65536 codes; pixel = (y - lb) * 102 / sh, rounded, clamped (cvbs_snap) */
    const double gain = 102.0 / (double)sh;
    const int64_t G = (int64_t)(gain * 16384.0 / (double)st->vlen + 0.5);
    const int64_t LB4 = (int64_t)((double)lb * 4.0 * (double)st->vlen * 65536.0 + ((double)lb >= 0 ? 0.5 : -0.5));
    const int32_t Sq = st->step_q, Hq = st->half_q;
    int32_t pq = (int32_t)((e + st->act0 - (double)i0) * 65536.0 + 0.5);
    uint8_t *dst = st->line;
    for (int x = 0; x < CVBS_STREAM_W; x++, pq += Sq) {
        int32_t pm = pq - Hq, pp = pq + Hq;
        int32_t i = pq >> 16, im = pm >> 16, ip = pp >> 16;
        int32_t f = pq & 0xffff, fm = pm & 0xffff, fp = pp & 0xffff;
        /* * 65536, not << 16: vl is negative below blanking and a left shift of a negative int is undefined in C
           (same machine code; |vl| <= 127 * vlen, so the product fits) */
        int32_t c  = vl[i] * 65536 + f * (vl[i + 1] - vl[i]);
        int32_t cm = vl[im] * 65536 + fm * (vl[im + 1] - vl[im]);
        int32_t cp = vl[ip] * 65536 + fp * (vl[ip + 1] - vl[ip]);
        int64_t y4 = 2 * (int64_t)c + (int64_t)cm + (int64_t)cp;
        int64_t v = ((y4 - LB4) * G + ((int64_t)1 << 31)) >> 32;
        v = v < 0 ? 0 : (v > 255 ? 255 : v);
        dst[x] = (uint8_t)v;
    }
}

static void do_line(cvbs_stream_t *st)
{
    uint64_t t0 = cvbs_stream_clock_ns ? cvbs_stream_clock_ns() : 0u;
    const double e = st->e_fit;
    const uint64_t fe = (uint64_t)ifl(e);
    st->s_lines++;
    /* 1. levels and clicks */
    float tip = (float)wsum(st, fe + (uint64_t)st->o_tip0, fe + (uint64_t)st->o_tip1) / (float)(st->o_tip1 - st->o_tip0);
    float por = (float)wsum(st, fe + (uint64_t)st->o_por0, fe + (uint64_t)st->o_por1) / (float)(st->o_por1 - st->o_por0);
    float sh = por - tip;
    int32_t clicks = wclk(st, fe, fe + (uint64_t)st->ce);
    int gate;
    if (st->sg_valid) {
        gate = sh > 0.6f * st->sync_glob && sh < 1.6f * st->sync_glob;
        if (gate && clicks <= LINE_CLICKS_MAX) st->sync_glob += (sh - st->sync_glob) * (1.0f / 32.0f);
    } else {
        gate = sh > 4.0f;
        if (gate && clicks <= LINE_CLICKS_MAX) {
            st->sg_buf[st->sg_n++] = sh;
            if (st->sg_n == 5) { st->sync_glob = median_small(st->sg_buf, 5); st->sg_valid = 1; }
        }
    }
    /* reference for projecting the line counter across a loss of lock: only after 4 confident lines in a row (edge
       found within 2 samples of the prediction, sync height in range, no clicks), so false edges found in noise
       while coasting never move it. The slow mean of L (the PLL's L has ~1e-5 per-line noise) follows the same rule. */
    if (st->edge_small && gate && clicks <= LINE_CLICKS_MAX) {
        if (++st->good_run >= 4) {
            st->e_ref = e;
            st->ln_ref = st->ln_abs;
            st->L_slow += (st->L - st->L_slow) * (1.0 / 1024.0);
            if (st->ls_n < 1000000) st->ls_n++;
        }
    } else {
        st->good_run = 0;
    }
    if (gate) {
        st->lv_por[st->lv_i] = por;
        st->lv_sh[st->lv_i] = sh;
        st->lv_i = st->lv_i + 1 == CVS_LVL_HIST ? 0 : st->lv_i + 1;
        if (st->lv_n < CVS_LVL_HIST) st->lv_n++;
    }
    float lb_m = por, sh_m = sh;
    if (st->lv_n >= 3) {
        float a[CVS_LVL_HIST], b[CVS_LVL_HIST];
        for (int i = 0; i < st->lv_n; i++) { a[i] = st->lv_por[i]; b[i] = st->lv_sh[i]; }
        lb_m = median_small(a, st->lv_n);
        sh_m = median_small(b, st->lv_n);
        /* the slicer level must be steady: at a 24-code sync step one code of threshold moves the edge by ~0.6
           samples, so a per-line threshold shows up as horizontal jitter. Jump once, then follow slowly. */
        float t = lb_m - 0.5f * sh_m;
        if (st->thr_jump) { st->thr = t; st->thr_jump = 0; st->thr_n = 1; }
        else { if (st->thr_n < 64) st->thr_n++; st->thr += (t - st->thr) / (float)st->thr_n; }
        st->thrS = iround((double)st->thr * (double)st->W);
    }
    /* 2. vertical sync: mean of each half-line window against the slicer level */
    {
        float m1 = (float)wsum(st, fe + (uint64_t)st->va0, fe + (uint64_t)st->va1);
        float m2 = (float)wsum(st, fe + (uint64_t)st->vb0, fe + (uint64_t)st->vb1);
        v_half(st, 2 * st->ln_abs, m1 < st->thr * (float)(st->va1 - st->va0));
        v_half(st, 2 * st->ln_abs + 1, m2 < st->thr * (float)(st->vb1 - st->vb0));
    }
    uint64_t t1 = cvbs_stream_clock_ns ? cvbs_stream_clock_ns() : 0u;
    /* 3. placement from the frame line counter */
    if (st->v_locked) {
        const int64_t NL = st->NL;
        int64_t fidx = fidx_of(st, st->ln_abs);
        int64_t rem = (int64_t)(((uint64_t)st->ln_abs + st->v_off) % (uint64_t)NL);
        int field = rem >= (NL + 1) / 2;
        int64_t rin = field ? rem - (NL - 1) / 2 : rem;  /* line within field, V at 0 */
        if (st->last_fidx >= 0 && fidx > st->last_fidx) st->s_fields += (uint64_t)(fidx - st->last_fidx);
        st->last_fidx = fidx;
        if (rin >= 9 && st->chk_fidx != fidx) {
            st->chk_fidx = fidx;
            if (st->v_seen_fidx != fidx) st->s_vmiss++;
        }
        int row = (int)(field ? rem - (NL + 1) / 2 - st->first_active : rem - st->first_active);
        if (row >= 0 && row < st->out_h) {
            uint32_t flags = 0;
            if (st->v_seen_fidx != fidx) flags |= CVBS_LF_FLYWHEEL;
            if (st->after_gap > 0) flags |= CVBS_LF_AFTER_GAP;
            if (clicks > LINE_CLICKS_MAX || !gate || !st->edge_found) flags |= CVBS_LF_NOISY;
            render(st, e, lb_m, sh_m);
            int64_t lag = (int64_t)st->pos - (int64_t)ifl(e + st->L);
            st->last_lag = lag;
            if (lag < st->lag_min) st->lag_min = lag;
            if (lag > st->lag_max) st->lag_max = lag;
            st->lag_sum += lag;
            st->lag_n++;
            st->s_lines_out++;
            if (flags & CVBS_LF_NOISY) st->s_noisy++;
            if (st->cb) st->cb(st->ctx, row, field, st->line, st->base + (uint64_t)ifl(e + 0.5), flags);
        }
    } else {
        st->s_unplaced++;
    }
    if (st->after_gap > 0) st->after_gap--;
    /* 4. next line */
    st->E = st->e_fit + st->L;
    st->ln_abs++;
    sched_edge(st);
    if (cvbs_stream_clock_ns) {
        uint64_t t2 = cvbs_stream_clock_ns();
        st->prof_ns[2] += t1 - t0;
        st->prof_ns[3] += t2 - t1;
    }
}

/* ---------------- acquisition ---------------- */
static int acq_on_h(cvbs_stream_t *st, double fall)
{
    if (st->acq_have_prev) {
        double sp = fall - st->acq_prevH;
        int ok = dabs(sp - st->Ln_ntsc) < 0.03 * st->Ln_ntsc || dabs(sp - st->Ln_pal) < 0.03 * st->Ln_pal;
        if (ok) {
            if (st->acq_run == 0) st->acq_first = st->acq_prevH;
            st->acq_run++;
        } else {
            st->acq_run = 0;
        }
    }
    st->acq_prevH = fall;
    st->acq_have_prev = 1;
    if (st->acq_run >= ACQ_RUN) {
        enter_track(st, fall, (fall - st->acq_first) / (double)st->acq_run);
        return 1;
    }
    return 0;
}

static void acq_scan(cvbs_stream_t *st)
{
    int64_t kmax = (int64_t)st->pos - (int64_t)(st->W - st->hb);
    /* a slicer level that moved by more than ~0.075 rad (3 codes at 127 per pi) is re-adopted while unlocked */
    const float thr_step = (float)st->click_thr * (1.0f / 35.0f);
    for (int64_t k = (int64_t)st->acq_k; k <= kmax; k++) {
        int32_t s = Sbox(st, (uint64_t)k);
        /* level histogram, every 4th sample, in windows of ACQ_HIST_N samples. It keeps running while the slicer
           searches: a threshold from noise (receiver on before the drone) or from the previous source would sit
           outside the sync range of a signal with another carrier offset, and the decoder would never lock. */
        if ((k & 3) == 0) {
            int32_t b = (s + 128 * st->W) / st->W;
            b = b < 0 ? 0 : (b > 255 ? 255 : b);
            st->hist[b]++;
            st->hist_cnt++;
        }
        if ((uint64_t)k + 1u >= st->hist_end) {
            float t = hist_thr(st);
            hist_reset(st, (uint64_t)k + 1u);
            if (st->mode == MODE_HIST) {
                st->thr = t;
                st->thrS = iround((double)st->thr * (double)st->W);
                st->mode = MODE_SLICE;
                st->sl_below = 0;
                st->sl_prev = s;
                st->acq_k0 = (uint64_t)k + 1u;
                continue;
            }
            if (dabs((double)(t - st->thr)) >= (double)thr_step) {
                /* new level: forget the H run; treat the current sample as inside a pulse whose start was not
                   seen (its rising edge fails the width test), so no edge mixes the two thresholds */
                st->thr = t;
                st->thrS = iround((double)st->thr * (double)st->W);
                st->acq_run = 0;
                st->acq_have_prev = 0;
                st->sl_below = 1;
                st->sl_fall_k = (uint64_t)k + (1u << 30);
                st->s_thr_redo++;
            }
        } else if (st->mode == MODE_HIST) {
            continue;
        }
        int below = s < st->thrS;
        if (below && !st->sl_below) {
            st->sl_fall = ((uint64_t)k > st->acq_k0 && st->sl_prev != s)
                              ? (double)(k - 1) + (double)(st->sl_prev - st->thrS) / (double)(st->sl_prev - s)
                              : (double)k;
            st->sl_fall_k = (uint64_t)k;
        } else if (!below && st->sl_below && (uint64_t)k > st->acq_k0) {
            int32_t w = (int32_t)((uint64_t)k - st->sl_fall_k);
            if (w >= st->wH0 && w <= st->wH1 && acq_on_h(st, st->sl_fall)) {
                st->acq_k = (uint64_t)k + 1u;
                return;
            }
        }
        st->sl_below = below;
        st->sl_prev = s;
    }
    if (kmax + 1 > (int64_t)st->acq_k) st->acq_k = (uint64_t)(kmax + 1);
}

static void run_events(cvbs_stream_t *st)
{
    for (;;) {
        if (st->mode == MODE_TRACK) {
            if (st->pos < st->ev_at) return;
            if (st->ev_kind == EV_EDGE) {
                uint64_t t0 = cvbs_stream_clock_ns ? cvbs_stream_clock_ns() : 0u;
                do_edge(st);
                if (cvbs_stream_clock_ns) st->prof_ns[1] += cvbs_stream_clock_ns() - t0;
            } else {
                do_line(st);
            }
        } else {
            uint64_t t0 = cvbs_stream_clock_ns ? cvbs_stream_clock_ns() : 0u;
            acq_scan(st);
            if (cvbs_stream_clock_ns) st->prof_ns[4] += cvbs_stream_clock_ns() - t0;
            if (st->mode != MODE_TRACK) return;
        }
    }
}

/* first sample, or a full restart: internal index 0 = sample_index sidx */
static void start_at(cvbs_stream_t *st, uint64_t sidx)
{
    st->started = 1;
    st->base = sidx;
    st->pos = st->valid_from = 0u;
    st->pre[CVS_MASK] = st->P;                       /* prefix sum "before" internal index 0 */
    st->cpre[CVS_MASK] = st->C;
    acq_restart(st, 0);
}

/* backwards jump or a forward jump > CVS_RESTART_FRAMES: start over at O(1) cost, keeping the configuration and
   the counters (H, V and the levels are measured again; the old line counter means nothing for this time base) */
static void restart(cvbs_stream_t *st, uint64_t sidx)
{
    cvbs_line_fn cb = st->cb;
    void *ctx = st->ctx;
    uint32_t fs = st->fs_hz;
    int32_t ct = st->click_thr, jt = st->jump_thr;
    double a = st->pll_a, b = st->pll_b;
    uint64_t k[14] = { st->s_lines_out, st->s_fields, st->s_vseen, st->s_vmiss, st->s_gaps + 1u, st->s_noisy,
                       st->s_unplaced, st->s_hlocks, st->s_vrelocks, st->s_edge_miss, st->s_lines, st->s_thr_redo,
                       st->s_vdrop, st->s_restarts + 1u };
    base_init(st, fs, cb, ctx, ct, jt, a, b);
    st->s_lines_out = k[0]; st->s_fields = k[1]; st->s_vseen = k[2]; st->s_vmiss = k[3]; st->s_gaps = k[4];
    st->s_noisy = k[5]; st->s_unplaced = k[6]; st->s_hlocks = k[7]; st->s_vrelocks = k[8]; st->s_edge_miss = k[9];
    st->s_lines = k[10]; st->s_thr_redo = k[11]; st->s_vdrop = k[12]; st->s_restarts = k[13];
    start_at(st, sidx);
}

static void handle_gap(cvbs_stream_t *st, uint64_t sidx_abs)
{
    /* internal index of the new data; wraps to a huge value when sidx_abs < base (treated as a huge jump) */
    const uint64_t sidx = sidx_abs - st->base;
    const double lim = (double)CVS_RESTART_FRAMES * (double)st->NL * st->L;
    if (sidx < st->pos || (double)(sidx - st->pos) > lim) {
        /* time went backwards, or a jump so long (or a garbage index) that the line counter cannot be carried
           across it: skipping it line by line would cost time in proportion to the jump */
        restart(st, sidx_abs);
        return;
    }
    st->s_gaps++;
    st->pos = st->valid_from = sidx;
    st->pre[(sidx - 1u) & CVS_MASK] = st->P;
    st->cpre[(sidx - 1u) & CVS_MASK] = st->C;
    st->gap_since_v = 1;
    st->after_gap = 3;
    st->vrun = 0;
    if (st->mode == MODE_TRACK) {
        if (st->ev_kind == EV_LINE) {        /* that line is incomplete: drop it */
            st->E = st->e_fit + st->L;
            st->ln_abs++;
        }
        /* at most CVS_RESTART_FRAMES * NL (+1) passes: the jump is bounded above */
        const double need = (double)(sidx + (uint64_t)st->hb) + 2.0 + st->R;
        while (st->E - st->R < need) {
            st->E += st->L;
            st->ln_abs++;
            if (st->n_since < (1 << 20)) st->n_since++;
        }
        sched_edge(st);
    } else {
        acq_restart(st, st->mode == MODE_SLICE);
    }
}

void cvbs_stream_feed(cvbs_stream_t *st, const int8_t *ph, uint32_t n, uint64_t sample_index)
{
    if (n == 0u) return;
    if (!st->started) start_at(st, sample_index);
    else if (sample_index - st->base != st->pos) handle_gap(st, sample_index);
    uint32_t i = 0;
    while (i < n) {
        uint64_t lim = st->pos + (uint64_t)(n - i);
        if (lim > st->pos + 4096u) lim = st->pos + 4096u;
        if (st->mode == MODE_TRACK) {
            if (st->ev_at > st->pos && st->ev_at < lim) lim = st->ev_at;
        } else if (lim > st->pos + 1024u) {
            lim = st->pos + 1024u;
        }
        uint32_t m = (uint32_t)(lim - st->pos);
        if (st->mode == MODE_TRACK && st->ev_at <= st->pos) m = 0;
        if (m) {
            uint64_t t0 = cvbs_stream_clock_ns ? cvbs_stream_clock_ns() : 0u;
            hot(st, ph + i, m);
            if (cvbs_stream_clock_ns) st->prof_ns[0] += cvbs_stream_clock_ns() - t0;
            i += m;
        }
        run_events(st);
    }
}

void cvbs_stream_get_stats(const cvbs_stream_t *st, cvbs_stream_stats_t *out)
{
    out->samples = st->started ? st->base + st->pos : 0u;   /* absolute index of the next sample, not a count */
    out->lines_out = st->s_lines_out;
    out->fields = st->s_fields;
    out->vsync_seen = st->s_vseen;
    out->vsync_missed_flywheel = st->s_vmiss;
    out->gaps = st->s_gaps;
    out->lines_noisy = st->s_noisy;
    out->locked = (st->mode == MODE_TRACK && st->v_locked) ? 1u : 0u;
    out->is_pal = (uint32_t)st->is_pal;
    out->line_samples = (float)st->L;
}
