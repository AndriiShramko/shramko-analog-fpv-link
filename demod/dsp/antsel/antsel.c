/* SPDX-License-Identifier: AGPL-3.0-or-later
 * antsel.c — see antsel.h. Freestanding C99, integer only: no libc, no libm.
 * The only helper that looks like math is the integer square root in
 * antsel_stats_finalize, and it is a bit-shift loop, not a float.
 */
#include "antsel.h"

/* ------------------------------------------------------------------ */
/* Per-lane chunk statistics                                           */
/* ------------------------------------------------------------------ */

void antsel_stats_reset(antsel_stats_t *st)
{
    st->s_ii = 0;
    st->s_qq = 0;
    st->s_iq = 0;
    st->n = 0;
}

void antsel_stats_step(antsel_stats_t *st, int16_t i, int16_t q)
{
    /* Three multiply-accumulates, the whole per-sample cost of the detector.
     * On the Cortex-M7 these are three SMLAL into independent accumulators, so
     * they pipeline; see README.md for the cycle estimate. */
    st->s_ii += (int64_t)i * (int64_t)i;
    st->s_qq += (int64_t)q * (int64_t)q;
    st->s_iq += (int64_t)i * (int64_t)q;
    st->n++;
}

/* floor(sqrt(v)) for v >= 0, by the classic digit-by-digit method. v is at most
 * about 8.6e9 here (see antsel_stats_finalize), so the result fits in uint32. */
static uint32_t antsel_isqrt(int64_t v)
{
    if (v <= 0) return 0u;
    int64_t res = 0;
    int64_t bit = (int64_t)1 << 62;
    while (bit > v) bit >>= 2;
    while (bit != 0) {
        if (v >= res + bit) {
            v -= res + bit;
            res = (res >> 1) + bit;
        } else {
            res >>= 1;
        }
        bit >>= 2;
    }
    return (uint32_t)res;
}

void antsel_stats_finalize(const antsel_stats_t *st, antsel_lane_q_t *out)
{
    /* sum z^2 = sum(I^2 - Q^2) + 2j * sum(I*Q); rho = |sum z^2| / sum|z|^2.
     * Scale the two parts to Q16 fractions of the total power first, so the
     * square below stays inside int64 (|re| <= P and |2*im| <= P, so each Q16
     * part is at most 65536 and the sum of squares at most about 8.6e9). */
    const int64_t p = st->s_ii + st->s_qq;          /* sum |z|^2 */
    const int64_t re = st->s_ii - st->s_qq;         /* sum (I^2 - Q^2) */
    const int64_t im = st->s_iq;                    /* sum I*Q */
    out->power = st->n ? (uint32_t)(p / (int64_t)st->n) : 0u;
    if (p <= 0) {
        out->rho_q16 = 0;
        out->re_q16 = 0;
        return;
    }
    /* signed Q16 of re/P and im/P; the shifts are safe because |re|,|im| <= p */
    int64_t re_q16 = (re >= 0) ? ((re << 16) / p) : -(((-re) << 16) / p);
    int64_t im_q16 = (im >= 0) ? ((im << 16) / p) : -(((-im) << 16) / p);
    out->re_q16 = (int32_t)re_q16;
    out->rho_q16 = (int32_t)antsel_isqrt(re_q16 * re_q16 + 4 * im_q16 * im_q16);
}

/* ------------------------------------------------------------------ */
/* Lane selection                                                      */
/* ------------------------------------------------------------------ */

void antsel_init(antsel_t *a)
{
    uint8_t *p = (uint8_t *)a;
    for (uint32_t i = 0; i < sizeof(*a); i++) p[i] = 0;
    a->lane = ANSEL_LANE_A;
    /* start "out of dwell" so the first real decision is not held for a second */
    a->dwell = ANSEL_MIN_DWELL_CHUNKS;
}

int antsel_update(antsel_t *a, int32_t qa, int32_t qb,
                  antsel_lane_q_t la, antsel_lane_q_t lb)
{
    if (qa < 0) qa = 0;
    if (qb < 0) qb = 0;

    /* IIR-smooth the two noise metrics, weight 1/8, as the old rule did. The
     * arithmetic shift floors toward -inf, which keeps the filter stable for a
     * metric that only ever rises or falls by small steps. */
    if (!a->primed) {
        a->q_s[0] = qa;
        a->q_s[1] = qb;
        a->primed = 1;
    } else {
        a->q_s[0] += (qa - a->q_s[0]) >> ANSEL_Q_SMOOTH_SHIFT;
        a->q_s[1] += (qb - a->q_s[1]) >> ANSEL_Q_SMOOTH_SHIFT;
    }
    a->chunk++;
    if (a->dwell + 1 < 0xFFFFFFFFu) a->dwell++;

    const int a_bad = (la.rho_q16 >= ANSEL_RHO_OVERLOAD_Q16) || (la.power < ANSEL_POWER_FLOOR);
    const int b_bad = (lb.rho_q16 >= ANSEL_RHO_OVERLOAD_Q16) || (lb.power < ANSEL_POWER_FLOOR);

    int want;
    if (a_bad && !b_bad) {
        want = ANSEL_LANE_B;          /* leave the bad lane now, no dwell */
    } else if (b_bad && !a_bad) {
        want = ANSEL_LANE_A;
    } else if (a_bad && b_bad) {
        want = a->lane;               /* both unusable: hold, nothing better */
    } else {
        /* both clean: the DIV decision (a lane more than 3x quieter wins alone,
         * otherwise combine), but the rate limit below stops it flickering.
         * q is "lower is cleaner", so qa_s > 3*qb_s means B is the cleaner one. */
        const int32_t qa_s = a->q_s[0], qb_s = a->q_s[1];
        if (qa_s > ANSEL_MRC_RATIO_NUM * qb_s) {
            want = ANSEL_LANE_B;      /* B is the cleaner lane */
        } else if (qb_s > ANSEL_MRC_RATIO_NUM * qa_s) {
            want = ANSEL_LANE_A;
        } else {
            want = ANSEL_LANE_MRC;    /* comparable: combine both */
        }
    }

    /* A lane that just went bad is left within one chunk; otherwise the switch
     * obeys the dwell, so a clean pair never changes more than once a second. */
    const int immediate = (a_bad || b_bad);
    if (want != a->lane && (immediate || a->dwell >= ANSEL_MIN_DWELL_CHUNKS)) {
        a->lane = want;
        a->dwell = 0;
    }
    return a->lane;
}

/* ------------------------------------------------------------------ */
/* Per-lane level match                                                */
/* ------------------------------------------------------------------ */

#define ANSEL_LEVEL_SMOOTH_SHIFT 4   /* slow IIR on the measured levels, weight 1/16 */

void antsel_level_init(antsel_level_t *m)
{
    uint8_t *p = (uint8_t *)m;
    for (uint32_t i = 0; i < sizeof(*m); i++) p[i] = 0;
    m->ref_lane = -1;
    for (int l = 0; l < 2; l++) {
        m->gain[l] = 65536;   /* 1.0 in Q16 */
        m->off[l] = 0;
    }
}

void antsel_level_update(antsel_level_t *m, int lane, int32_t tip, int32_t blank)
{
    if (lane != 0 && lane != 1) return;
    if (!m->seen[lane]) {
        /* first measurement of this lane: seed its IIR with it, no smoothing yet */
        m->seen[lane] = 1;
        m->tip[lane] = tip;
        m->blank[lane] = blank;
        if (m->ref_lane < 0) m->ref_lane = (int8_t)lane;   /* the first lane measured is the reference */
    } else {
        m->tip[lane] += (tip - m->tip[lane]) >> ANSEL_LEVEL_SMOOTH_SHIFT;
        m->blank[lane] += (blank - m->blank[lane]) >> ANSEL_LEVEL_SMOOTH_SHIFT;
    }

    /* the reference follows the reference lane's smoothed level, so a drift in the
     * signal moves both lanes together and a switch still carries no step */
    m->ref_tip = m->tip[m->ref_lane];
    m->ref_blank = m->blank[m->ref_lane];
    m->gain[m->ref_lane] = 65536;   /* the reference lane maps to itself */
    m->off[m->ref_lane] = 0;

    const int other = 1 - m->ref_lane;
    if (!m->seen[other]) return;
    const int32_t span = m->blank[other] - m->tip[other];
    if (span == 0) return;   /* degenerate: keep the previous gain/offset */

    /* slope that maps the other lane's [tip, blank] onto the reference [ref_tip, ref_blank] */
    const int32_t slope_q16 = (int32_t)(((int64_t)(m->ref_blank - m->ref_tip) << 16) / span);
    m->gain[other] = slope_q16;
    /* int64 on purpose: tip * slope overflows int32 for real phase magnitudes */
    m->off[other] = m->ref_tip - (int32_t)(((int64_t)m->tip[other] * slope_q16) >> 16);
}

int32_t antsel_level_apply(const antsel_level_t *m, int lane, int32_t phase)
{
    if (lane != 0 && lane != 1) return phase;
    /* int64 on purpose: phase * gain overflows int32 for real phase magnitudes */
    return (int32_t)(((int64_t)phase * m->gain[lane]) >> 16) + m->off[lane];
}