/* SPDX-License-Identifier: AGPL-3.0-or-later
 * cvbs_snap.c — sync-locked snapshot decoder for analog FPV FM-CVBS (NTSC / PAL).
 * See cvbs_snap.h.  Freestanding C99 (no libc / libm), float math only.
 *
 * Verified offline against real Sparrow2 G3 captures of an NTSC FPV VTX on 5658 MHz
 * (15.36 MSPS, bw_code=4): 148-156 of 240 active lines per 11 ms snapshot, full
 * field after 2-3 snapshots.
 */
#include "cvbs_snap.h"

#define PI_F      3.14159265358979f
#define HALF_PI_F 1.57079632679489f

#define MAX_PULSES 2048
#define MAX_H      1024
#define HIST_BINS  2048
#define LINE_CLICKS_MAX 3   /* more FM clicks than this in one line: drop the line */
#define DIV_RATIO 3.0f       /* DIV: lane quality ratio above which the better antenna is taken alone */
#define DESPIKE_GATE 1.7f   /* despiker outlier gate (rad): dev from 3-tap median above this -> median. 1.7 is above the largest legitimate deviation on the real recordings (1.5512 rad on s8_6; 1.45 clipped 4 of its samples) so clean video stays bit-identical, and below an FM click's ~3.1 rad; what stays under it on overloaded s4_3 is the clamp's job. */

static float g_d[CVBS_SNAP_MAX_N];   /* FM discriminator, rad/sample, clicks clamped */
static float g_s[CVBS_SNAP_MAX_N];   /* ~1 us boxcar for sync slicing (centered) */
static float g_v[CVBS_SNAP_MAX_N];   /* video low-pass (centered) */
static uint8_t g_c[CVBS_SNAP_MAX_N]; /* 1 = FM click at this sample (before the clamp) */

typedef struct { float pos; int w; } pulse_t;
static pulse_t g_p[MAX_PULSES];
static float   g_h[MAX_H];
static float   g_tmp_a[MAX_H];
static float   g_tmp_b[MAX_H];
static float   g_tmp_c[MAX_H];
static uint32_t g_hist[HIST_BINS];

uint64_t (*cvbs_snap_clock_us)(void) = 0;
#ifdef CVBS_SNAP_HOST_DEBUG
extern void cvbs_snap_debug_line(int vb, float ln, float lf, float lf0);
#endif
#define PROF(i) do { if (cvbs_snap_clock_us) { uint64_t _t = cvbs_snap_clock_us(); st->prof_us[i] = (uint32_t)(_t - prof_t0); prof_t0 = _t; } } while (0)

static inline float f_abs(float x) { return __builtin_fabsf(x); }
static inline float f_min(float x, float y) { return x < y ? x : y; }
static inline float f_max(float x, float y) { return x > y ? x : y; }

/* branch-free atan2 (compiles to fcsel).  The odd polynomial for atan(a), a in [0,1],
 * is our own minimax fit (demod/cvbs_snap/tools/atan_fit.py, Lawson IRLS, float32):
 * max error 8.1e-5 rad, at the same cost as a fit with the linear term fixed at 1. */
static inline float f_atan2(float y, float x)
{
    float ax = __builtin_fabsf(x), ay = __builtin_fabsf(y);
    int swap = ay > ax;
    float mn = swap ? ax : ay;
    float mx = swap ? ay : ax;
    float a = mn / (mx + 1e-20f);
    float s = a * a;
    float r = (((-3.898638114e-02f * s + 1.462642699e-01f) * s - 3.211748898e-01f) * s + 9.992138147e-01f) * a;
    r = swap ? HALF_PI_F - r : r;
    r = (x < 0.0f) ? PI_F - r : r;
    r = (y < 0.0f) ? -r : r;
    return r;
}

static inline int f_round(float x) { return (int)(x >= 0.0f ? x + 0.5f : x - 0.5f); }
static inline float f_floor(float x) { int i = (int)x; return (float)(i - (x < (float)i)); }

/* Expected fractional line position of a line whose field offset is d lines, given the
 * common fraction uf of all H pulses relative to vref[0].  Near a whole line the result is
 * signed (-0.25..0.25); near half a line it is 0.25..0.75, so x.5 rounds to the line above. */
static inline float line_frac(float uf, float d)
{
    float h = uf + d;
    h -= f_floor(h);
    return h >= 0.75f ? h - 1.0f : h;
}

static void sort_f(float *a, int n)
{
    /* shell sort, n <= MAX_H */
    for (int gap = n / 2; gap > 0; gap /= 2) {
        for (int i = gap; i < n; i++) {
            float t = a[i];
            int j = i;
            while (j >= gap && a[j - gap] > t) { a[j] = a[j - gap]; j -= gap; }
            a[j] = t;
        }
    }
}

static float median_f(float *a, int n)
{
    if (n <= 0) return 0.0f;
    sort_f(a, n);
    return a[n / 2];
}

/* two percentiles of v[0..n) over [-pi, pi] from one histogram of every 4th sample */
static void pct2_hist(const float *v, int n, float pct_a, float pct_b, float *out_a, float *out_b)
{
    for (int i = 0; i < HIST_BINS; i++) g_hist[i] = 0u;
    const float scale = (float)HIST_BINS / (2.0f * PI_F);
    uint32_t cnt = 0u;
    for (int k = 0; k < n; k += 4) {
        int b = (int)((v[k] + PI_F) * scale);
        b = b < 0 ? 0 : b;
        b = b >= HIST_BINS ? HIST_BINS - 1 : b;
        g_hist[b]++;
        cnt++;
    }
    uint32_t ta = (uint32_t)((float)cnt * pct_a * 0.01f);
    uint32_t tb = (uint32_t)((float)cnt * pct_b * 0.01f);
    uint32_t acc = 0u;
    int got_a = 0;
    *out_a = PI_F;
    *out_b = PI_F;
    for (int i = 0; i < HIST_BINS; i++) {
        acc += g_hist[i];
        if (!got_a && acc > ta) { *out_a = ((float)i + 0.5f) / scale - PI_F; got_a = 1; }
        if (acc > tb) { *out_b = ((float)i + 0.5f) / scale - PI_F; return; }
    }
}

/* centered boxcar of length len (>=1): window [k-h, k-h+len), h = len/2 */
static void boxcar(const float *in, float *out, int n, int len)
{
    if (len < 1) len = 1;
    if (len == 1 || n < 2 * len + 2) {
        for (int k = 0; k < n; k++) out[k] = in[k];
        return;
    }
    const int h = len / 2;
    if (len == 2) {
        for (int k = 1; k < n; k++) out[k] = 0.5f * (in[k - 1] + in[k]);
        out[0] = in[0];
        return;
    }
    const double inv = 1.0 / (double)len;
    double acc = 0.0;
    for (int i = 0; i < len; i++) acc += in[i];
    const int k0 = h;                    /* first k with a full window */
    const int k1 = n - (len - h);        /* last k with a full window */
    out[k0] = (float)(acc * inv);
    const float *add = &in[len];         /* in[k - h + len - 1] for k = k0 + 1 */
    const float *sub = &in[0];           /* in[k - h - 1]       for k = k0 + 1 */
    for (int k = k0 + 1; k <= k1; k++) {
        acc += (double)*add++ - (double)*sub++;
        out[k] = (float)(acc * inv);
    }
    for (int k = 0; k < k0; k++) out[k] = out[k0];
    for (int k = k1 + 1; k < n; k++) out[k] = out[k1];
}

#define DISC_BODY(S)                                                        \
    for (int k = 0; k < n; k++) {                                           \
        float ai = (float)q[(k) * (S)] - dci;                               \
        float aq = (float)q[(k) * (S) + 1] - dcq;                           \
        float bi = (float)q[(k + 1) * (S)] - dci;                           \
        float bq = (float)q[(k + 1) * (S) + 1] - dcq;                       \
        g_d[k] = f_atan2(ai * bq - aq * bi, ai * bi + aq * bq);             \
    }

static void disc_stride4(const int16_t *q, int n, float dci, float dcq) { DISC_BODY(4) }
static void disc_stride2(const int16_t *q, int n, float dci, float dcq) { DISC_BODY(2) }
static void disc_generic(const int16_t *q, int n, uint32_t stride, float dci, float dcq)
{
    const int S = (int)stride;
    DISC_BODY(S)
}

/* Post-detection combine of two antennas sampled together ([Ia,Qa,Ib,Qb] steps):
 * arg of the summed differential products.  Each product carries its antenna's
 * power as weight and the antennas' carrier phases cancel inside each product. */
static void disc_mrc4(const int16_t *q, int n, float ai0, float aq0, float bi0, float bq0)
{
    for (int k = 0; k < n; k++) {
        const int16_t *u = q + 4 * k, *v = q + 4 * (k + 1);
        float a0i = (float)u[0] - ai0, a0q = (float)u[1] - aq0;
        float a1i = (float)v[0] - ai0, a1q = (float)v[1] - aq0;
        float b0i = (float)u[2] - bi0, b0q = (float)u[3] - bq0;
        float b1i = (float)v[2] - bi0, b1q = (float)v[3] - bq0;
        float rea = a0i * a1i + a0q * a1q, ima = a0i * a1q - a0q * a1i;
        float reb = b0i * b1i + b0q * b1q, imb = b0i * b1q - b0q * b1i;
        g_d[k] = f_atan2(ima + imb, rea + reb);
    }
}

/* Lane quality for the diversity choice, from a sparse sample of the snapshot:
 * mean squared second difference of the FM discriminator (video content is the
 * same on both antennas, so the lane with less is the quieter one); an FM click
 * counts as a large error.  ~1/16 of the samples, 3 atan2 each. */
static float lane_quality(const int16_t *q, int n, float dci, float dcq)
{
    double acc = 0.0;
    int cnt = 0;
    for (int k = 0; k + 3 < n; k += 48) {
        float d[3];
        for (int j = 0; j < 3; j++) {
            const int16_t *u = q + 4 * (k + j), *v = q + 4 * (k + j + 1);
            float ai = (float)u[0] - dci, aq = (float)u[1] - dcq;
            float bi = (float)v[0] - dci, bq = (float)v[1] - dcq;
            d[j] = f_atan2(ai * bq - aq * bi, ai * bi + aq * bq);
        }
        if (f_abs(d[0]) > 2.6f || f_abs(d[1]) > 2.6f || f_abs(d[2]) > 2.6f) { acc += 4.0; cnt++; continue; }
        float h = d[1] - 0.5f * (d[0] + d[2]);
        acc += (double)(h * h);
        cnt++;
    }
    return cnt ? (float)(acc / (double)cnt) : 1.0e3f;
}

static int detect_pulses(const float *s, int n, float thr)
{
    int np = 0, in = 0, st = 0;
    for (int k = 1; k < n; k++) {
        int b = s[k] < thr;
        if (b && !in) {
            in = 1;
            st = k;
        } else if (!b && in) {
            in = 0;
            float a0 = s[st - 1], a1 = s[st];
            float fr = (a0 != a1) ? (a0 - thr) / (a0 - a1) : 0.0f;
            if (np < MAX_PULSES) {
                g_p[np].pos = (float)(st - 1) + fr;
                g_p[np].w = k - st;
                np++;
            }
        }
    }
    return np;
}

/* classify pulses at sample rate fs: fills g_h with H pulses, returns counts */
static int classify(int np, float fs, int *n_eq, int *n_br, float *br_pos, int br_max)
{
    int nh = 0, ne = 0, nb = 0;
    const float us = fs * 1e-6f;
    for (int i = 0; i < np; i++) {
        float wu = (float)g_p[i].w / us;
        if (wu >= 3.5f && wu <= 6.5f) {
            if (nh < MAX_H) g_h[nh++] = g_p[i].pos;
        } else if (wu >= 1.5f && wu < 3.5f) {
            ne++;
        } else if (wu >= 18.0f) {
            if (nb < br_max) br_pos[nb] = g_p[i].pos;
            nb++;
        }
    }
    if (n_eq) *n_eq = ne;
    if (n_br) *n_br = nb < br_max ? nb : br_max;
    return nh;
}

static int count_nominal(int nh, float fs)
{
    float nom = fs / 15734.2657f;
    int good = 0;
    for (int i = 1; i < nh; i++) {
        float sp = g_h[i] - g_h[i - 1];
        if (f_abs(sp - nom) < 0.03f * nom) good++;
    }
    return good;
}

static float window_mean(const float *a, int n, int i0, int i1)
{
    if (i0 < 0) i0 = 0;
    if (i1 > n) i1 = n;
    if (i1 <= i0) return 0.0f;
    float acc = 0.0f;
    for (int i = i0; i < i1; i++) acc += a[i];
    return acc / (float)(i1 - i0);
}

void cvbs_snap_init(cvbs_snap_t *st)
{
    uint8_t *p = (uint8_t *)st;
    for (uint32_t i = 0; i < sizeof(*st); i++) p[i] = 0;
    st->out_h = 240;
    for (int i = 0; i < CVBS_SNAP_H_MAX * CVBS_SNAP_W; i++) st->luma[i] = 16;
}

int cvbs_snap_decode_i16(cvbs_snap_t *st, const int16_t *iq, uint32_t n_in,
                         uint32_t stride, uint32_t lane, uint32_t fs_hint)
{
    st->seq++;
    st->lines_written = 0;
    st->vref = 0;
    st->n_h = st->n_eq = st->n_broad = 0;
    if (stride < 2) stride = 2;
    if (n_in > CVBS_SNAP_MAX_N) n_in = CVBS_SNAP_MAX_N;
    if (n_in < 20000u) return 0;
    const int n = (int)n_in - 1;              /* discriminator length */
    int mrc = ((lane == CVBS_SNAP_LANE_MRC || lane == CVBS_SNAP_LANE_DIV) && stride == 4u);
    const int div = mrc && lane == CVBS_SNAP_LANE_DIV;
    uint32_t li = mrc ? 0u : 2u * (lane & 1u);
    uint64_t prof_t0 = cvbs_snap_clock_us ? cvbs_snap_clock_us() : 0u;
    for (int i = 0; i < 8; i++) st->prof_us[i] = 0u;
    st->lines_rejected = 0;

    /* 0. DC of the lane(s) */
    int64_t mi = 0, mq = 0, mi2 = 0, mq2 = 0;
    {
        const int16_t *q = iq + li;
        if (mrc) {
            for (uint32_t k = 0; k < n_in; k++, q += 4) { mi += q[0]; mq += q[1]; mi2 += q[2]; mq2 += q[3]; }
        } else {
            for (uint32_t k = 0; k < n_in; k++, q += stride) { mi += q[0]; mq += q[1]; }
        }
    }
    float dci = (float)mi / (float)n_in, dcq = (float)mq / (float)n_in;
    st->lane_a_weight_pm = mrc ? 500u : (li ? 0u : 1000u);
    if (div) {
        /* Diversity: combine both antennas unless one is clearly noisier (or
         * distorted), then take the other one alone for this whole snapshot.
         * Switching per snapshot, not per line, keeps the levels consistent. */
        float dbi = (float)mi2 / (float)n_in, dbq = (float)mq2 / (float)n_in;
        float qa = lane_quality(iq, n, dci, dcq), qb = lane_quality(iq + 2, n, dbi, dbq);
        st->lane_q_a = qa; st->lane_q_b = qb;
        if (qa > DIV_RATIO * qb) { mrc = 0; li = 2u; dci = dbi; dcq = dbq; st->lane_a_weight_pm = 0u; }
        else if (qb > DIV_RATIO * qa) { mrc = 0; li = 0u; st->lane_a_weight_pm = 1000u; }
    }

    /* 1. FM discriminator (vectorizable: constant stride, no loop-carried state) */
    if (mrc) disc_mrc4(iq, n, dci, dcq, (float)mi2 / (float)n_in, (float)mq2 / (float)n_in);
    else if (stride == 4u) disc_stride4(iq + li, n, dci, dcq);
    else if (stride == 2u) disc_stride2(iq + li, n, dci, dcq);
    else disc_generic(iq + li, n, stride, dci, dcq);
    /* despiker (AnalG3N despike_bb_sample, reimplemented), behind st->despike (issue #72,
     * default off): replace a sample with the 3-tap median only when it deviates from that
     * median by more than DESPIKE_GATE, so clean video is untouched and single-sample FM
     * clicks are removed before the clamp. With the flag off the path is bit-identical. */
    if (st->despike) {
        for (int k = 1; k < n - 1; k++) {
            float s0 = g_d[k - 1], s1 = g_d[k], s2 = g_d[k + 1];
            float lo = f_min(f_min(s0, s1), s2);
            float hi = f_max(f_max(s0, s1), s2);
            float med = s0 + s1 + s2 - lo - hi;
            if (f_abs(s1 - med) > DESPIKE_GATE) g_d[k] = med;
        }
    }
    /* click clamp: |dphi| near pi is an FM click -> hold the previous value;
     * the flags feed the per-line quality gate in the render step.  With st->noclamp
     * the hold-last-good is skipped (clicks are still counted for diagnostics and the
     * quality gate), so the despiker can be measured in isolation (issue #72 step-1). */
    float last_good = 0.0f;
    uint32_t clicks = 0u;
    for (int k = 0; k < n; k++) {
        float d = g_d[k];
        int c = __builtin_fabsf(d) > 2.6f;
        clicks += (uint32_t)c;
        g_c[k] = (uint8_t)c;
        if (!st->noclamp) {
            d = c ? last_good : d;
            last_good = d;
            g_d[k] = d;
        }
    }
    st->clicks_pm = (uint32_t)((uint64_t)clicks * 1000u / (uint32_t)n);
    PROF(0);
    /* Whole snapshot unusable (no carrier / gain step): keep previous rows.
     * Partly noisy snapshots go on: bad lines are dropped one by one below. */
    if (st->clicks_pm > 250u) return 0;

    /* 2. sample rate: classify with each candidate, keep the one with most nominal H spacings */
    static const float cand[3] = { 15360000.0f, 7680000.0f, 30720000.0f };
    float fs = 0.0f;
    float s_fs = 0.0f;            /* rate g_s / np currently belong to */
    float br_pos[16];
    int n_eq = 0, n_br = 0, np = 0;
    float tip0 = 0.0f, thr = 0.0f;
    int hint_good = -1;
    if (fs_hint != 0u) {
        /* cheap path: try the expected rate first */
        float c = (float)fs_hint;
        boxcar(g_d, g_s, n, f_round(c * 1.0e-6f));
        float med;
        pct2_hist(g_s, n, 1.5f, 50.0f, &tip0, &med);
        thr = tip0 + 0.3f * (med - tip0);
        np = detect_pulses(g_s, n, thr);
        s_fs = c;
        int nh0 = classify(np, c, 0, 0, br_pos, 16);
        hint_good = count_nominal(nh0, c);
        if (hint_good >= 20) fs = c;
    }
    if (fs == 0.0f) {
        /* auto: the RXDFE may run at 7.68 / 15.36 / 30.72 MSPS */
        int best_good = hint_good;
        float best_fs = fs_hint ? (float)fs_hint : 15360000.0f;
        for (int c = 0; c < 3; c++) {
            if ((float)fs_hint == cand[c]) continue;
            boxcar(g_d, g_s, n, f_round(cand[c] * 1.0e-6f));
            float med;
            pct2_hist(g_s, n, 1.5f, 50.0f, &tip0, &med);
            thr = tip0 + 0.3f * (med - tip0);
            np = detect_pulses(g_s, n, thr);
            s_fs = cand[c];
            int nh = classify(np, cand[c], 0, 0, br_pos, 16);
            int good = count_nominal(nh, cand[c]);
            if (good > best_good) { best_good = good; best_fs = cand[c]; }
        }
        fs = best_fs;
    }
    const float us = fs * 1.0e-6f;
    if (s_fs != fs) {
        boxcar(g_d, g_s, n, f_round(us));
        float med;
        pct2_hist(g_s, n, 1.5f, 50.0f, &tip0, &med);
        thr = tip0 + 0.3f * (med - tip0);
        np = detect_pulses(g_s, n, thr);
    }
    st->fs = (uint32_t)fs;
    PROF(1);
    int nh = classify(np, fs, &n_eq, &n_br, br_pos, 16);
    if (nh < 16) return 0;

    /* 3. levels from the H pulses themselves: tip [1.0,3.5] us, back porch [5.6,8.6] us */
    int nl = 0;
    for (int i = 0; i < nh && nl < MAX_H; i++) {
        int p = (int)g_h[i];
        if (p + (int)(8.6f * us) >= n) break;
        g_tmp_a[nl] = window_mean(g_d, n, p + (int)(1.0f * us), p + (int)(3.5f * us));
        g_tmp_b[nl] = window_mean(g_d, n, p + (int)(5.6f * us), p + (int)(8.6f * us));
        nl++;
    }
    float tip = median_f(g_tmp_a, nl);
    float blank = median_f(g_tmp_b, nl);
    float sync_h = blank - tip;
    if (sync_h < 0.05f) return 0;
    thr = 0.5f * (tip + blank);
    np = detect_pulses(g_s, n, thr);
    nh = classify(np, fs, &n_eq, &n_br, br_pos, 16);
    st->n_h = (uint32_t)nh;
    st->n_eq = (uint32_t)n_eq;
    st->n_broad = (uint32_t)n_br;
    st->tip = tip;
    st->blank = blank;
    st->fs = (uint32_t)fs;
    if (nh < 16) return 0;

    PROF(2);
    /* 4. line period and standard */
    const float nom = fs / 15734.2657f;
    int ng = 0;
    for (int i = 1; i < nh && ng < MAX_H; i++) {
        float sp = g_h[i] - g_h[i - 1];
        if (f_abs(sp - nom) < 0.03f * nom) g_tmp_a[ng++] = sp;
    }
    float L = ng > 8 ? median_f(g_tmp_a, ng) : nom;
    st->line_samples = L;
    float rate = fs / L;
    int is_pal = (f_abs(rate - 15625.0f) < f_abs(rate - 15734.2657f));
    if (is_pal != st->is_pal) {
        st->is_pal = is_pal;
        st->out_h = is_pal ? 288 : 240;
        for (int r = 0; r < CVBS_SNAP_H_MAX; r++) st->row_seq[r] = 0u;
    }
    const float field_lines = is_pal ? 312.5f : 262.5f;
    const int first_active = is_pal ? 22 : 17;   /* lines after first broad pulse */
    const int out_h = st->out_h;

    /* 5. vertical references: first broad pulse of each cluster */
    float vref[4];
    int nv = 0;
    for (int i = 0; i < n_br && nv < 4; i++) {
        if (nv == 0 || br_pos[i] - vref[nv - 1] > 100.0f * L) vref[nv++] = br_pos[i];
    }
    if (nv == 0) return 0;
    st->vref = 1;
    /* Field parity.  H pulses are spaced by L, so u = (p - vref[0])/L has one common
     * fractional part uf for every line.  A line's number in its own field is u + d:
     * d = 0 after vref[0], d = +field_lines before it (the previous field) and
     * d = -(vref[v] - vref[0])/L after a later vref.  field_lines is x.5, so the two
     * sides of a field boundary sit half a line apart and each line's expected fraction
     * is uf + d (mod 1).  Rounding a line that sits near .5 would scatter lines over two
     * rows (jagged edges), so that fraction is removed per line before rounding.  (One
     * fraction for the whole snapshot put the side before vref[0] on x.5: Q1 in
     * docs/latency/PRIOR-ART.md.) */
    float uf = 0.0f;
    float vd[4];
    for (int v = 0; v < nv; v++) vd[v] = -0.5f * (float)f_round(2.0f * (vref[v] - vref[0]) / L);
    {
        int c = 0;
        for (int i = 0; i < nh && c < MAX_H; i++) {
            float u = (g_h[i] - vref[0]) / L;
            g_tmp_c[c++] = u - f_floor(u);
        }
        if (c >= 8) {
            float m0 = median_f(g_tmp_c, c);
            for (int i = 0; i < c; i++) { float f = g_tmp_c[i] + 0.5f; g_tmp_c[i] = f >= 1.0f ? f - 1.0f : f; }
            float m1 = median_f(g_tmp_c, c) - 0.5f;          /* median around the 0/1 wrap */
            uf = f_abs(m1) < 0.25f ? m1 : m0;                /* cluster near a whole line : elsewhere */
        }
    }
    st->ln_frac_x1000 = (int32_t)(line_frac(uf, 0.0f) * 1000.0f);

    /* 6. video low-pass + chroma notch (half-subcarrier comb) and line render */
    boxcar(g_d, g_v, n, f_round(fs / 8.0e6f));
    PROF(3);
    const float fsc = is_pal ? 4433618.75f : 3579545.45f;
    const float half = 0.5f * fs / fsc;
    const float act0 = (is_pal ? 10.5f : 9.5f) * us;
    const float actd = (is_pal ? 52.0f : 52.6f) * us;
    const float step = actd / (float)CVBS_SNAP_W;
    const float sync_glob = blank - tip;
    int written = 0, rejected = 0;
    /* Line levels for a TBC-style clamp: porch (lb) and sync height (sh) of every
     * line, later smoothed with a +-4 line median.  The porch is the FM carrier at
     * blanking, which only drifts slowly, so one noisy porch must not shift a row. */
    const int nlv = nh < MAX_H ? nh : MAX_H;
    for (int i = 0; i < nlv; i++) {
        int pi = (int)g_h[i];
        float lt = window_mean(g_d, n, pi + (int)(1.0f * us), pi + (int)(3.5f * us));
        float lb = window_mean(g_d, n, pi + (int)(5.6f * us), pi + (int)(8.6f * us));
        g_tmp_a[i] = lb;
        g_tmp_b[i] = lb - lt;
    }

    for (int i = 0; i < nh; i++) {
        float p = g_h[i];
        float ln;
        int vb = -1;
        for (int v = 0; v < nv; v++) if (vref[v] <= p) vb = v;
        if (vb >= 0) ln = (p - vref[vb]) / L;
        else         ln = (p - vref[0]) / L + field_lines;
        const float lf = line_frac(uf, vb >= 0 ? vd[vb] : field_lines);
#ifdef CVBS_SNAP_HOST_DEBUG
        cvbs_snap_debug_line(vb, ln, lf, line_frac(uf, 0.0f));
#endif
        int row = f_round(ln - lf) - first_active;
        if (row < 0 || row >= out_h) continue;
        if (st->row_seq[row] == st->seq) continue;
        if (p + act0 + actd + half + 2.0f >= (float)n) continue;

        int pi = (int)p;
        float lt = window_mean(g_d, n, pi + (int)(1.0f * us), pi + (int)(3.5f * us));
        float lb = window_mean(g_d, n, pi + (int)(5.6f * us), pi + (int)(8.6f * us));
        float sh = lb - lt;
        /* Per-line quality gate: FM clicks inside the line, or a sync height far
         * from the field's, mean this line is noise -> keep the older row. */
        {
            int ce = pi + (int)(act0 + actd + half) + 2;
            if (ce > n) ce = n;
            int nc = 0;
            for (int k = pi; k < ce; k++) nc += g_c[k];
            if (nc > LINE_CLICKS_MAX || !(sh > 0.6f * sync_glob && sh < 1.6f * sync_glob)) {
                rejected++;
                continue;
            }
        }
        /* 40 IRE sync height -> 100 IRE = 255 : gain = 255 * 40 / (100 * sh).
         * Level and gain come from the median of the neighbouring lines that look
         * like this one (sync height within the gate), not from this line alone. */
        float lb_m = lb, sh_m = sh;
        if (i < nlv) {
            float wl[9], ws[9];
            int c = 0;
            for (int j = i - 4; j <= i + 4; j++) {
                if (j < 0 || j >= nlv) continue;
                if (f_abs(g_h[j] - g_h[i]) > 6.0f * L) continue;
                float shj = g_tmp_b[j];
                if (!(shj > 0.6f * sync_glob && shj < 1.6f * sync_glob)) continue;
                wl[c] = g_tmp_a[j]; ws[c] = shj; c++;
            }
            if (c >= 3) { lb_m = median_f(wl, c); sh_m = median_f(ws, c); }
        }
        lb = lb_m;
        float gain = 102.0f / sh_m;

        uint8_t *dst = &st->luma[row * CVBS_SNAP_W];
        if (p + act0 - half - 1.0f < 0.0f) continue;
        const float base = p + act0;
        const float bias = -lb * gain + 0.5f;
        for (int x = 0; x < CVBS_SNAP_W; x++) {
            float pos = base + (float)x * step;
            float pm = pos - half, pp = pos + half;
            int i0 = (int)pos, im = (int)pm, ip = (int)pp;
            float f0 = pos - (float)i0, fm = pm - (float)im, fp = pp - (float)ip;
            float c  = g_v[i0] + f0 * (g_v[i0 + 1] - g_v[i0]);
            float cm = g_v[im] + fm * (g_v[im + 1] - g_v[im]);
            float cp = g_v[ip] + fp * (g_v[ip + 1] - g_v[ip]);
            float y = 0.5f * c + 0.25f * (cm + cp);
            float val = y * gain + bias;
            val = val < 0.0f ? 0.0f : val;
            val = val > 255.0f ? 255.0f : val;
            dst[x] = (uint8_t)(int)val;
        }
        st->row_seq[row] = st->seq;
        written++;
    }
    st->lines_written = (uint32_t)written;
    st->lines_rejected = (uint32_t)rejected;
    PROF(4);
    if (written > 0) st->last_good_seq = st->seq;
    return written;
}

uint32_t cvbs_snap_find_run(const uint8_t *buf, uint32_t nbytes, uint32_t rot_off,
                            int pair, uint32_t bad_lo, uint32_t bad_hi,
                            uint32_t *out_start)
{
    const uint32_t blk = 4096u;
    uint32_t nblk = nbytes / blk;
    uint32_t best = 0u, best_s = 0u, cur = 0u, cur_s = 0u;
    for (uint32_t b = 0; b <= nblk; b++) {
        int ok = 0;
        if (b < nblk) {
            uint32_t phys = (b * blk + rot_off) % nbytes;
            int foreign = (bad_hi > bad_lo) &&
                          !(phys + blk <= bad_lo || phys >= bad_hi);
            if (!foreign) {
                const int16_t *v = (const int16_t *)(buf + b * blk);
                int maxa = 0, lane1_nz = 0, over = 0;
                /* every 7th step of the 512 in a block is enough to tell the formats apart */
                for (uint32_t k = 0; k < blk / 8u; k += 7u) {
                    int a0 = v[4 * k], a1 = v[4 * k + 1];
                    int b0 = v[4 * k + 2], b1 = v[4 * k + 3];
                    int m = a0 < 0 ? -a0 : a0;
                    int m1 = a1 < 0 ? -a1 : a1;
                    if (m1 > m) m = m1;
                    if (m > maxa) maxa = m;
                    if (b0 | b1) lane1_nz = 1;
                    if (m > 2048 || b0 > 2048 || b0 < -2048 || b1 > 2048 || b1 < -2048) over = 1;
                }
                ok = !over && maxa > 8 && (pair ? lane1_nz : !lane1_nz);
            }
        }
        if (ok) {
            if (cur == 0u) cur_s = b;
            cur++;
        } else {
            if (cur > best) { best = cur; best_s = cur_s; }
            cur = 0u;
        }
    }
    if (out_start) *out_start = best_s * blk;
    return best * blk;
}

void cvbs_snap_blit_640x360(const cvbs_snap_t *st, uint32_t *dst_argb, int dst_stride_px)
{
    int src_h = st->out_h > 0 ? st->out_h : 240;
    for (int y = 0; y < 360; y++) {
        /* linear vertical interpolation */
        int num = y * (src_h - 1);
        int sy = num / 359;
        int fr = ((num % 359) * 256) / 359;      /* 0..255 */
        int sy2 = sy + 1 < src_h ? sy + 1 : sy;
        const uint8_t *a = &st->luma[sy * CVBS_SNAP_W];
        const uint8_t *b = &st->luma[sy2 * CVBS_SNAP_W];
        uint32_t *dst = &dst_argb[y * dst_stride_px];
        for (int x = 0; x < CVBS_SNAP_W; x++) {
            uint32_t g = (uint32_t)((a[x] * (256 - fr) + b[x] * fr) >> 8);
            dst[x] = 0xff000000u | (g << 16) | (g << 8) | g;
        }
    }
}
