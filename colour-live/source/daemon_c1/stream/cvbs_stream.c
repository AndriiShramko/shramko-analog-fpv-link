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
/* issue #92 option 2: CVS_NEON 1 = NEON path of colour_render (gather, comb + demod, boxcar). Off by default: with 0
   the decoder is byte for byte the one of PR #93. Measured offline (colour-live/tools/colour_bench/): -53 % A55
   cycles per row in a Cortex-A55 pipeline model of the executed instructions, and closer to a double-precision
   recomputation of the same filter than the scalar loop (0.15 % of the Cb,Cr bytes off by 1, against 16 % off by
   up to 2: the scalar loop's running float pixel position drifts up to 0.005 samples, 0.4 deg of subcarrier). */
#ifndef CVS_NEON
#define CVS_NEON 0
#endif
#if (CVS_NEON + 0) && defined(__aarch64__)   /* "+ 0": an empty -DCVS_NEON= means off, not a syntax error */
#include <arm_neon.h>
#define CVS_USE_NEON 1
#else
#define CVS_USE_NEON 0
#endif

#ifndef CVS_JUMP
#define CVS_JUMP 0           /* click jump rule: 0 off, 1 hold + count as click, 2 hold only */
#endif
#ifndef CVS_JUMP_RAD
#define CVS_JUMP_RAD 1.9     /* jump rule threshold, rad per sample step */
#endif
#define CVS_HOLD_MAX 3       /* longest run of held samples the jump rule may cause */
#ifndef CVS_RELOCK_LREF
#define CVS_RELOCK_LREF 1             /* re-lock projection with the L saved at the last confident line (0 = PLL's current L) */
#endif
#define CVS_STD_LINES 64     /* confident lines whose mean L confirms or switches the standard (r4 F1) */
#ifndef CVS_D2_NOTCH
#define CVS_D2_NOTCH 0       /* r4: 1 = notch at the subcarrier alias when fsc > fs/2 (D2); measured, not kept */
#endif
#ifndef CVS_HOLE_V2
#define CVS_HOLE_V2 1        /* r4 F5: 1 = a record hole no longer lets the next disagreeing V re-phase at once */
#endif
#ifndef CVS_EDGE_AFTER_GAP
#define CVS_EDGE_AFTER_GAP 0 /* r4: 1 = search the first edge whose prediction is in the new data (window clipped) */
#endif
#ifndef CVS_LOCKED_FIELD_H
#define CVS_LOCKED_FIELD_H 20  /* r5 A1: measured H edges that make a field a locked field */
#endif
/* r5 A2 (T1 click trial), bits: 1 = median3 despiker on the clamped codes (a sample further than CVS_DESPIKE_RAD from
   the median of itself and its two neighbours is replaced by that median; idea: AnalG3N, MIT, own code); 2 = the hold
   window follows the levels, [tip - m, white + m] inside the fixed +-2.6 rad (idea: C5VRX D32-R2 asymmetric window,
   own code). 0 = the fixed symmetric rule only. */
#ifndef CVS_CLICK
#define CVS_CLICK 0
#endif
#ifndef CVS_HOT_NEON
#define CVS_HOT_NEON 0       /* r10: NEON 16-sample prefix-sum block in hot() (aarch64 only; byte-equal output) */
#endif
#if (CVS_HOT_NEON + 0) && defined(__aarch64__) && !(CVS_CLICK) && !(CVS_JUMP)
#if !CVS_USE_NEON
#include <arm_neon.h>
#endif
#define CVS_X_HOT 1
#else
#define CVS_X_HOT 0
#endif
#ifndef CVS_LUMA_FIR_NEON
#define CVS_LUMA_FIR_NEON 1  /* r10 luma FIR: 1 = NEON taps loop on aarch64 (same bytes as the scalar loop), 0 = scalar */
#endif
#if (CVS_LUMA_FIR + 0) && (CVS_LUMA_FIR_NEON + 0) && defined(__aarch64__)
#include <arm_neon.h>
#define CVS_LU_NEON 1
#else
#define CVS_LU_NEON 0
#endif
#ifndef CVS_DESPIKE_RAD
#define CVS_DESPIKE_RAD 1.45 /* 59 codes at 127 per pi (49 / 73 = 1.2 / 1.8 rad) */
#endif
#ifndef CVS_WIN_M_RAD
#define CVS_WIN_M_RAD 0.3
#endif
/* r5 A3 (T2): after CVS_STD_LINES confident lines since the lock the H PLL uses the finer gains (triversity's e/8 once
   the line lock is full); every (re)lock starts again with pll_a / pll_b */
#ifndef CVS_PLL_ADAPT
#define CVS_PLL_ADAPT 1      /* kept (r5): t_a0c B edge residual 0.42 -> 0.32 samples, fades re-lock faster */
#endif
#ifndef CVS_PLL_A2
#define CVS_PLL_A2 0.125
#endif
#ifndef CVS_PLL_B2
#define CVS_PLL_B2 0.01      /* 0.02 measured: t_a0c B 0.40 only (-5 %) */
#endif

uint64_t (*cvbs_stream_clock_ns)(void) = 0;
uint32_t cvbs_stream_r7 = 0;   /* round 7 robustness bits (CVS_R7_*, cvbs_stream_impl.h), read at init / restart */
uint32_t cvbs_stream_colour = 0;   /* 2026-12-12: NTSC chroma stage (st->uv), read at init / restart; fs >= 10 MS/s */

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

#if (CVS_LUMA_FIR + 0)
/* r10 luma FIR (CVS_R7_LUMAFIR): on only at 15.36 MS/s, the one rate its taps were designed for. At any other rate
   (D2 7.68 MS/s, 30.72) render() keeps the old 8 MHz boxcar + half-subcarrier comb. */
static inline int lu_on(const cvbs_stream_t *st) { return (st->r7 & CVS_R7_LUMAFIR) && st->fs_hz == 15360000u; }
/* filtered samples per line: pixel 639 sits below 3 + 639 * step from the first, and reads one sample after it */
static inline int32_t lu_n(const cvbs_stream_t *st) { return (int32_t)(639.0 * st->step) + 6; }
#endif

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
    /* r4: CVS_D2_NOTCH 1 puts the notch on the subcarrier as sampled (PAL 4.43 MHz aliases to 3.246 MHz at
       7.68 MS/s, ABS8-D2). Measured (stream/laneA/test_d2_notch.c) and not kept: the residue is set by the lerp-based
       notch itself (full rate, notch exactly at fsc, still leaves ~10 codes rms per volt of chroma), so the alias
       notch cuts it only 2-14 % while the 2 MHz luma response drops 41 %. */
    const double fsc = pal ? 4433618.75 : 3579545.45;
    double fa = CVS_D2_NOTCH ? dabs(fsc - fs * (double)(int64_t)(fsc / fs + 0.5)) : fsc;
    if (fa < 0.01 * fs) fa = fsc;
    st->half = 0.5 * fs / fa;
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
#if (CVS_LUMA_FIR + 0)
    if (st->fs_hz == 15360000u) {   /* render_fir's last sample is i0 + n - 1 + K with i0 <= floor(e) + (int)act0 - 1.
                                       At 15.36 MS/s r_fir is 1 (NTSC) / 0 (PAL) below r_render, so t does not change
                                       (no line delay, and the same with the bit off); kept as a guard. Not r7-gated:
                                       base_init calls this before it reads cvbs_stream_r7. */
        int32_t r_fir = (int32_t)st->act0 + lu_n(st) + CVS_LU_K - 1;
        if (r_fir > t) t = r_fir;
    }
#endif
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

/* the acquisition scan starts over at valid_from (run state only; the level window is not touched) */
static void acq_rewind(cvbs_stream_t *st)
{
    st->acq_k = st->acq_k0 = st->valid_from + (uint64_t)st->hb + 1u;
    st->sl_below = 0;
    st->acq_run = 0;
    st->acq_have_prev = 0;
}

static void acq_restart(cvbs_stream_t *st, int keep_thr)
{
    acq_rewind(st);
    st->mode = keep_thr ? MODE_SLICE : MODE_HIST;
    hist_reset(st, st->acq_k);
}

static void colour_init(cvbs_stream_t *st);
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
    st->lf_fidx = -1;
    st->r7 = cvbs_stream_r7;
    if (st->r7 & CVS_R7_FLY) st->r7 |= CVS_R7_VPAT;   /* r8: flywheel H only together with VPAT */
    st->clp_ok = 0;
    colour_init(st);
}

/* click-rule scale (r5): despiker gate, window margin; the window starts as the fixed rule */
static void set_click_cfg(cvbs_stream_t *st, int32_t cpp)
{
    st->cpp = cpp;
    st->ds_gate = iround(CVS_DESPIKE_RAD * (double)cpp / 3.14159265358979);
    st->win_m = iround(CVS_WIN_M_RAD * (double)cpp / 3.14159265358979);
    st->win_lo = -st->click_thr;
    st->win_hi = st->click_thr;
}

void cvbs_stream_init(cvbs_stream_t *st, uint32_t fs_hz, cvbs_line_fn cb, void *ctx)
{
    base_init(st, fs_hz, cb, ctx, 105 /* 2.6 rad at 127 codes per pi */,
              (int32_t)(CVS_JUMP_RAD * 127.0 / 3.14159265358979 + 0.5), 0.25, 0.02);
    set_click_cfg(st, 127);
}

void cvbs_stream_set_codes_per_pi(cvbs_stream_t *st, uint32_t codes_per_pi)
{
    int32_t t = iround(2.6 * (double)codes_per_pi / 3.14159265358979);
    st->click_thr = t > 126 ? 126 : t;
    st->jump_thr = iround(CVS_JUMP_RAD * (double)codes_per_pi / 3.14159265358979);
    set_click_cfg(st, (int32_t)codes_per_pi);
}

void cvbs_stream_lane_switch(cvbs_stream_t *st)
{
    /* another antenna has another discriminator scale: forget the level history, keep H/V lock */
    st->lv_n = st->lv_i = 0;
    st->sg_valid = st->sg_n = 0;
    st->thr_jump = 1;
    st->win_lo = -st->click_thr;
    st->win_hi = st->click_thr;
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
#if CVS_CLICK & 2
    const int32_t wlo = st->win_lo, whi = st->win_hi;   /* set per line from the levels (do_line) */
    (void)ct;
#endif
#if CVS_CLICK & 1
    /* despiker: sample i decides sample i-1 (median of i-2, i-1, i) and corrects its prefix sum in place. No event
       reads the newest sample (edge and line events end >= 2 samples before ev_at, acq_scan stops 1 early), so the
       correction never changes data an event has used: the output stays independent of the chunking. */
    const int32_t g = st->ds_gate;
    int32_t p2 = st->last2;
    uint32_t nv = st->ds_n;
#endif
    for (uint32_t i = 0; i < n; i++) {
#if CVS_X_HOT
        /* r10 HOT_NEON (sync/latency review, 2026-12-14): 16 samples at a time when the ring index is 16-aligned and
           none of the 16 is a click. The prefix sum is an exact int16 scan (16 codes of |c| <= 127, at most 2032),
           widened to int32 and added to P (mod 2^32, like the scalar adds); C does not change inside such a block.
           |c| > ct on vqabs matches the scalar (c > ct) | (c < -ct): ct <= 126 (click_set), and vqabs(-128) = 127.
           A block with any click goes through the scalar body. Output is byte-equal to the scalar loop. */
        if ((r & 15u) == 0u && i + 16u <= n) {
            const int8x16_t c16 = vld1q_s8(ph + i);
            const uint8x16_t clk = vcgtq_s8(vqabsq_s8(c16), vdupq_n_s8((int8_t)ct));
            if (vmaxvq_u8(clk) == 0u) {
                const int16x8_t z = vdupq_n_s16(0);
                int16x8_t lo = vmovl_s8(vget_low_s8(c16)), hi = vmovl_high_s8(c16);
                lo = vaddq_s16(lo, vextq_s16(z, lo, 7)); hi = vaddq_s16(hi, vextq_s16(z, hi, 7));
                lo = vaddq_s16(lo, vextq_s16(z, lo, 6)); hi = vaddq_s16(hi, vextq_s16(z, hi, 6));
                lo = vaddq_s16(lo, vextq_s16(z, lo, 4)); hi = vaddq_s16(hi, vextq_s16(z, hi, 4));
                hi = vaddq_s16(hi, vdupq_laneq_s16(lo, 7));
                const int32x4_t Pv = vdupq_n_s32((int32_t)P);
                vst1q_s32((int32_t *)pre + r, vaddw_s16(Pv, vget_low_s16(lo)));
                vst1q_s32((int32_t *)pre + r + 4, vaddw_high_s16(Pv, lo));
                vst1q_s32((int32_t *)pre + r + 8, vaddw_s16(Pv, vget_low_s16(hi)));
                vst1q_s32((int32_t *)pre + r + 12, vaddw_high_s16(Pv, hi));
                const uint16x8_t Cv = vdupq_n_u16((uint16_t)C);
                vst1q_u16(cpre + r, Cv);
                vst1q_u16(cpre + r + 8, Cv);
                P += (uint32_t)(int32_t)vgetq_lane_s16(hi, 7);
                last = vgetq_lane_s8(c16, 15);
                r = (r + 16u) & CVS_MASK;
                i += 15u;
                continue;
            }
        }
#endif
        int32_t c = ph[i];
#if CVS_CLICK & 2
        int32_t cl = (c > whi) | (c < wlo);
#else
        int32_t cl = (c > ct) | (c < -ct);
#endif
#if CVS_CLICK & 1
        int32_t v = cl ? last : c;
        if (nv >= 2u) {
            int32_t mx = p2 > v ? p2 : v, mn = p2 < v ? p2 : v;
            int32_t med = last > mx ? mx : (last < mn ? mn : last);
            int32_t dd = last - med;
            if (dd > g || dd < -g) {
                P += (uint32_t)(med - last);
                pre[(r - 1u) & CVS_MASK] = P;
                if (cl) v = med;
                last = med;
                st->s_despiked++;
            }
        } else {
            nv++;
        }
        p2 = last;
#elif CVS_JUMP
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
#if CVS_CLICK & 1
    st->last2 = p2;
    st->ds_n = nv;
#endif
    st->pos += n;
}

/* ---------------- tracking ---------------- */
#ifndef CVS_GAPW_R
#define CVS_GAPW_R 0.42      /* bars lane: CVS_R7_GAPW window after a hole, in lines (half-line pulses lie at 0.5) */
#endif
static void sched_edge(cvbs_stream_t *st)
{
    /* the search reads S(k) for k <= E+R and the 1.5 us confirmation, S needs W-hb-1 samples ahead
       (GAPW: the first edge after a hole searches +-CVS_GAPW_R L, so it waits for that much data) */
    const double R = ((st->r7 & CVS_R7_GAPW) && st->after_gap == 3) ? CVS_GAPW_R * st->L : st->R;
    double last = st->E + R + 1.5 * st->us + 1.0;
    st->ev_kind = EV_EDGE;
    st->ev_at = (uint64_t)(ifl(last) + (int64_t)(st->W - st->hb) + 2);
}

static int pal_of_L(const cvbs_stream_t *st, double L)
{
    return dabs((double)st->fs_hz / L - 15625.0) < dabs((double)st->fs_hz / L - 15734.2657);
}

static void enter_track(cvbs_stream_t *st, double edge, double L)
{
    int pal = pal_of_L(st, L), same = 0;
    int64_t n = 0;
    if (st->have_ref) {
        /* re-lock: project the line counter with the line length saved at the last confident line (L_ref, r4 F3:
           the PLL's current L has been pushed off by false edges in the fade that lost H, and the 6-line
           acquisition L is ~1e-4 off, a line of error after 0.5 s). If the new edge is not in line phase with the
           projection, the time base is another one (new source, or drifted too far): drop the V phase. */
        const int settled = st->ls_n >= 2048;
        const double age = edge - st->e_ref;
        const double Lp = settled ? st->L_slow : (CVS_RELOCK_LREF ? st->L_ref : st->L), q = age / Lp;
        n = ifl(q + 0.5);                               /* int64: a long loss of lock must not overflow */
        const double dev = dabs(q - (double)n) * Lp, tol = 8.0 + (settled ? 2.0e-6 : 2.0e-5) * age;
        /* tol >= L/4: the projection is too old to tell one line phase from another, so it proves nothing */
        same = !(dev > tol || tol >= 0.25 * Lp);
    }
    /* same time base and a standard confirmed by the tracked L (r4 F1): the same source, so the 6-line estimate
       (noisy after a fade) must not flip the standard */
    if (same && st->std_ok) pal = st->is_pal;
    st->std_ok &= same;
    if (pal != st->is_pal) { set_std(st, pal); st->v_locked = 0; }
    if (st->have_ref) {
        st->ln_abs = st->ln_ref + n;
        if (!same && st->v_locked) { st->v_locked = 0; st->s_vdrop++; }
        /* r7 VPAT: the re-lock is in line phase with the projection, so the V rhythm still holds: the next single
           disagreeing V must not re-phase it as after a real hole */
        if (same && (st->r7 & CVS_R7_VPAT)) st->gap_since_v = 0;
    }
    if (st->have_unlock) {
        const double d = (edge - st->unlock_e) / L;
        if (d > 0.0) st->s_acq_lines += (uint64_t)d;
        st->have_unlock = 0;
    }
    st->v_pend = 0;
    if (!same) st->L_ref = L;
    st->std_n = 0;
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
    st->v_armed = 0;
    /* (re)lock: the levels may belong to another source or carrier offset now, so the clamp history and the
       tracking threshold start over from this lock's slicer level (same state as at the first lock) */
    st->lv_n = st->lv_i = 0;
    st->sg_valid = st->sg_n = 0;
    st->thr_jump = 1;
    st->win_lo = -st->click_thr;             /* r5: the click window follows this lock's levels again */
    st->win_hi = st->click_thr;
    st->good_run = 0;
    st->s_hlocks++;
}

static void do_edge(cvbs_stream_t *st)
{
    const int gw = (st->r7 & CVS_R7_GAPW) && st->after_gap == 3;   /* the first edge after a hole */
    const double E = st->E, R = gw ? CVS_GAPW_R * st->L : st->R;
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
    int near = 0;
    if (found && st->misses >= MISS_UNLOCK) {
        /* r7 COAST past 16 misses (only reachable with the bit set): a noise edge anywhere within +-R must neither
           reset the miss count nor move the phase. Only CVS_COAST_CONF edges in a row at the projected line phase
           resume H on the same time base (the line counter ran on, so nothing to re-project); anything else counts
           as a miss, and the 48th unlocks so that enter_track's projection check decides */
        near = dabs(best - E) <= CVS_COAST_TOL;
        if (!near) st->coast_conf = 0;
        if (!near || ++st->coast_conf < CVS_COAST_CONF) found = 0;
    }
    if (found) {
        double err = best - E;
        if (st->misses >= MISS_UNLOCK) {
            st->coast_conf = 0;
            if (st->have_unlock) {
                const double d = (best - st->unlock_e) / st->L;
                if (d > 0.0) st->s_acq_lines += (uint64_t)d;
                st->have_unlock = 0;
            }
        }
        double L = st->L;
        if (gw) {
            /* GAPW: the hole's length was off by err; the source did not re-time, so L stays */
            st->e_fit = best;
            st->big_err = 0;
        } else if (st->n_since >= 8) {
            /* after a gap (>= 8 lines coasted): take the edge, spread the error over the coasted lines, bounded.
               Not after a few missed edges in noise: one false edge there would kick L far off (seen on t_a0c B). */
            st->e_fit = best;
            double dL = 0.5 * err / (double)st->n_since, lim = 0.002 * st->Lnom;
            L += dL < -lim ? -lim : (dL > lim ? lim : dL);
            st->big_err = 0;
        } else if (dabs(err) > 2.0 && ++st->big_err >= ((st->r7 & CVS_R7_FLY) ? CVS_FLY_N : 2)) {
            st->e_fit = best;                 /* two large errors in a row: the source re-timed, jump */
            st->big_err = 0;
        } else if ((st->r7 & CVS_R7_FLY) && dabs(err) > 2.0) {
            st->e_fit = E;                    /* r8 flywheel: an unconfirmed large error is not followed (the line is
                                                 drawn on the PLL prediction, L untouched) */
        } else {
            if (dabs(err) <= 2.0) st->big_err = 0;
            double ga = st->pll_a, gb = st->pll_b;
#if CVS_PLL_ADAPT
            if (st->std_n >= CVS_STD_LINES) { ga = CVS_PLL_A2; gb = CVS_PLL_B2; }
#endif
            st->e_fit = E + ga * err;
            L += gb * err;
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
        if (st->misses == 0) st->miss_gap = st->after_gap > 0;
        if (!near) st->coast_conf = 0;
        st->misses++;
        st->s_edge_miss++;
        if (st->misses == MISS_UNLOCK) {      /* H lost (with COAST: decoding stops here, see do_line) */
            st->s_hlost++;
            if (st->miss_gap) st->s_hlost_gap++;
#if CVS_AAMP
            st->acc_n = 0;                    /* H lost: the burst level after re-lock is seeded again */
#endif
            st->have_unlock = 1;
            st->unlock_e = E;
        }
        if (st->misses >= (((st->r7 & CVS_R7_COAST) && st->std_ok) ? 48 : MISS_UNLOCK)) {
            st->coast_conf = 0;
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

static void v_event(cvbs_stream_t *st, int64_t half_abs, int checked)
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
    } else if ((st->r7 & CVS_R7_VPAT) && !checked) {
        st->v_pend = 1;                                   /* r7: decided at the end of this broad run (v_half) */
        st->v_pend_half = half_abs;
        return;
    } else if (st->r7 & CVS_R7_VPAT) {
        /* r7: a whole broad run at another phase; adopt it after a hole / an unprojected loss, or when it is the
           second such run in a row at the same new phase (an agreeing V in between resets the count) */
        if (st->gap_since_v || (st->v_disagree >= 1 && off == st->v_pend_off)) {
            st->v_off = off;
            st->v_disagree = 0;
            st->s_vrelocks++;
        } else {
            st->v_disagree = 1;
            st->v_pend_off = off;
            return;
        }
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
    /* a broad run counts only when its start was seen: after a hole or a lock inside the V interval the run would
       start mid-interval, and with gap_since_v set that wrong V phase was adopted at once (round 3, A-2) */
    if (!broad) {
        if (st->v_pend) {
            /* r7 VPAT: a real V interval has 6 (NTSC) / 5 (PAL) broad half-lines between equalising pulses; dark
               picture under a slicer left high by an APL step gives longer runs */
            st->v_pend = 0;
            if (st->vrun >= V_RUN && st->vrun <= (st->is_pal ? 6 : 7)) v_event(st, st->v_pend_half, 1);
            else st->s_vfalse++;
        }
        st->vrun = 0;
        st->v_armed = 1;
        return;
    }
    if (!st->v_armed) return;
    if (st->vrun == 0) st->vrun_start = half_abs;
    st->vrun++;
    if (st->vrun == V_RUN) v_event(st, st->vrun_start, 0);
}

#if (CVS_LUMA_FIR + 0)
/* r10 luma FIR, 13 taps, symmetric, Q15, the outer taps pre-doubled: h[0] centre, h[t] = 2 * tap(+-t), so that
   y = h0 * x + sum_t h[t] * (x(-t) + x(+t)) / 2. Noise-weighted design S_K6_fp1.4 (DSP review 2026-12-14), DC gain
   (7596 + 13311 + 8748 + 3865 + 559 - 714 - 597) / 32768 = 1 exactly. */
static const int16_t lu_h[CVS_LU_K + 1] = { 7596, 13311, 8748, 3865, 559, -714, -597 };
#if !CVS_LU_NEON
/* round(a * b / 2^15) as AArch64 SQRDMULH computes it; |a| <= 127 * 64 here, so it never saturates */
static inline int32_t lu_mul(int32_t a, int32_t b) { return (2 * a * b + 0x8000) >> 16; }
#endif

/* Luma of one line through the 13-tap FIR. Fixed point: x = clamped code * 64 (int16), y = FIR(x) (int16, codes * 64),
   pixel = lerp(y) at the same pixel grid as render(). Bounds: |x| <= 8128, sum |h| / 32768 < 1.1, so y and the
   accumulation fit int16 with no saturation; the pair (x(-t) + x(+t)) / 2 is exact (x is a multiple of 64). The NEON
   loop (SQRDMULH, SHADD, ADD) therefore gives the same bytes as the scalar one. The filter is zero-phase: pixel x is
   the luma at e + act0 + x * step, where colour_render samples its chroma. The old boxcar averaged codes k-1 and k, so
   its luma sat half a sample (0.4 px) later; the FIR picture is 0.4 px left of the old one. Last sample read:
   i0 + n + 5, which set_line_offsets covers (no added line delay). */
static void render_fir(cvbs_stream_t *st, double e, float lb, float sh)
{
    const int K = CVS_LU_K;
    const int64_t i0 = ifl(e + st->act0) - 2;            /* lu_y[j] = filtered sample at i0 + j */
    const int32_t n = lu_n(st);
    const int32_t n8 = (n + 7) & ~7;                      /* NEON blocks of 8; lu_x is zero past the last real sample */
    int16_t *xb = st->lu_x;                               /* xb[m] = code(i0 - K + m) * 64 */
    const int32_t nx = n + 2 * K;
    int32_t m = 0;
#if CVS_LU_NEON
    const uint32_t r0 = (uint32_t)(uint64_t)(i0 - K - 1) & CVS_MASK;
    if (r0 + (uint32_t)nx + 1u <= CVS_RING) {            /* no ring wrap: 8 codes per step from the prefix sums */
        const uint32_t *p = st->pre + r0;
        for (; m + 8 <= nx; m += 8) {
            const uint32x4_t a = vsubq_u32(vld1q_u32(p + m + 1), vld1q_u32(p + m));
            const uint32x4_t b = vsubq_u32(vld1q_u32(p + m + 5), vld1q_u32(p + m + 4));
            /* low 16 bits << 6 == (int16_t)(code * 64), as the scalar loop below */
            vst1q_s16(xb + m, vshlq_n_s16(vreinterpretq_s16_u16(vcombine_u16(vmovn_u32(a), vmovn_u32(b))), 6));
        }
    }
#endif
    uint32_t pp = PRE(st, (uint64_t)(i0 - K - 1 + m));
    for (; m < nx; m++) {
        const uint32_t pc = PRE(st, (uint64_t)(i0 - K + m));
        xb[m] = (int16_t)((int32_t)(pc - pp) * 64);
        pp = pc;
    }
    for (m = nx; m < n8 + 2 * K; m++) xb[m] = 0;
    const int16_t *x = xb + K;
    int16_t *y = st->lu_y;
#if CVS_LU_NEON
    for (int32_t j = 0; j < n8; j += 8) {
        int16x8_t acc = vqrdmulhq_n_s16(vld1q_s16(x + j), lu_h[0]);
        for (int t = 1; t <= K; t++)
            acc = vaddq_s16(acc, vqrdmulhq_n_s16(vhaddq_s16(vld1q_s16(x + j - t), vld1q_s16(x + j + t)), lu_h[t]));
        vst1q_s16(y + j, acc);
    }
#else
    for (int32_t j = 0; j < n; j++) {
        int32_t acc = lu_mul(x[j], lu_h[0]);
        for (int t = 1; t <= K; t++) acc += lu_mul((x[j - t] + x[j + t]) >> 1, lu_h[t]);
        y[j] = (int16_t)acc;
    }
#endif
    /* pixel = (y / 64 - lb) * 102 / sh, rounded, clamped: c in codes * 2^22, G = gain * 2^16 */
    const double gain = 102.0 / (double)sh;
    const int64_t G = (int64_t)(gain * 65536.0 + 0.5);
    const int64_t LB = (int64_t)((double)lb * 64.0 * 65536.0 + ((double)lb >= 0 ? 0.5 : -0.5));
    const int32_t Sq = st->step_q;
    int32_t pq = (int32_t)((e + st->act0 - (double)i0) * 65536.0 + 0.5);
    uint8_t *dst = st->line;
    for (int xx = 0; xx < CVBS_STREAM_W; xx++, pq += Sq) {
        const int32_t i = pq >> 16, f = pq & 0xffff;
        const int32_t c = y[i] * 65536 + f * (y[i + 1] - y[i]);   /* |y| < 2^14: fits int32 */
        int64_t v = (((int64_t)c - LB) * G + ((int64_t)1 << 37)) >> 38;
        v = v < 0 ? 0 : (v > 255 ? 255 : v);
        dst[xx] = (uint8_t)v;
    }
}
#endif

static void render(cvbs_stream_t *st, double e, float lb, float sh)
{
#if (CVS_LUMA_FIR + 0)
    if (lu_on(st)) { render_fir(st, e, lb, sh); return; }
#endif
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

/* ---------------- colour: NTSC chroma stage (2026-12-12, brief stream/BRIEF-colour-port-2026-12-12.md) ----------------
 * Runs only with cvbs_stream_colour = 1 at fs >= 10 MS/s (st->colour): the burst PLL on every decoded line (VBI too, so
 * it is locked before row 0), the chroma of every delivered row into st->uv. Nothing here touches the luma path. */
/* Ported from AnalG3N v9.1 sdr/fm_cvbs_demod.c (c) AnalG3N contributors (yi5), GPL-3.0-or-later */
#define CVS_PI_F      3.14159265358979323846f
#define CVS_TWO_PI_F  6.28318530717958647692f
#define CVS_INV2PI_F  0.15915494309189533577f
#define CVS_HALF_PI_F 1.57079632679489661923f
#define CVS_TWO_PI_D  6.283185307179586476925286766559
#ifndef CVS_UV_GAIN
#define CVS_UV_GAIN 1.272f   /* extra chroma gain on top of AnalG3N's: 75 % NTSC colour bars with a 20 IRE burst
                                (gen_bars_ph --full --cbars) decode at BT.601 nominal saturation (bars_check.py).
                                2026-12-14: 1.285 -> 1.272 with the flat-top burst amplitude (colour_init): the old
                                38-sample window read the hard-gated synthetic burst 1.0 % high (2 fsc image), the
                                28-sample one does not; the same 1.00 with --burst-rise 0.5 and --burst-at 5.6 */
#endif
#ifndef CVS_ACC_MIN
#define CVS_ACC_MIN 0.25f    /* ACC floor (AnalG3N: 0.85), see the ACC block */
#endif
#ifndef CVS_ACC_NTSC
#define CVS_ACC_NTSC 1       /* ACC (0.15 / pll_amp) on NTSC too (AnalG3N applies it to PAL only) */
#endif
#ifndef CVS_D2_COLOUR
#define CVS_D2_COLOUR 0      /* 1 = allow the chroma stage at the 7.68 MS/s pair-averaged (D2) live rate (colour_init's
                                gate becomes >= 7, not >= 10 MS/s) and apply the D2 chroma gain below. Default 0 keeps the
                                >= 10 MS/s gate and the daemon build byte-identical.
                                At D2 the burst-amplitude ACC (acc_mul = 0.15 / pll_amp) DOES undo the burst's own
                                cos(pi*fsc/fs_full)=0.744 droop (acc_mul rises x1.384, unclamped), but it CANNOT see the
                                extra near-Nyquist loss the comb (+-1/2 subcarrier) and 7-tap boxcar put on the active
                                chroma at fsc=0.93x Nyquist. Measured end-to-end (qemu replay of 75% bars, 3 ways):
                                D2 saturation is 0.565x the 15.36 full-rate reference -- hue correct, no false chroma,
                                just ~44% too low. So an explicit rate-conditional gain is required; gate-only alone
                                ships washed-out colour. Feasibility + measurement: docs/reports/20-colour/d2-live-feasibility.md */
#endif
#ifndef CVS_D2_CHROMA_GAIN
#define CVS_D2_CHROMA_GAIN 1.77f  /* = 1 / 0.565, the measured D2 (<10 MS/s) chroma deficit vs the 15.36 full rate; brings
                                     the D2 saturation back to the full-rate reference. Empirical, like CVS_UV_GAIN. */
#endif
static inline float cvs_sqrtf(float x)
{
    if (x <= 0.0f) return 0.0f;
#if defined(__aarch64__)
    float r;
    __asm__("fsqrt %s0, %s1" : "=w"(r) : "w"(x));
    return r;
#else
    union { float f; uint32_t u; } v = { x };
    v.u = 0x5f3759dfu - (v.u >> 1);
    float inv = v.f;
    inv = inv * (1.5f - 0.5f * x * inv * inv);
    inv = inv * (1.5f - 0.5f * x * inv * inv);
    return x * inv;
#endif
}
static inline double cvs_wrap_2pi_d(double x)
{
    int64_t k = (int64_t)(x * 0.15915494309189533576888376337251);
    x -= (double)k * CVS_TWO_PI_D;
    if (x < 0.0) x += CVS_TWO_PI_D;
    else if (x >= CVS_TWO_PI_D) x -= CVS_TWO_PI_D;
    return x;
}
static inline double cvs_sin_d(double x)
{
    x = cvs_wrap_2pi_d(x);
    if (x > 3.14159265358979323846) x -= CVS_TWO_PI_D;
    int neg = 0;
    if (x < 0.0) { x = -x; neg = 1; }
    if (x > 1.57079632679489661923) x = 3.14159265358979323846 - x;
    double x2 = x * x;
    double r = x * (1.0 + x2 * (-1.0/6.0 + x2 * (1.0/120.0 + x2 * (-1.0/5040.0 + x2 * (1.0/362880.0)))));
    return neg ? -r : r;
}
static inline double cvs_cos_d(double x) { return cvs_sin_d(x + 1.57079632679489661923); }
static inline float cvs_atan2f(float y, float x)
{
    float ax = x < 0.0f ? -x : x, ay = y < 0.0f ? -y : y;
    float mn = ax < ay ? ax : ay, mx = ax > ay ? ax : ay;
    if (mx < 1e-12f) return 0.0f;
    float a = mn / mx, s = a * a;
    float r = ((-0.0464964749f * s + 0.15931422f) * s - 0.327622764f) * s * a + a;
    if (ay > ax) r = CVS_HALF_PI_F - r;
    if (x < 0.0f) r = CVS_PI_F - r;
    if (y < 0.0f) r = -r;
    return r;
}
static inline float cvs_sinf(float x)
{
    float k = (float)(int)(x * CVS_INV2PI_F + (x >= 0.0f ? 0.5f : -0.5f));
    x -= k * CVS_TWO_PI_F;
    const float B = 4.0f / CVS_PI_F, C = -4.0f / (CVS_PI_F * CVS_PI_F);
    float y = B * x + C * x * (x < 0.0f ? -x : x);
    return 0.225f * (y * (y < 0.0f ? -y : y) - y) + y;
}
static inline float cvs_cosf(float x) { return cvs_sinf(x + CVS_HALF_PI_F); }
/* end of the ported helpers */

/* subcarrier phase of absolute sample A (exact: fsc / fs = sc_p / sc_q, so a 2^62 index costs no precision) */
static inline double sc_phase(const cvbs_stream_t *st, uint64_t A)
{
    return CVS_TWO_PI_D * (double)(((A % st->sc_q) * st->sc_p) % st->sc_q) / (double)st->sc_q;
}

static void uv_grey(cvbs_stream_t *st)
{
    volatile uint8_t *u = st->uv;                    /* volatile: never turned into a memset call */
    for (int i = 0; i < CVBS_STREAM_W; i++) u[i] = 128u;
    st->uv_on = 0;
}

static void colour_init(cvbs_stream_t *st)
{
#if (CVS_D2_COLOUR + 0)
    st->colour = (cvbs_stream_colour != 0u && st->fs_hz >= 7000000u) ? 1u : 0u;
#else
    st->colour = (cvbs_stream_colour != 0u && st->fs_hz >= 10000000u) ? 1u : 0u;
#endif
    uint64_t a = 315000000ull, b = 88ull * (uint64_t)st->fs_hz, x = a, y = b;   /* NTSC fsc = 315 / 88 MHz */
    while (y) { uint64_t t = x % y; x = y; y = t; }
    st->sc_p = a / x;
    st->sc_q = b / x;
    st->w_sc = CVS_TWO_PI_D * (double)st->sc_p / (double)st->sc_q;
    st->cb0 = (int32_t)(5.3 * st->us);
    st->cb1 = (int32_t)(7.8 * st->us);
    /* 2026-12-14: ACC takes the burst amplitude of its flat top. On s8_1 / s8_6 (demod/data) the burst, in this
       decoder's own coordinates (from floor(edge)), has its 50 % points at 5.55 and 8.05 us with 0.3 us edges (10-90),
       so the 5.3 .. 7.8 window read it 12-14 % low and ACC (0.15 / pll_amp) over-saturated real colour by 14-16 %.
       gen_bars_ph's hard 5.3 .. 7.8 gate hid it. ca0 .. ca1 = 89 .. 117 at 15.36 MS/s lies inside the flat top of both
       the measured burst and a nominal 5.3 .. 7.8 one with 0.3 us edges; 28 samples = 13.05 half subcarrier cycles
       (the 2 fsc image of the correlation nearly cancels). Only ACC uses it, through the coherent ratio c_shp (see
       colour_burst): the PLL phase, its amplitude, the killer and c_sat keep the whole window as before, so cb_mid
       in colour_render is unchanged and the killer behaves the same on noise. */
    st->ca0 = (int32_t)(5.8 * st->us);
    st->ca1 = (int32_t)(7.625 * st->us);
    uv_grey(st);
}

/* Per decoded line: burst correlation on the back porch, burst PLL with crystal-drift tracking, hysteresis killer.
 * blank / sh: this line's blank level and sync height (codes); gate: sync height in range; clicks: FM clicks. */
static void colour_burst(cvbs_stream_t *st, uint64_t fe, float blank, float sh, int gate, int32_t clicks)
{
    st->c_use = 0;
    if (st->is_pal) { st->c_init = 0; st->c_active = 0; return; }     /* NTSC only (our cameras) */
    float cr = (float)clicks / (float)(st->ce > 0 ? st->ce : 1);
    st->click_rate += (cr - st->click_rate) * 0.0625f;
    float video_span = 2.5f * sh;                                       /* 40 IRE sync -> 100 IRE span */
    if (video_span < 1.0f) video_span = 1.0f;
    const float inv_video_span = 1.0f / video_span;
    st->c_inv_span = inv_video_span;
    /* Ported from AnalG3N v9.1 sdr/fm_cvbs_demod.c (c) AnalG3N contributors (yi5), GPL-3.0-or-later */
    const double w_sc_d = st->w_sc;
    /* three runs of one loop: cb0 .. ca0, the flat top ca0 .. ca1 (its own sums, for ACC), ca1 .. cb1 */
    const uint64_t k0 = fe + (uint64_t)st->cb0, k1 = fe + (uint64_t)st->cb1;
    const uint64_t kb[4] = { k0, fe + (uint64_t)st->ca0, fe + (uint64_t)st->ca1, k1 };
    float acc_c = 0.0f, acc_s = 0.0f, fa_c = 0.0f, fa_s = 0.0f;
    int cn = 0;
    double ph0 = sc_phase(st, st->base + k0);
    float c_osc = (float)cvs_cos_d(ph0), s_osc = (float)cvs_sin_d(ph0);
    float c_stp = (float)cvs_cos_d(w_sc_d), s_stp = (float)cvs_sin_d(w_sc_d);
    for (int r = 0; r < 3; r++) {
        float r_c = 0.0f, r_s = 0.0f;
        for (uint64_t k = kb[r]; k < kb[r + 1]; k++) {
            float v = ((float)(int32_t)(PRE(st, k) - PRE(st, k - 1u)) - blank) * inv_video_span;
            r_c += v * c_osc;
            r_s += v * s_osc;
            float nc_ = c_osc * c_stp - s_osc * s_stp;
            s_osc = c_osc * s_stp + s_osc * c_stp;
            c_osc = nc_;
            cn++;
        }
        if (r == 1) { fa_c = r_c; fa_s = r_s; }
        acc_c += r_c;
        acc_s += r_s;
    }
    if (cn <= 8) return;
    /* 2 * mean(v * exp(-j * ph)) = (c_re, c_im) */
    float c_re = (2.0f * acc_c) / (float)cn;
    float c_im = (-2.0f * acc_s) / (float)cn;
    float amp = cvs_sqrtf(c_re * c_re + c_im * c_im);
    if (amp > 0.022f && amp < 0.65f) {
        /* flat-top / whole-window ratio for ACC only, coherent: E[Re(f c*)] / E[|c|^2]. On a real burst it is the
           envelope loss of the whole window (s8_1 / s8_6: 1.14); on noise alone it is 1 (f is part of c), so the PLL,
           the killer and c_sat keep AnalG3N's whole-window amplitude and behave exactly as before. */
        const float na = (float)(st->ca1 - st->ca0), f_re = (2.0f * fa_c) / na, f_im = (-2.0f * fa_s) / na;
        st->c_shp_n += 0.03125f * ((f_re * c_re + f_im * c_im) - st->c_shp_n);
        st->c_shp_d += 0.03125f * ((c_re * c_re + c_im * c_im) - st->c_shp_d);
        if (!st->c_init) {
            st->pll_c = c_re;
            st->pll_s = c_im;
            st->inst_amp = amp;
            st->fsc_dphi = 0.0f;
            st->c_init = 1;
#if CVS_AAMP
            st->acc_n = 0;                    /* seeded by the first gated line below, not by this ungated one */
#endif
        } else {
            st->inst_amp = 0.80f * st->inst_amp + 0.20f * amp;
            /* Advance PLL phasor by tracked crystal drift (rad/line) */
            float cd = cvs_cosf(st->fsc_dphi), sd = cvs_sinf(st->fsc_dphi);
            float rot_c = st->pll_c * cd - st->pll_s * sd;
            float rot_s = st->pll_c * sd + st->pll_s * cd;
            float u_re = c_re, u_im = c_im;
            float err = cvs_atan2f(u_im * rot_c - u_re * rot_s, u_re * rot_c + u_im * rot_s);
            float abs_err = err < 0.0f ? -err : err;
            if (abs_err > 1.6f && amp > 0.055f) {
                /* Sudden phase jump (e.g. DMA overrun skip): fast re-acquire */
                st->pll_c = 0.45f * rot_c + 0.55f * u_re;
                st->pll_s = 0.45f * rot_s + 0.55f * u_im;
            } else {
#if CVS_AAMP
                {   /* ACC amplitude: this burst projected on the predicted PLL direction (noise adds no bias). Only
                       on gated lines near the PLL phase: in the V interval a few lines pass the amplitude test with
                       sync-pulse energy in the window (gate 0, phase anywhere); ungated, clean bars read 1.02 at the
                       top of the field. */
                    const float r2 = rot_c * rot_c + rot_s * rot_s;
                    /* seeding (acc_n < CVS_AAMP_SEED) only once the PLL phase has settled: at re-lock the first
                       lines project on a still-wrong direction and read low (58 % on the first line after H loss) */
                    if (gate && st->misses <= 2 && abs_err < (st->acc_n < CVS_AAMP_SEED ? CVS_AAMP_SEED_ERR : 1.0f)
                        && r2 > 1e-12f) {
                        const float pa = (u_re * rot_c + u_im * rot_s) / cvs_sqrtf(r2);
                        /* running mean over the first gated lines (seed and re-seed), then the IIR */
                        const float g = st->acc_n < CVS_AAMP_SEED ? 1.0f / (float)(st->acc_n + 1) : CVS_AAMP_G;
                        st->acc_amp += g * (pa - st->acc_amp);
                        if (st->acc_n < CVS_AAMP_SEED) st->acc_n++;
                        st->acc_gap = 0;
                    }
                }
#endif
                if (abs_err < 1.0f) {
                    st->fsc_dphi += 0.08f * err;
                    if (st->fsc_dphi >  0.25f) st->fsc_dphi =  0.25f;
                    if (st->fsc_dphi < -0.25f) st->fsc_dphi = -0.25f;
                }
                /* Coherent IIR integration across ~5 lines (+7 dB burst SNR) */
                st->pll_c = 0.78f * rot_c + 0.22f * u_re;
                st->pll_s = 0.78f * rot_s + 0.22f * u_im;
            }
        }
    } else if (st->c_init) {
        /* Coast smoothly across noisy or VBI lines without dropping hue */
        float cd = cvs_cosf(st->fsc_dphi), sd = cvs_sinf(st->fsc_dphi);
        float rot_c = st->pll_c * cd - st->pll_s * sd;
        float rot_s = st->pll_c * sd + st->pll_s * cd;
        st->pll_c = 0.93f * rot_c;
        st->pll_s = 0.93f * rot_s;
    }
#if CVS_AAMP
    /* no gated burst for CVS_AAMP_GAP lines (longer than a V interval): the level may have changed (camera or VTX
       power cycle, another VTX), so the next gated lines seed it again instead of a slow IIR re-lock */
    if (st->acc_gap < CVS_AAMP_GAP) { if (++st->acc_gap == CVS_AAMP_GAP) st->acc_n = 0; }
#endif
    if (!st->c_init) return;
    float pll_amp = cvs_sqrtf(st->pll_c * st->pll_c + st->pll_s * st->pll_s);
    /* Phase coherence |E[c]| / E[|c|]: real burst >0.55, white noise ~0.25-0.38. */
    float b_coh = pll_amp / (st->inst_amp + 1e-5f);
    const int hc = st->click_rate > 0.08f;
    float coh_on = hc ? 0.62f : 0.46f, coh_off = hc ? 0.48f : 0.34f, amp_on = hc ? 0.036f : 0.022f;
    /* Hysteretic color killer gated by BOTH amplitude AND inter-line phase coherence */
    if (!st->c_active && pll_amp > amp_on && b_coh > coh_on) st->c_active = 1;
    else if (st->c_active && (pll_amp < 0.015f || b_coh < coh_off)) st->c_active = 0;
    /* Mute chroma on unlocked / noisy lines to prevent false rainbow confetti */
    if (st->c_active && pll_amp > 1e-5f && gate && st->misses <= 2) {
        float inv_p = 1.0f / pll_amp;
        /* Burst is at 180 deg (-U axis), so ref = -pll / |pll| */
        st->ref_c = -st->pll_c * inv_p;
        st->ref_s = -st->pll_s * inv_p;
        float sat = (pll_amp - 0.015f) / 0.024f;
        if (sat > 1.0f) sat = 1.0f;
        if (sat < 0.0f) sat = 0.0f;
        if (hc && b_coh < 0.65f) {          /* Only attenuate chroma if coherence is weak under severe clipping */
            float att = 1.0f - (st->click_rate - 0.08f) * 4.0f;
            if (att < 0.25f) att = 0.25f;
            sat *= att;
        }
        st->c_sat = sat;
        if (sat > 0.05f) st->c_use = 1;
    }
}

#if !CVS_USE_NEON
static inline float cvs_lerp(const float *x, float p)
{
    int i = (int)p;
    return x[i] + (p - (float)i) * (x[i + 1] - x[i]);
}
static inline uint8_t cvs_u8(float v)
{
    int iv = (int)(v + 0.5f);
    return (uint8_t)(iv < 0 ? 0 : (iv > 255 ? 255 : iv));
}
#endif

/* Per delivered row: comb (c_diff = raw - avg at +-half a subcarrier cycle), synchronous demod against the drift-
 * corrected LO referenced to the burst PLL, 7-tap boxcar on I/Q, BT.601, 320 Cb,Cr pairs on the luma pixel grid. */
static void colour_render(cvbs_stream_t *st, double e)
{
    if (!st->c_use) { uv_grey(st); return; }
    const int64_t ifl0 = ifl(e + st->act0 - st->half) - 1;    /* render's first sample */
    const int64_t i0 = ifl0 - 1;
    const int32_t n = st->span + 1;                              /* last sample read = render's last (no new data) */
    float *xr = st->cx;
#if CVS_USE_NEON
    const uint32_t r_g = (uint32_t)(uint64_t)(i0 - 1) & CVS_MASK;
    if (r_g + (uint32_t)n + 1u <= CVS_RING) {          /* span does not wrap the ring: contiguous NEON pass */
        const uint32_t *p_g = st->pre + r_g;
        int32_t j = 0;
        for (; j + 4 <= n; j += 4) {
            uint32x4_t d = vsubq_u32(vld1q_u32(p_g + j + 1), vld1q_u32(p_g + j));
            vst1q_f32(xr + j, vcvtq_f32_s32(vreinterpretq_s32_u32(d)));
        }
        for (; j < n; j++) xr[j] = (float)(int32_t)(p_g[j + 1] - p_g[j]);
    } else
#endif
    for (int32_t j = 0; j < n; j++) {
        uint64_t k = (uint64_t)(i0 + j);
        xr[j] = (float)(int32_t)(PRE(st, k) - PRE(st, k - 1u));
    }
    /* Ported from AnalG3N v9.1 sdr/fm_cvbs_demod.c (c) AnalG3N contributors (yi5), GPL-3.0-or-later */
    float pll_amp_now = cvs_sqrtf(st->pll_c * st->pll_c + st->pll_s * st->pll_s);
    float acc_mul = 1.0f;
#if CVS_ACC_NTSC
    /* Automatic Color Control (ACC): normalize chroma gain by measured burst amplitude (nominal 0.15 of 100-IRE span) */
    /* 2026-12-14: the burst amplitude of the flat top (colour_burst's c_shp ratio, 1 on noise, clamped 0.8 .. 1.6) */
    float shp = st->c_shp_d > 1e-9f ? st->c_shp_n / st->c_shp_d : 1.0f;
    if (shp < 0.8f) shp = 0.8f;
    if (shp > 1.6f) shp = 1.6f;
#if CVS_AAMP
    if ((st->r7 & CVS_R7_AAMP) && st->acc_n > 0) pll_amp_now = st->acc_amp;   /* CVS_AAMP: the projected burst amplitude; not seeded yet: the PLL's */
#endif
    acc_mul = (pll_amp_now > 0.025f) ? (0.15f / (pll_amp_now * shp)) : 1.0f;
    /* colour lane 12.12: floor 0.85 -> CVS_ACC_MIN. Our burst on a standard 20 IRE synthetic signal reads 0.188 here,
       so AnalG3N's floor left ACC pinned and the saturation followed the VTX deviation; with the floor lowered the
       chroma is normalised by the burst, so saturation = chroma / burst ratio (research/colour-live-2026-12-12). */
    if (acc_mul < CVS_ACC_MIN) acc_mul = CVS_ACC_MIN;
    if (acc_mul > 2.40f) acc_mul = 2.40f;
#endif
#if (CVS_D2_COLOUR + 0)
    /* D2 (<10 MS/s) only: multiply in the measured near-Nyquist chroma deficit (the comb+boxcar loss the ACC cannot
       see). At the full rate (>=10 MS/s) the factor is 1.0, so that path is numerically unchanged. */
    const float c_gain = 2.35f * st->c_sat * acc_mul * (st->fs_hz < 10000000u ? CVS_D2_CHROMA_GAIN : 1.0f);
#else
    const float c_gain = 2.35f * st->c_sat * acc_mul;
#endif
    const double w_sc = st->w_sc, w_sc_eff = w_sc + (double)st->fsc_dphi / st->Ln_ntsc;
    const double cb_mid = 6.55 * st->us;                         /* from floor(edge), as the burst window */
    const double fp0 = e - (double)i0 + st->act0;                /* pixel 0 in xr[] coordinates */
    const double dph_px = w_sc_eff * st->step;
    const float osc_dc = (float)cvs_cos_d(dph_px), osc_ds = (float)cvs_sin_d(dph_px);
    double ph_init = sc_phase(st, st->base + (uint64_t)i0) + w_sc * fp0 +
                     (w_sc_eff - w_sc) * ((e - (double)ifl(e)) + st->act0 - cb_mid);
    float c0 = (float)cvs_cos_d(ph_init), s0 = (float)cvs_sin_d(ph_init);
    const float c_scale = 0.5f * c_gain * st->c_inv_span;
    float lo_re =  (c0 * st->ref_c - s0 * st->ref_s) * c_scale;
    float lo_im = -(s0 * st->ref_c + c0 * st->ref_s) * c_scale;
    float *const u_raw = st->cu + 3, *const v_raw = st->cv + 3;
    const float half = (float)st->half, step = (float)st->step;
#if CVS_USE_NEON
    /* comb + demod, 4 pixels per step: pixel x at fp0 + x * step (no running sum), each two-tap interpolation reads
       xr[i], xr[i+1] with one LD2 lane load, LO in 4 lanes advanced by conj(z)^4. */
    {
        float lr[4], li[4];
        lr[0] = lo_re; li[0] = lo_im;
        for (int l = 1; l < 4; l++) {
            lr[l] = lr[l - 1] * osc_dc + li[l - 1] * osc_ds;
            li[l] = li[l - 1] * osc_dc - lr[l - 1] * osc_ds;
        }
        float32x4_t vr = vld1q_f32(lr), vi = vld1q_f32(li);
        const float32x4_t c4 = vdupq_n_f32((float)cvs_cos_d(4.0 * dph_px)), s4 = vdupq_n_f32((float)cvs_sin_d(4.0 * dph_px));
        const float32x4_t vstep = vdupq_n_f32(step), vhf = vdupq_n_f32(half), vfp0 = vdupq_n_f32((float)fp0);
        const float32x4_t four = vdupq_n_f32(4.0f), halfv = vdupq_n_f32(0.5f);
        static const float lane0[4] = {0.0f, 1.0f, 2.0f, 3.0f};
        float32x4_t vx = vld1q_f32(lane0);
#define CVS_LD2(q, iv, l) q = vld2q_lane_f32(xr + vgetq_lane_s32(iv, l), q, l)
        for (int x = 0; x < CVBS_STREAM_W; x += 4, vx = vaddq_f32(vx, four)) {
            const float32x4_t p = vaddq_f32(vfp0, vmulq_f32(vx, vstep));
            const float32x4_t pm = vsubq_f32(p, vhf), pp = vaddq_f32(p, vhf);
            const int32x4_t i = vcvtq_s32_f32(p), im = vcvtq_s32_f32(pm), ip = vcvtq_s32_f32(pp);
            const float32x4_t z = vdupq_n_f32(0.0f);
            float32x4x2_t q0 = {{z, z}}, qm = q0, qp = q0;
            CVS_LD2(q0, i, 0);  CVS_LD2(q0, i, 1);  CVS_LD2(q0, i, 2);  CVS_LD2(q0, i, 3);
            CVS_LD2(qm, im, 0); CVS_LD2(qm, im, 1); CVS_LD2(qm, im, 2); CVS_LD2(qm, im, 3);
            CVS_LD2(qp, ip, 0); CVS_LD2(qp, ip, 1); CVS_LD2(qp, ip, 2); CVS_LD2(qp, ip, 3);
            const float32x4_t raw = vfmaq_f32(q0.val[0], vsubq_f32(p, vcvtq_f32_s32(i)), vsubq_f32(q0.val[1], q0.val[0]));
            const float32x4_t a = vfmaq_f32(qm.val[0], vsubq_f32(pm, vcvtq_f32_s32(im)), vsubq_f32(qm.val[1], qm.val[0]));
            const float32x4_t b = vfmaq_f32(qp.val[0], vsubq_f32(pp, vcvtq_f32_s32(ip)), vsubq_f32(qp.val[1], qp.val[0]));
            const float32x4_t c = vfmsq_f32(raw, halfv, vaddq_f32(a, b));
            vst1q_f32(u_raw + x, vmulq_f32(c, vr));
            vst1q_f32(v_raw + x, vmulq_f32(c, vi));
            const float32x4_t nr = vfmaq_f32(vmulq_f32(vr, c4), vi, s4);
            vi = vfmsq_f32(vmulq_f32(vi, c4), vr, s4);
            vr = nr;
        }
#undef CVS_LD2
    }
#else
    float fpos = (float)fp0;
    for (int x = 0; x < CVBS_STREAM_W; x++, fpos += step) {
        float raw = cvs_lerp(xr, fpos);
        float avg_pn = 0.5f * (cvs_lerp(xr, fpos - half) + cvs_lerp(xr, fpos + half));
        float c_diff = raw - avg_pn;
        u_raw[x] = c_diff * lo_re;
        v_raw[x] = c_diff * lo_im;
        float next_re = lo_re * osc_dc + lo_im * osc_ds;
        lo_im         = lo_im * osc_dc - lo_re * osc_ds;
        lo_re         = next_re;
    }
#endif
    /* O(1) zero-phase symmetric 7-tap running boxcar chroma LPF */
    float *const u_pad = st->cu, *const v_pad = st->cv;
    u_pad[0] = u_pad[1] = u_pad[2] = u_raw[0];
    v_pad[0] = v_pad[1] = v_pad[2] = v_raw[0];
    u_raw[CVBS_STREAM_W] = u_raw[CVBS_STREAM_W + 1] = u_raw[CVBS_STREAM_W + 2] = u_raw[CVBS_STREAM_W - 1];
    v_raw[CVBS_STREAM_W] = v_raw[CVBS_STREAM_W + 1] = v_raw[CVBS_STREAM_W + 2] = v_raw[CVBS_STREAM_W - 1];
#if !CVS_USE_NEON
    float usum = u_pad[0] + u_pad[1] + u_pad[2] + u_pad[3] + u_pad[4] + u_pad[5] + u_pad[6];
    float vsum = v_pad[0] + v_pad[1] + v_pad[2] + v_pad[3] + v_pad[4] + v_pad[5] + v_pad[6];
#endif
    /* BT.601: AnalG3N's uf / vf are NTSC U = 0.492 (B-Y), V = 0.877 (R-Y) (b = y + 2.032 u, r = y + 1.140 v); full-range
       Cb = 128 + 255 * 0.564 (B-Y) = 128 + 255 * 1.1467 u, Cr = 128 + 255 * 0.713 (R-Y) = 128 + 255 * 0.8131 v. The 1/7
       of the boxcar and the pair average are folded in. */
    const float ku = 255.0f * 1.14673f * CVS_UV_GAIN / 14.0f, kv = 255.0f * 0.81312f * CVS_UV_GAIN / 14.0f;
    uint8_t *uv = st->uv;
#if CVS_USE_NEON
    /* 8 pairs per step: with E[j] = pad[2j], O[j] = pad[2j+1] (LD2), the pair at x = 2j sums
       E[j] + 2 (O[j] + E[j+1] + O[j+1] + E[j+2] + O[j+2] + E[j+3]) + O[j+3]; cvs_u8 as +0.5, truncate, saturate. */
    {
        const float32x4_t vku = vdupq_n_f32(ku), vkv = vdupq_n_f32(kv), c128 = vdupq_n_f32(128.0f);
        const float32x4_t h = vdupq_n_f32(0.5f), two = vdupq_n_f32(2.0f);
#define CVS_BOX(pad, j) ({ float32x4x2_t a0 = vld2q_f32((pad) + 2 * (j)), a1 = vld2q_f32((pad) + 2 * (j) + 2), \
                                a2 = vld2q_f32((pad) + 2 * (j) + 4), a3 = vld2q_f32((pad) + 2 * (j) + 6); \
            float32x4_t in_ = vaddq_f32(vaddq_f32(vaddq_f32(a0.val[1], a1.val[0]), vaddq_f32(a1.val[1], a2.val[0])), \
                                        vaddq_f32(a2.val[1], a3.val[0])); \
            vfmaq_f32(vaddq_f32(a0.val[0], a3.val[1]), two, in_); })
#define CVS_Q(k, sum) vqmovun_s32(vcvtq_s32_f32(vaddq_f32(vaddq_f32(c128, vmulq_f32(k, sum)), h)))
        for (int j = 0; j < CVBS_STREAM_W / 2; j += 8) {
            uint8x8x2_t w;
            w.val[0] = vqmovn_u16(vcombine_u16(CVS_Q(vku, CVS_BOX(u_pad, j)), CVS_Q(vku, CVS_BOX(u_pad, j + 4))));
            w.val[1] = vqmovn_u16(vcombine_u16(CVS_Q(vkv, CVS_BOX(v_pad, j)), CVS_Q(vkv, CVS_BOX(v_pad, j + 4))));
            vst2_u8(uv + 2 * j, w);
        }
#undef CVS_BOX
#undef CVS_Q
    }
#else
    for (int x = 0; x < CVBS_STREAM_W; x += 2) {
        float u2 = usum, v2 = vsum;
        usum += u_pad[x + 7] - u_pad[x];
        vsum += v_pad[x + 7] - v_pad[x];
        u2 += usum; v2 += vsum;
        if (x + 8 < CVBS_STREAM_W + 6) { usum += u_pad[x + 8] - u_pad[x + 1]; vsum += v_pad[x + 8] - v_pad[x + 1]; }
        uv[x] = cvs_u8(128.0f + ku * u2);
        uv[x + 1] = cvs_u8(128.0f + kv * v2);
    }
#endif
    st->uv_on = 1;
    st->s_colour_rows++;
}

/* r4 F1: the standard from the tracked line length. The 6-line acquisition estimate can pick NTSC for a PAL source
   in noise, and the +-3 % L clamp then lets the wrong standard track it for the whole lock (drone window 1:
   dec_std=NTSC on a 50 Hz camera, the 525-line counter re-phased at every true V, top third in shifted bands).
   After CVS_STD_LINES confident lines the mean of the PLL's L confirms the standard or switches it; a switch drops
   the V phase (the other standard's line counter means nothing) and starts the count again. */
static void std_check(cvbs_stream_t *st)
{
    if (st->std_n == 0) st->std_L = st->L;
    st->std_L += (st->L - st->std_L) * (1.0 / 16.0);
    if (++st->std_n < CVS_STD_LINES) return;
    st->std_n = CVS_STD_LINES;
    const int pal = pal_of_L(st, st->std_L);
    if (pal == st->is_pal) { st->std_ok = 1; return; }
    set_std(st, pal);
    set_line_offsets(st);
    st->v_locked = 0;
    st->v_disagree = 0;
    st->v_seen_fidx = st->last_fidx = st->chk_fidx = -1;
    st->std_n = 0;
    st->std_ok = 0;
    st->s_std_switch++;
}

static void do_line(cvbs_stream_t *st)
{
    if (st->misses >= MISS_UNLOCK) {
        /* r7 COAST past 16 misses (H lost, coasting at the projected phase for a resume): the line period is
           counted, nothing is decoded and V detection is off (a broad run must be seen from its start after H
           resumes), as in MODE_SLICE without the COAST bit */
        st->vrun = 0;
        st->v_armed = 0;
        st->v_pend = 0;
        st->good_run = 0;
        if (st->after_gap > 0) st->after_gap--;
        st->E = st->e_fit + st->L;
        st->ln_abs++;
        sched_edge(st);
        return;
    }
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
        std_check(st);
        if (++st->good_run >= 4) {
            st->e_ref = e;
            st->ln_ref = st->ln_abs;
            st->L_ref = st->L;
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
    if ((st->r7 & CVS_R7_RELEVEL) && gate && st->sg_valid && st->lv_n >= 3 && !st->thr_jump) {
        /* r7: this line's own slicer level against the slicer. An AC-coupled VTX moves blank and tip together with
           the APL (window 2: up to ~2 MHz against a 1.45 MHz sync); the 9-line median and the 1/64 follower need
           ~64 lines, and the edge search misses 16 lines before that. Two gated lines in a row more than a quarter
           sync height away, on the same side, re-take the level from this line at once. */
        const float d = (por - 0.5f * sh) - st->thr, q = 0.25f * st->sync_glob, sg = d > 0.0f ? 1.0f : -1.0f;
        if ((d > q || d < -q) && (st->lvl_far == 0 || sg == st->lvl_far_t)) {
            st->lvl_far_t = sg;
            if (++st->lvl_far >= 2) {
                for (int i = 0; i < 3; i++) { st->lv_por[i] = por; st->lv_sh[i] = sh; }
                st->lv_n = st->lv_i = 3;
                st->thr_jump = 1;                 /* taken below from the history (= this line), then 1/n */
                st->lvl_far = 0;
                st->s_relevel++;
            }
        } else {
            st->lvl_far = 0;
        }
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
#if CVS_OWNLVL
        else if ((st->r7 & CVS_R7_OWNLVL) && gate && clicks == 0 && st->edge_small) {
            /* r10 OWNLVL: a clean line pulls the level toward its own porch (see cvbs_stream_impl.h) */
            st->thr += CVS_OWN_K * ((por - 0.5f * sh_m) - st->thr);
        }
#endif
        else { if (st->thr_n < 64) st->thr_n++; st->thr += (t - st->thr) / (float)st->thr_n; }
        st->thrS = iround((double)st->thr * (double)st->W);
#if CVS_CLICK & 2
        /* r5 A2: hold window [tip - m, white + m] from the clamped levels (white = blank + 2.33 / 2.5 sync heights,
           PAL / NTSC), never wider than the fixed rule; a window that is not sane falls back to the fixed rule */
        {
            const float tip_m = lb_m - sh_m, white = lb_m + (st->is_pal ? 2.33f : 2.5f) * sh_m;
            int32_t lo = (int32_t)(tip_m - (float)st->win_m - 0.5f), hi = (int32_t)(white + (float)st->win_m + 0.5f);
            if (lo < -st->click_thr) lo = -st->click_thr;
            if (hi > st->click_thr) hi = st->click_thr;
            if (sh_m <= 0.0f || hi - lo < 2 * st->win_m) { lo = -st->click_thr; hi = st->click_thr; }
            st->win_lo = lo;
            st->win_hi = hi;
        }
#endif
    }
    float lb_r = lb_m;                        /* r8: blank level for render (the 9-line median unless CLAMP) */
    if ((st->r7 & (CVS_R7_CLAMP | CVS_R7_CLAMPT)) && st->lv_n >= 3) {
        const float own = (st->r7 & CVS_R7_CLAMPT) ? tip + sh_m : por, dv = own - lb_m, q = 0.5f * sh_m;
        if (gate && clicks <= LINE_CLICKS_MAX && dv > -q && dv < q) {
            if (!st->clp_ok) { st->clp = own; st->clp_ok = 1; }
            else st->clp += (own - st->clp) * CVS_CLAMP_K;
        } else if (st->clp_ok) {
            st->clp += (lb_m - st->clp) * CVS_CLAMP_K;
        }
        if (st->clp_ok) lb_r = st->clp;
    }
    if (st->colour) colour_burst(st, fe, lb_r, sh_m, gate, clicks);   /* 2026-12-12: burst PLL on every line */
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
        /* r5 A1: a locked field has >= CVS_LOCKED_FIELD_H lines with their own measured H edge */
        if (fidx != st->lf_fidx) { st->lf_fidx = fidx; st->lf_fresh = 0; st->lf_rows = 0; }
        if (st->edge_found && ++st->lf_fresh == CVS_LOCKED_FIELD_H) {
            st->s_locked_fields++;
            st->s_locked_rows += (uint64_t)st->lf_rows;
        }
        int row = (int)(field ? rem - (NL + 1) / 2 - st->first_active : rem - st->first_active);
        if (row >= 0 && row < st->out_h) {
            st->lf_rows++;
            if (st->lf_fresh >= CVS_LOCKED_FIELD_H) st->s_locked_rows++;
            uint32_t flags = 0;
            if (st->v_seen_fidx != fidx) flags |= CVBS_LF_FLYWHEEL;
            if (st->after_gap > 0) flags |= CVBS_LF_AFTER_GAP;
            if (clicks > LINE_CLICKS_MAX || !gate || !st->edge_found) flags |= CVBS_LF_NOISY;
            render(st, e, lb_r, sh_m);
            if (st->colour) colour_render(st, e);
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
    if (!st->edge_found) st->s_flywheel_lines++;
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
    /* CVS_CLICK & 1: the newest sample may still be corrected by the despiker, so the scan stops one sample early */
    int64_t kmax = (int64_t)st->pos - (int64_t)(st->W - st->hb) - ((CVS_CLICK & 1) ? 1 : 0);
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
    int32_t ct = st->click_thr, jt = st->jump_thr, cpp = st->cpp;
    double a = st->pll_a, b = st->pll_b;
    uint64_t k[15] = { st->s_lines_out, st->s_fields, st->s_vseen, st->s_vmiss, st->s_gaps + 1u, st->s_noisy,
                       st->s_unplaced, st->s_hlocks, st->s_vrelocks, st->s_edge_miss, st->s_lines, st->s_thr_redo,
                       st->s_vdrop, st->s_restarts + 1u, st->s_std_switch };
    uint64_t k5[4] = { st->s_locked_fields, st->s_flywheel_lines, st->s_locked_rows, st->s_despiked };
    uint64_t k7[5] = { st->s_relevel, st->s_vfalse, st->s_hlost, st->s_hlost_gap, st->s_acq_lines };
    uint64_t kc = st->s_colour_rows;
    base_init(st, fs, cb, ctx, ct, jt, a, b);
    st->s_colour_rows = kc;
    set_click_cfg(st, cpp);
    st->s_locked_fields = k5[0]; st->s_flywheel_lines = k5[1]; st->s_locked_rows = k5[2]; st->s_despiked = k5[3];
    st->s_relevel = k7[0]; st->s_vfalse = k7[1]; st->s_hlost = k7[2]; st->s_hlost_gap = k7[3]; st->s_acq_lines = k7[4];
    st->s_lines_out = k[0]; st->s_fields = k[1]; st->s_vseen = k[2]; st->s_vmiss = k[3]; st->s_gaps = k[4];
    st->s_noisy = k[5]; st->s_unplaced = k[6]; st->s_hlocks = k[7]; st->s_vrelocks = k[8]; st->s_edge_miss = k[9];
    st->s_lines = k[10]; st->s_thr_redo = k[11]; st->s_vdrop = k[12]; st->s_restarts = k[13];
    st->s_std_switch = k[14];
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
    st->ds_n = 0;                            /* the despiker never mixes samples across a hole */
    st->pos = st->valid_from = sidx;
    st->pre[(sidx - 1u) & CVS_MASK] = st->P;
    st->cpre[(sidx - 1u) & CVS_MASK] = st->C;
    if (!CVS_HOLE_V2) st->gap_since_v = 1;
    st->after_gap = 3;
    st->vrun = 0;
    st->v_armed = 0;
    st->v_pend = 0;
    if (st->mode == MODE_TRACK) {
        if (st->ev_kind == EV_LINE) {        /* that line is incomplete: drop it */
            st->E = st->e_fit + st->L;
            st->ln_abs++;
        }
        /* at most CVS_RESTART_FRAMES * NL (+1) passes: the jump is bounded above */
        /* GAPW: the whole wide window of the first edge must lie in the new data */
        const double Rg = (st->r7 & CVS_R7_GAPW) ? CVS_GAPW_R * st->L : st->R;
        const double need = (double)(sidx + (uint64_t)st->hb) + 2.0 + (CVS_EDGE_AFTER_GAP ? -st->R : Rg);
        while (st->E - Rg < need) {
            st->E += st->L;
            st->ln_abs++;
            if (st->n_since < (1 << 20)) st->n_since++;
        }
        sched_edge(st);
    } else {
        /* a hole does not change the source levels: the level window keeps its counts and its remaining length.
           Restarting it here (round 2) never let a 16384-sample window finish when every 15360-sample record
           follows a hole (live M7: 76 % of records, 100 % on the G2 ring), so the picture stayed black. */
        const uint64_t rem = st->hist_end > st->acq_k ? st->hist_end - st->acq_k : 1u;
        acq_rewind(st);
        st->hist_end = st->acq_k + rem;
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
    out->line_samples_mean = (float)st->L_slow;
    out->hlocks = st->s_hlocks;
    out->vdrop = st->s_vdrop;
    out->vrelocks = st->s_vrelocks;
    out->std_switches = st->s_std_switch;
    out->unplaced = st->s_unplaced;
    out->locked_fields = st->s_locked_fields;
    out->flywheel_lines = st->s_flywheel_lines;
    out->locked_rows = st->s_locked_rows;
    out->relevels = st->s_relevel;
    out->vfalse = st->s_vfalse;
    out->hlost = st->s_hlost;
    out->hlost_gap = st->s_hlost_gap;
    out->acq_lines = st->s_acq_lines;
}
