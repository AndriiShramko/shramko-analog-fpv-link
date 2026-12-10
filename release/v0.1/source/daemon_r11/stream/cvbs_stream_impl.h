/* cvbs_stream_impl.h -- fixed-size state of the streaming CVBS decoder (lane A). Included by cvbs_stream.h only.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link. See cvbs_stream.c for the design and credits.
 *
 * Field convention of the callback: field 0 = the field whose first broad V pulse starts in phase with H
 * (NTSC field 1 / PAL field 1), field 1 = the field whose V starts at mid-line. Field 0 row r and field 1 row r are
 * consecutive frame lines (field 1 sits half a field line lower). NTSC rows 0..239 = NTSC lines 21..260 (field 0)
 * and 284..523 (field 1); PAL rows 0..287 = lines 23..310 and 336..623 (counted from the first broad pulse).
 */
#ifndef CVBS_STREAM_IMPL_H
#define CVBS_STREAM_IMPL_H
#include <stdint.h>

#define CVS_RING      8192u          /* power of two, > 4 lines at 30.72 MS/s */
#define CVS_MASK      (CVS_RING - 1u)
#define CVS_LVL_HIST  9              /* causal level clamp: median of the last 9 gated lines */
#define CVS_SPAN_MAX  2048           /* render span (samples) of one active line */
#define CVS_RESTART_FRAMES 2         /* a forward sample_index jump longer than this many frames is a full restart */
#define CVS_HAS_BASE  1              /* internal indexes are relative to st->base (round 2) */

struct cvbs_stream {
    /* configuration */
    cvbs_line_fn cb;
    void    *ctx;
    uint32_t fs_hz;
    int32_t  click_thr;              /* |code| > click_thr is an FM click (held at the previous value) */
    int32_t  W, hb;                  /* sync boxcar length (~1 us) and its centre offset */
    int32_t  vlen, vh;               /* video boxcar (~fs/8 MHz) */
    double   us;                     /* samples per microsecond */
    double   Ln_ntsc, Ln_pal;        /* nominal samples per line */
    int32_t  o_tip0, o_tip1, o_por0, o_por1;   /* level windows from floor(edge) */
    int32_t  wH0, wH1;               /* H pulse width range (samples) for acquisition */
    double   pll_a, pll_b;           /* H-PLL phase and frequency gains */
    /* standard (set when H locks) */
    int32_t  is_pal, NL, first_active, out_h;
    double   Lnom, act0, actd, half, step;
    int32_t  step_q, half_q, ce, span, tr;    int32_t  va0, va1, vb0, vb1;     /* V detection half-line windows from floor(edge) */
    /* sample pipeline: prefix sums of the click-clamped phase codes and of the click flags */
    uint32_t pre[CVS_RING];
    uint16_t cpre[CVS_RING];
    uint32_t P;
    uint16_t C;
    int32_t  last;
    int32_t  jump_thr, hold_run;     /* click jump rule (CVS_JUMP): threshold in codes, held samples in a row */
    uint64_t base;                   /* sample_index of internal index 0 (set at the start and at every restart) */
    uint64_t pos;                    /* internal index of the next sample to arrive (sample_index = base + pos) */
    uint64_t valid_from;             /* first sample after start / the last gap (internal index) */
    int32_t  started;
    /* mode: 0 level histogram, 1 slicer acquisition, 2 tracking */
    int32_t  mode;
    int32_t  ev_kind;                /* tracking: 0 = find this line's H edge, 1 = render this line */
    uint64_t ev_at;                  /* the event runs once pos >= ev_at */
    /* acquisition */
    uint32_t hist[256];
    uint32_t hist_cnt;
    uint64_t hist_end, acq_k, acq_k0, sl_fall_k;
    int32_t  sl_below, sl_prev;
    double   sl_fall;
    double   acq_prevH, acq_first;
    int32_t  acq_have_prev, acq_run;
    /* tracking */
    int32_t  thrS;                   /* slicer threshold on the W-sample box sum */
    float    thr;                    /* same, per sample (codes) */
    int32_t  thr_jump;               /* 1 = take the next level estimate at once (start, lane switch) */
    int32_t  thr_n;                  /* running-mean count of the slicer level (then 1/64 IIR) */
    double   L, E, e_fit, R;
    double   L_slow;                 /* 1/1024 IIR of L over measured edges (line-counter projection at re-lock) */
    int32_t  ls_n;                   /* confident lines since the lock (L_slow settled from 2048) */
    double   L_ref;                  /* PLL L at the last confident line (saved with e_ref): re-lock projection (r4 F3) */
    double   std_L;                  /* 1/16 IIR of L over confident lines since the lock / switch (r4 F1) */
    int32_t  std_n, std_ok;          /* lines in std_L; 1 = the standard was confirmed by the tracked L (r4 F1) */
    int32_t  edge_small, good_run;   /* this line's edge within 2 samples; confident lines in a row */
    int64_t  ln_abs;                 /* absolute line number since the first H lock */
    int32_t  misses, edge_found;
    int32_t  n_since, big_err;       /* lines since the last measured edge; consecutive large phase errors */
    int32_t  have_ref;
    double   e_ref;
    int64_t  ln_ref;
    /* levels (TBC-style clamp) */
    float    lv_por[CVS_LVL_HIST], lv_sh[CVS_LVL_HIST];
    int32_t  lv_n, lv_i;
    float    sync_glob;
    int32_t  sg_valid, sg_n;
    float    sg_buf[5];
    /* vertical */
    int32_t  v_locked, v_disagree, gap_since_v;
    uint32_t v_off;                  /* frame line = (ln_abs + v_off) % NL */
    int32_t  vrun;
    int32_t  v_armed;                /* a non-broad half-line was seen since the last hole / lock (run start is real) */
    int64_t  vrun_start;             /* absolute half-line index of the broad run start */
    int64_t  v_seen_fidx, last_fidx, chk_fidx;
    int32_t  after_gap;
    /* output */
    uint8_t  line[CVBS_STREAM_W];
    int32_t  vl[CVS_SPAN_MAX];
    /* statistics */
    uint64_t s_lines_out, s_fields, s_vseen, s_vmiss, s_gaps, s_noisy, s_unplaced, s_hlocks, s_vrelocks,
             s_edge_miss, s_lines, s_thr_redo,   /* s_thr_redo: slicer level re-adopted while unlocked */
             s_vdrop,                            /* V phase dropped at a re-lock out of line phase */
             s_restarts,                         /* full restarts: backwards jump or a jump > CVS_RESTART_FRAMES */
             s_std_switch;                       /* PAL/NTSC switched from the tracked line length (r4 F1) */
    int64_t  lag_min, lag_max, lag_sum;  /* emission index - line end (e + L), samples */
    uint64_t lag_n;
    int64_t  last_lag;
    uint64_t prof_ns[6];             /* hot loop, H edge/PLL, levels+V, render+callback, acquisition, (spare) */
    /* round 5 (appended; lane D must rebuild) */
    int32_t  cpp;                    /* codes per pi of the input (127 unless cvbs_stream_set_codes_per_pi) */
    int32_t  win_lo, win_hi;         /* CVS_CLICK & 2: hold window in codes (-click_thr, click_thr until levels exist) */
    int32_t  win_m, ds_gate;         /* window margin and median3 despiker gate (CVS_CLICK & 1), codes */
    int32_t  last2;                  /* despiker: the sample before `last` (final value) */
    uint32_t ds_n;                   /* despiker: samples since the start / the last gap (saturates at 2) */
    int64_t  lf_fidx;                /* A1: field index of the field being counted (-1 = none) */
    int32_t  lf_fresh, lf_rows;      /* A1: lines with a measured H edge / rows delivered in that field */
    uint64_t s_locked_fields, s_flywheel_lines, s_locked_rows, s_despiked;
};

/* Optional: phase scale other than 127 codes == pi (e.g. fmk_lut_build full_scale 16689 -> 249 codes per pi). */
void cvbs_stream_set_codes_per_pi(cvbs_stream_t *st, uint32_t codes_per_pi);
/* Optional nanosecond clock for the per-stage profile in prof_ns (NULL = off). */
extern uint64_t (*cvbs_stream_clock_ns)(void);

#endif
