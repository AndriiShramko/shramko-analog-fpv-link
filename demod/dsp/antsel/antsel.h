/* SPDX-License-Identifier: AGPL-3.0-or-later
 * antsel.h — per-lane chunk statistics, overload-aware antenna selection and
 * per-lane level matching for the analog FPV streaming path (issue #19).
 *
 * Why: the streaming path (demod/stream/stream_ph.h, PH_FLAG_SELECT) sends one
 * receive lane per 1 ms chunk. Two things were open: an overloaded lane (ADC at
 * or near full scale) keeps a fine-looking noise metric but broken quadrature
 * (phase imbalance 18-64 deg, image rejection 4-15 dB) and paints the herringbone
 * texture into the picture; and the old selector switched ~3.8 times a second, so
 * rows jumped in brightness because the two lanes have different discriminator
 * offsets and gains. This module adds an integer overload detector (rho), a
 * selection rule that leaves an overloaded lane within one chunk and switches at
 * most once a second while both lanes are clean, and a slow per-lane level match
 * so a switch carries no brightness step.
 *
 * Freestanding C99: no libc, no libm, no float. Integer only, so it links into
 * both the Cortex-M7 radio-core hook (statistics + selection) and the A55 daemon
 * (level matching). See README.md for the cycle estimate and the design notes.
 *
 * The overload statistic is rho = |sum z^2| / sum |z|^2 over the chunk, with
 * z = I + jQ. For a clean lane in proper quadrature the two quadrature products
 * cancel and rho stays small; a clipped or imbalanced lane makes sum z^2 grow.
 * On the 15 recorded lanes rho separates clean (0.008-0.024) from overloaded
 * (0.33-0.90) with a wide margin (docs/latency/ECOSYSTEM-VERDICT.md, the
 * herringbone row of the 2026-12-09 journal). The comparison below is done in
 * Q16 with an integer square root, never with a float.
 */
#ifndef ANSEL_H
#define ANSEL_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ------------------------------------------------------------------ */
/* Per-lane chunk statistics (radio-core side).                       */
/* ------------------------------------------------------------------ */

/* Accumulator for one lane over one chunk. The caller feeds it the sampled
 * steps of the chunk (see ANSEL_STATS_STRIDE below); finalize turns the sums
 * into the two numbers the selector needs. */
typedef struct {
    int64_t  s_ii;   /* sum of I*I over the sampled steps */
    int64_t  s_qq;   /* sum of Q*Q */
    int64_t  s_iq;   /* sum of I*Q */
    uint32_t n;      /* number of sampled steps accumulated */
} antsel_stats_t;

/* Reset the accumulator before a chunk. */
void antsel_stats_reset(antsel_stats_t *st);

/* Fold one sampled step into the accumulator. i and q are the int16 I and Q of
 * one lane. This is the only per-sample cost: three multiply-accumulates. */
void antsel_stats_step(antsel_stats_t *st, int16_t i, int16_t q);

/* Result of finalize: everything the selector consumes for one lane-chunk. */
typedef struct {
    uint32_t power;     /* mean |z|^2 per sample (integer); below the floor the lane is "worst" */
    int32_t  rho_q16;   /* |sum z^2| / sum|z|^2 in Q16: clean ~500-1600, overloaded ~21000-59000 */
    int32_t  re_q16;    /* sum(I^2-Q^2) / sum|z|^2 in Q16 (signed), the real part of 2*rho */
} antsel_lane_q_t;

/* Finalize the chunk. Writes the lane's power, rho (Q16) and the signed real
 * part (Q16). Integer square root only; the divisions are per chunk, not per
 * sample, so they are off the hot path. */
void antsel_stats_finalize(const antsel_stats_t *st, antsel_lane_q_t *out);

/* ------------------------------------------------------------------ */
/* Lane selection (radio-core side).                                  */
/* ------------------------------------------------------------------ */

/* Lane values returned by antsel_update; they match ph_hdr_t.lane. */
#define ANSEL_LANE_A     0
#define ANSEL_LANE_B     1
#define ANSEL_LANE_MRC   2   /* both lanes clean and comparable: combine */

/* Tunables. The defaults encode the owner's targets from issue #19: never stay
 * on an overloaded lane, at most one switch per second while both lanes are
 * clean, no brightness step at a switch (handled by the level match below). */
#define ANSEL_RHO_OVERLOAD_Q16  32768   /* rho >= 0.5 counts as overloaded. The recorded clean lanes sit at
                                         * 0.008-0.024 and the overloaded ones up to 0.90, but the two pair
                                         * recordings the selector must agree with DIV on (t_a0c) keep a usable
                                         * picture at rho 0.33-0.41 by combining both lanes (MRC), so the
                                         * threshold sits above them: mildly imbalanced lanes are combined, the
                                         * severe end of the overloaded range is what gets avoided. See README. */
#define ANSEL_POWER_FLOOR       1024u   /* mean |z|^2 below this (rms ~32 LSB) is "no signal": worst lane */
#define ANSEL_Q_SMOOTH_SHIFT    3       /* IIR smoothing weight 1/8, as the old rule */
#define ANSEL_MIN_DWELL_CHUNKS  1000u   /* at most one switch per second (1 ms chunks) while both are clean */
#define ANSEL_MRC_RATIO_NUM     3       /* the DIV ratio: a lane more than 3x quieter wins alone, else combine */

/* Selector state. One per streaming session on the radio core. */
typedef struct {
    int32_t  lane;        /* lane chosen for the current chunk */
    int32_t  q_s[2];      /* IIR-smoothed noise metric per lane, Q8 (lower is cleaner) */
    uint32_t dwell;       /* chunks since the last switch */
    uint32_t chunk;       /* chunk counter since init (for the switch-rate limit) */
    uint8_t  primed;      /* 0 until the first chunk has set the smoothed metrics */
} antsel_t;

void antsel_init(antsel_t *a);

/* Choose the lane for the next chunk. qa and qb are the two lanes' noise metrics
 * for this chunk (lower is cleaner, the caller's existing q ~ 512*mean|d|z|^2| /
 * mean|z|^2); la and lb carry each lane's power and rho from antsel_stats_finalize.
 * Returns ANSEL_LANE_A / ANSEL_LANE_B / ANSEL_LANE_MRC and updates the state.
 *
 * Rule, in order:
 *   1. a lane that is overloaded (rho >= ANSEL_RHO_OVERLOAD_Q16) or below the
 *      power floor is never chosen while the other is usable -> the overloaded
 *      lane is left within one chunk of the overload starting;
 *   2. if both are unusable, keep the current lane (nothing better to pick);
 *   3. if both are clean and comparable, return MRC (combine), as DIV does;
 *   4. otherwise switch to the cleaner lane only past the dwell / switch-rate
 *      limit, so a clean pair never flickers more than once a second.
 */
int antsel_update(antsel_t *a, int32_t qa, int32_t qb,
                  antsel_lane_q_t la, antsel_lane_q_t lb);

/* ------------------------------------------------------------------ */
/* Per-lane level match (decoder side).                               */
/* ------------------------------------------------------------------ */

/* The two receive chains have different discriminator offsets and gains (on the
 * t_a0c capture the sync tip is -1.25 vs -1.30 rad/sample and the blanking
 * -0.27 vs -0.70), so switching lanes without a correction steps the brightness.
 * This tracks each lane's sync-tip and blanking levels with a slow IIR and
 * returns an offset+gain correction that maps both lanes onto one reference, so
 * a switch carries at most a couple of grey levels (issue #19 acceptance).
 *
 * Levels are in the decoder's phase units, Q16. The match is updated once per
 * line from the sync tip and blanking the decoder already measures. */
typedef struct {
    int32_t off[2];   /* offset correction per lane, Q16 (added after gain) */
    int32_t gain[2];  /* gain correction per lane, Q16, 1.0 == 65536 */
    int32_t tip[2];   /* slow IIR of the measured sync tip per lane, Q16 */
    int32_t blank[2]; /* slow IIR of the measured blanking level per lane, Q16 */
    int32_t ref_tip;   /* reference sync tip, Q16; follows the reference lane's smoothed level */
    int32_t ref_blank; /* reference blanking level, Q16 */
    int8_t  ref_lane;  /* the lane the reference comes from; that lane maps to itself (-1 until set) */
    uint8_t seen[2];   /* 1 once a lane has been measured at least once (seeds its IIR) */
} antsel_level_t;

void antsel_level_init(antsel_level_t *m);

/* Fold one line's measured sync tip and blanking level (Q16) of `lane` into the
 * slow IIR and recompute that lane's offset and gain against the reference. */
void antsel_level_update(antsel_level_t *m, int lane, int32_t tip, int32_t blank);

/* Map a decoded phase value (Q16) from `lane` onto the reference level so both
 * lanes draw at the same brightness. Integer only: one multiply and one add. */
int32_t antsel_level_apply(const antsel_level_t *m, int lane, int32_t phase);

#ifdef __cplusplus
}
#endif

#endif /* ANSEL_H */