/*
 * agc.c -- automatic receiver-gain controller (issue #33). See agc.h and README.md.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 *
 * Integer only, no libc, no libm. The controller is a slow outer loop: it smooths the
 * per-chunk evidence with an integer leaky accumulator, and at most once per second (the
 * anti-hunt rate limit) it decides whether the gain should step up, step down, or hold.
 * It never writes a register; the caller asks rx_gain.py to write the returned index.
 */
#include "agc.h"

static int32_t clamp_index(int32_t i)
{
    if (i < AGC_INDEX_MIN) return AGC_INDEX_MIN;
    if (i > AGC_INDEX_MAX) return AGC_INDEX_MAX;
    return i;
}

void agc_init(agc_state_t *s, int32_t boot_index)
{
    s->index     = clamp_index(boot_index);
    s->target    = s->index;
    s->applied   = s->index;
    s->dwell     = 0;
    s->hold      = 0;
    s->rho_acc   = 0;
    s->noise_acc = 0;
    s->noisy_acc = 0;
}

int32_t agc_update(agc_state_t *s, int32_t rho, int32_t qa, int32_t qb, int32_t noisy,
                   int32_t write_failed)
{
    /* A failed write or a read-back mismatch freezes the controller: hold the current index
     * and do not flap. The dwell stops here, so the next decision waits for the write to
     * recover before the rate limit elapses again. */
    if (write_failed) {
        s->hold = 1;
        s->index = s->applied;   /* the request was not applied: fall back, wait a full dwell */
        s->dwell = 0;
        return s->index;
    }
    s->hold = 0;
    s->applied = s->index;       /* a call without failure confirms the previous request */

    /* Smoothed evidence: an integer leaky accumulator (leak 1/4), whose steady state is four
     * times the mean, so the mean is recovered with a >> 2 below. Bounded, no overflow. */
    s->rho_acc   += rho   - (s->rho_acc   >> 2);
    s->noisy_acc += noisy - (s->noisy_acc >> 2);
    int32_t noise = 0;
    if (qa != 0xffff) noise += qa;
    if (qb != 0xffff) noise += qb;
    s->noise_acc += noise - (s->noise_acc >> 2);

    /* The anti-hunt rate limit: at most one index change per second, and only after a full
     * second of consistent evidence. In steady state the evidence says "hold", so nothing
     * changes; a real change is never made on a single noisy measurement. */
    if (++s->dwell < AGC_MIN_CHANGE_MS)
        return s->index;

    int32_t rho_avg   = s->rho_acc   >> 2;
    int32_t noise_avg = s->noise_acc >> 2;
    int32_t noisy_avg = s->noisy_acc >> 2;

    int32_t next = s->index;
    if (rho_avg > AGC_RHO_STRONG_Q16) {
        /* The carrier is leaving the clean range on the way up -- and of course when it is fully
         * overloaded (rho past AGC_RHO_OVERLOAD_Q16 is a subset of this): the converter is
         * hard-limited and the quadrature stage collapses (#32), so the picture is noise until the
         * gain comes down. Step down one index. Acting at the target-band top, not at the overload
         * threshold, is what lets the controller track a fast approach before it overloads. */
        next = s->index - 1;
    }
#if AGC_RAISE_ENABLED
    else if (rho_avg < AGC_RHO_CLEAN_Q16 && noise_avg > AGC_NOISE_FLOOR &&
               noisy_avg <= AGC_NOISY_CEILING) {
        /* Clean but weak: raise the gain one index, but only while the picture is still mostly
         * clean, so a weak-signal move never walks into the overload. */
        next = s->index + 1;
    }
#endif
    /* else: inside the target band -- hold. */

    if (next != s->index) {
        s->index = clamp_index(next);
        s->dwell = 0;
        /* Restart on fresh evidence so the next move is judged on its own second, not on the
         * history that led to this one. */
        s->rho_acc = s->noise_acc = s->noisy_acc = 0;
    }
    return s->index;
}