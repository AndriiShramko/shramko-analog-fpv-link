/*
 * agc.h -- automatic receiver-gain controller for Shramko Analog FPV Link (issue #33).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 *
 * A slow outer loop around the fast antenna selector (antsel). It never writes a register
 * itself: it only decides which gain index (0..13) to ask the existing volatile path
 * (rx_gain.py "set N") to write. Freestanding, integer only, no libc, no libm -- it links
 * into the same radio-core / daemon context as antsel.
 *
 * Inputs (all already exist today, see demod/dsp/agc/README.md):
 *   rho   the overload statistic |sum(z^2)| / sum(|z|^2), Q16 (antsel), per 1 ms chunk
 *   qa,qb the per-antenna noise measure (stream_ph.h ph_hdr_t.q_a/.q_b), lower is cleaner
 *   noisy the per-field count of noisy lines (the decoder), or a scaled picture-quality term
 *
 * The controller moves the gain index at most once per dwell and only on consistent evidence,
 * so it never hunts. The index-to-carrier-level map is unknown, so the controller is written
 * to be robust on every plausible map (the simulator tries several).
 */
#ifndef AGC_H
#define AGC_H

#include <stdint.h>

/* One agc_state_t per receive chain. The caller feeds it the per-chunk / per-field measures
 * and reads the gain index it should ask for. */
typedef struct {
    int32_t index;          /* the gain index REQUESTED from rx_gain.py (0..13), starts at the boot value */
    int32_t applied;        /* the last index the caller confirmed (a later call with write_failed == 0) */
    int32_t target;         /* the index the controller is moving toward, or == index when settled */
    int32_t dwell;          /* chunks elapsed since the last change (anti-hunt counter) */
    int32_t hold;           /* nonzero while a write is failing: freeze the index, do not flap */
    int32_t rho_acc;        /* leaked accumulator of rho over the dwell, Q16 */
    int32_t noise_acc;      /* leaked accumulator of the noise measure over the dwell */
    int32_t noisy_acc;      /* leaked accumulator of the noisy-line measure over the dwell */
} agc_state_t;

/* Tunables (Q16 unless noted). The defaults are the ones the simulator is checked against.
 * The controller aims to keep rho inside a target band whose bottom is the top of the clean range
 * (AGC_RHO_CLEAN_Q16) and whose top is AGC_RHO_STRONG_Q16 -- well below the overload threshold
 * AGC_RHO_OVERLOAD_Q16 that antsel (#19) and the #32 analysis use, so the carrier never has to
 * reach the overload range for the controller to react. */
/* Raising the gain is OFF: the raise rule treats a clean picture as a weak one (it climbs 0 -> 13 on a
 * clean signal) and rho alone cannot see the clipped overload. Step-down only until a real weak-signal
 * input exists. The simulator and the index-to-level maps are a HYPOTHESIS, not fitted to measurements. */
#ifndef AGC_RAISE_ENABLED
#define AGC_RAISE_ENABLED 0
#endif
#define AGC_INDEX_MIN        0
#define AGC_INDEX_MAX        13
#define AGC_RHO_CLEAN_Q16     1573   /* ~0.024 in Q16: the top of the clean rho range; below this
                                        the signal is clean but weak and the gain can go up */
#define AGC_RHO_STRONG_Q16    6554   /* ~0.10 in Q16: the top of the target band; above this the
                                        carrier is getting strong, so the gain comes down one step
                                        (this is what lets the controller track a fast approach) */
#define AGC_RHO_OVERLOAD_Q16 32768   /* 0.5 in Q16: the overload threshold (antsel, #32). The target
                                        band top keeps rho far below it; a sudden surge that does push
                                        rho past it is already inside the "strong" rule above. */
#define AGC_MIN_CHANGE_MS   1000     /* at most one index change per second (the anti-hunt rule);
                                        also the evidence window -- a move is only ever judged on a
                                        full second of smoothed evidence, never on one noisy chunk */
#define AGC_NOISE_FLOOR      0       /* qa/qb below this is "clean enough"; 0 = only rho gates up */
#define AGC_NOISY_CEILING    16      /* per-field noisy-line ceiling for a "clean but weak" move up,
                                        so a weak-signal move never walks into the overload */

void agc_init(agc_state_t *s, int32_t boot_index);

/* Feed one 1 ms chunk. rho is the Q16 overload statistic, qa/qb the noise measures (0xffff =
 * not measured, ignored), noisy the per-field noisy-line count scaled to this chunk (0 if no
 * field boundary). write_failed is nonzero when the last rx_gain.py write/read-back failed: the
 * controller then holds the current index and does not flap. Returns the gain index the caller
 * should ask rx_gain.py to write (== the current index when there is nothing to change). */
int32_t agc_update(agc_state_t *s, int32_t rho, int32_t qa, int32_t qb, int32_t noisy,
                   int32_t write_failed);

#endif /* AGC_H */