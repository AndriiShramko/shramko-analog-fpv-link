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
#ifndef CVS_LUMA_FIR
#define CVS_LUMA_FIR  0              /* r10: 13-tap luma FIR at 15.36 MS/s, see CVS_R7_LUMAFIR below */
#endif
#define CVS_LU_K      6              /* luma FIR half length (13 taps) */

/* CVS_AAMP (2026-12-14, DSP review chroma F3): ACC normalises the chroma by a separate burst amplitude instead of
 * |pll|. Each valid burst line (one the PLL integrates, not a phase-jump line; gated, at most 2 misses, within 1 rad
 * of the PLL) is projected on the PLL's predicted unit direction, and an IIR of gain CVS_AAMP_G (0.1) of that is the
 * amplitude. Noise adds no bias to the projection, and it is not decayed on coasted lines (|pll| loses 7 % per coasted
 * line through the V interval: clean bars read 1.035-1.042 in field row 0, 1.00 with this). The killer keeps |pll|.
 * Gain 0.1, not 0.02: on s8_1 / s8_6 the burst amplitude follows the blank level (carrier offset; r 0.81 / 0.97) and
 * moves 21-28 % within 11 ms; 0.02 lags it by 10.4 / 6.9 % rms, 0.1 by 3.4 / 1.9 %. Built only with -DCVS_AAMP=1
 * (DAEMON_CFLAGS), so the default build is unchanged; then dec7 bit 512 (CVS_R7_AAMP) makes ACC
 * use it. Not yet checked on a drone. */
#ifndef CVS_AAMP
#define CVS_AAMP 0
#endif
#ifndef CVS_AAMP_SEED
#define CVS_AAMP_SEED 10                 /* the first 10 gated lines: running mean (seed); then the IIR */
#endif
#ifndef CVS_AAMP_SEED_ERR
#define CVS_AAMP_SEED_ERR 0.2f            /* rad: PLL phase error allowed on a seed line */
#endif
#ifndef CVS_AAMP_GAP
#define CVS_AAMP_GAP 64                  /* lines without a gated burst before acc_amp is seeded again */
#endif
#ifndef CVS_AAMP_G
#define CVS_AAMP_G 0.1f
#endif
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
    /* round 7 (lane D, drone window 2; appended): robustness bits CVS_R7_*, copied from cvbs_stream_r7 at init */
    uint32_t r7;
    int32_t  lvl_far;                /* R7_RELEVEL: gated lines in a row whose own slicer level is far from thr */
    float    lvl_far_t;              /* sign of that distance (+1 / -1) */
    int32_t  v_pend;                 /* R7_VPAT: a disagreeing V waits for the end of its broad run */
    int64_t  v_pend_half;            /* its first broad half-line */
    uint32_t v_pend_off;             /* V offset of the last pattern-checked disagreeing V */
    int32_t  miss_gap;               /* the current miss run started within 3 lines after a hole */
    int32_t  have_unlock;
    double   unlock_e;               /* internal index where H was lost (for acq_lines) */
    uint64_t s_relevel, s_vfalse, s_hlost, s_hlost_gap, s_acq_lines;
    int32_t  coast_conf;             /* R7_COAST: edges in a row at the projected line phase while coasting past 16 */
    /* round 8 (lane D, clean mode; appended) */
    float    clp;                    /* R7_CLAMP / R7_CLAMPT: smoothed per-line blank level used by render */
    int32_t  clp_ok;
    /* colour (2026-12-12, NTSC chroma stage ported from AnalG3N v9.1; appended): cvbs_stream_colour, read at init and
       at every restart; on only at fs >= 10 MS/s. The line callback is unchanged: during the callback uv[] holds the
       delivered line's 320 Cb,Cr pairs (NV12 order, aligned with the 640 luma pixels, 128 = no colour) and uv_on = 1
       when the colour killer was open for it. */
    uint32_t colour;                 /* 1 = chroma stage running */
    uint64_t sc_p, sc_q;             /* subcarrier advance per sample = 2 pi sc_p / sc_q (exact, integer modulo) */
    double   w_sc;                   /* 2 pi sc_p / sc_q */
    int32_t  cb0, cb1;               /* burst window from floor(edge), samples (5.3 .. 7.8 us) */
    int32_t  ca0, ca1;               /* its flat top, the burst amplitude window for ACC, samples (5.8 .. 7.625 us) */
    float    c_shp_n, c_shp_d;       /* flat-top / whole-window burst ratio for ACC: IIR of Re(f c*) and of |c|^2 */
    int32_t  c_init, c_active, c_use;   /* burst PLL acquired; killer open; this line gets colour */
    float    pll_c, pll_s, inst_amp, fsc_dphi;   /* burst PLL phasor (-U axis), |c| mean, crystal drift rad/line */
    float    c_sat, ref_c, ref_s, c_inv_span, click_rate;
    int32_t  uv_on;
#if CVS_AAMP
    float    acc_amp;                /* CVS_AAMP: burst amplitude for ACC (projection on the PLL direction, IIR) */
    int      acc_n;                  /* CVS_AAMP: gated lines in acc_amp, up to CVS_AAMP_SEED (0 = not seeded) */
    int      acc_gap;                /* CVS_AAMP: lines since the last gated burst, up to CVS_AAMP_GAP */
#endif
    uint64_t s_colour_rows;          /* rows delivered with uv_on = 1 */
    uint8_t  uv[CVBS_STREAM_W];
    float    cx[CVS_SPAN_MAX + 8];   /* raw samples of the active span */
    float    cu[CVBS_STREAM_W + 6], cv[CVBS_STREAM_W + 6];
#if (CVS_LUMA_FIR + 0)
    /* round 10 luma FIR (CVS_R7_LUMAFIR; appended, only in -DCVS_LUMA_FIR=1 builds) */
    int16_t  lu_x[CVS_SPAN_MAX + 2 * CVS_LU_K + 8];   /* input: clamped codes * 64, CVS_LU_K samples of margin each side */
    int16_t  lu_y[CVS_SPAN_MAX + 8];                  /* output, codes * 64 */
#endif
};
/* colour switch (2026-12-12): 1 = NTSC chroma stage (uv[] above); 0 = off, the decoder of round 9 byte for byte */
extern uint32_t cvbs_stream_colour;
#define CVS_HAS_COLOUR 1

/* Round 7 robustness bits (cvbs_stream_r7, read at init and at every restart; 0 = the round-6 decoder):
 *   CVS_R7_RELEVEL: the slicer level is re-taken at once when two gated lines in a row measure their own level more
 *                   than a quarter sync height from it (AC-coupled VTX: blank moves with the APL, ~57 H re-locks/s)
 *   CVS_R7_VPAT:    a V that disagrees with the V phase must be a whole broad run (4..7 NTSC / 4..6 PAL half-lines,
 *                   ended by a non-broad one), twice in a row at the same new phase; an in-phase H re-lock keeps the
 *                   V rhythm (does not let the next single V re-phase it)
 *   CVS_R7_COAST:   once the standard is confirmed by the tracked L, coast 48 missing H edges (not 16). Past 16 misses
 *                   (review r7: the first version let any edge within +-R reset the count, so a noise fade stayed in
 *                   TRACK, decoded noise and could slip the line phase) nothing is decoded and V detection is off, and
 *                   H resumes only on CVS_COAST_CONF edges in a row within CVS_COAST_TOL samples of the projection
 *                   (the same line phase, enter_track's "same"); otherwise the 48th miss unlocks as at 16 */
#define CVS_R7_RELEVEL 0x1u
#define CVS_R7_VPAT    0x2u
#define CVS_R7_COAST   0x4u
/* Round 8 (clean mode, brief stream/BRIEF-clean-mode-2026-12-10.md; research/release-noise-2026-12-10 q5 prototype):
 *   CVS_R7_FLY:    flywheel H: a large H error (> 2 samples) is followed only after CVS_FLY_N (4, was 2) in a row;
 *                  an unconfirmed one draws the line on the PLL prediction (L untouched). Only together with VPAT
 *                  (alone it re-phases V more: 56 -> 72 on w2_ant8), so init adds CVS_R7_VPAT.
 *   CVS_R7_CLAMP:  per-line level clamp: render takes the blank level from this line's own back porch, smoothed
 *                  (k = CVS_CLAMP_K per line, only gated click-free lines within half a sync of the 9-line median;
 *                  otherwise it relaxes toward that median). The 9-line median left ~49 % of the residual as a
 *                  per-row level offset.
 *   CVS_R7_CLAMPT: the same from the sync tip (blank = own tip + median sync height); CLAMPT wins if both are set. */
#define CVS_R7_FLY     0x8u
#define CVS_R7_CLAMP   0x10u
#define CVS_R7_CLAMPT  0x20u
/* round 9 (bars lane, 2026-12-11; research/bars-2026-12-11):
 *   CVS_R7_GAPW:   the first H edge after a hole (a sample_index jump) is searched within +-CVS_GAPW_R L (0.42), not
 *                  +-0.08 L, and taken as the new line phase (L untouched, the line counter kept). A hole whose length
 *                  is known only to some us (the hook's time model AP_PH_FLAG_TM measures a DMA writer stall from
 *                  pointer readings) then costs no H loss and no V drop (replay numbers: research/bars-2026-12-11). */
#define CVS_R7_GAPW    0x40u
/* round 10 (sync review, 2026-12-14):
 *   CVS_R7_OWNLVL: own-level slicer. On a clean line (sync height in range, no clicks, H edge within 2 samples of the
 *                  prediction) the slicer level moves CVS_OWN_K (0.5) of the way to this line's own porch minus half the
 *                  median sync height, instead of 1/n (n up to 64). The 1/64 follower lags a carrier/level wander
 *                  (s8_1: ~0.15 rad p-p near 90 Hz) and each falling edge then moves by the level error / edge slope.
 *                  Synthetic NTSC, 0.1 s, seeds 1-2, with FLY, line-start rms in samples: wander 14.5 dB 1.47 -> 0.14,
 *                  wander 7 dB 1.52 -> 0.34; flat 7 dB 0.21 -> 0.26 (the cost), flat 4-5 dB unchanged. Ungated it
 *                  hurts at 4 dB, so the gate stays. Built only with -DCVS_OWNLVL=1 (DAEMON_CFLAGS), so the default
 *                  build stays byte-equal to SHA256SUMS.txt; then dec7 bit 128 turns it on. Not yet checked on a drone. */
#ifndef CVS_OWNLVL
#define CVS_OWNLVL 0
#endif
#define CVS_R7_OWNLVL  0x80u
#define CVS_R7_AAMP    0x200u        /* CVS_AAMP builds: ACC from the projected burst amplitude (see above) */
#ifndef CVS_OWN_K
#define CVS_OWN_K 0.5f
#endif
/* round 10 (DSP review 2026-12-14, luma filter: latency F1 + fm F2 + robust F4):
 *   CVS_R7_LUMAFIR: render() filters the luma with a 13-tap symmetric FIR at the sample rate and takes one linear
 *                  interpolation per pixel, instead of the 2-sample (8 MHz) boxcar plus the half-subcarrier comb (three
 *                  interpolations per pixel). The old filter's -3 dB point is ~1.2 MHz and its 4-6 MHz sidelobe passes
 *                  the strongest part of the FM noise (it rises with frequency); the FIR (noise-weighted design
 *                  S_K6_fp1.4, DC gain 1) is equal or slightly higher up to 2 MHz and rejects 4-6 MHz to ~0.006.
 *                  Synthetic NTSC gray (gen_iq seed 7, 0.1 s, dec7 26 vs 282), flat-field rms against each filter's own
 *                  C/N 40 decode: 8 dB 10.81 -> 8.77 codes, 10 dB 8.33 -> 6.79, 12 dB 6.53 -> 5.37, 14.5 dB 4.87 -> 4.02;
 *                  pixels > 20 codes off: 8 dB 5.67 % -> 2.01 %, 10 dB 1.47 % -> 0.21 %. Edges (same 1546, C/N 40):
 *                  10-90 % rise 324 -> 307 ns, overshoot 1.0 -> 1.6 % mean. The FIR is zero-phase, so the luma moves
 *                  0.4 px left (to where the chroma is sampled). Same rows, sample indexes and line-event time; the
 *                  chroma (uv) is byte-identical (colour_render reads the prefix sums itself).
 *                  Taps exist for 15.36 MS/s only: at any other rate (D2 7.68 MS/s included) the bit does nothing and
 *                  the old filter runs. Built only with -DCVS_LUMA_FIR=1 (DAEMON_CFLAGS), so the default build stays
 *                  byte-equal to SHA256SUMS.txt; then dec7 bit 256 turns it on. Not yet checked on a drone. */
#define CVS_R7_LUMAFIR 0x100u
#ifndef CVS_FLY_N
#define CVS_FLY_N 4
#endif
#ifndef CVS_CLAMP_K
#define CVS_CLAMP_K 0.5f
#endif
#ifndef CVS_COAST_CONF
#define CVS_COAST_CONF 4
#endif
#ifndef CVS_COAST_TOL
#define CVS_COAST_TOL  2.0
#endif
extern uint32_t cvbs_stream_r7;

/* Optional: phase scale other than 127 codes == pi (e.g. fmk_lut_build full_scale 16689 -> 249 codes per pi). */
void cvbs_stream_set_codes_per_pi(cvbs_stream_t *st, uint32_t codes_per_pi);
/* Optional nanosecond clock for the per-stage profile in prof_ns (NULL = off). */
extern uint64_t (*cvbs_stream_clock_ns)(void);

#endif
