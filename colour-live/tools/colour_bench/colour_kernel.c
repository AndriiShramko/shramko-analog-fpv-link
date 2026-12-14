/* SPDX-License-Identifier: AGPL-3.0-or-later
 * See colour_kernel.h. Three renders of one row's chroma:
 *   ck_render_ref  - the arithmetic of PR #93 colour_render (full rate), rewritten;
 *   ck_render_half - the arithmetic of PR #114 (CVS_HALF_CHROMA 1);
 *   ck_render_fast - the same maths without serial dependency chains, so the compiler (or NEON) can vectorise it:
 *       1. gather: one contiguous pass when the span does not wrap the ring;
 *       2. pixel positions computed as fp0 + x * step instead of a running float sum;
 *       3. comb in its own pass (independent per pixel), LO by 4-lane rotation (lo0 * conj(z)^x) instead of the
 *          one-pixel recurrence, so 4 pixels advance at once;
 *       4. the 7-tap boxcar per pair as a direct 8-term sum instead of a running sum.
 *   None of these change what is computed, only the order of float operations; the bench measures the difference.
 */
#include "colour_kernel.h"
#include <math.h>
#include <string.h>
#include <time.h>
#if defined(__aarch64__) && defined(CK_NEON)
#include <arm_neon.h>
#endif

#define CK_NOINLINE __attribute__((noinline))
#define TWO_PI 6.283185307179586476925286766559

static inline int64_t ifl(double x) { int64_t i = (int64_t)x; return i - (int64_t)(x < (double)i); }

void ck_geometry(ck_state_t *st, uint32_t fs_hz)
{
    const double fs = (double)fs_hz, fsc = 3579545.45;
    st->us = fs * 1.0e-6;
    st->act0 = 9.5 * st->us;
    st->actd = 52.6 * st->us;
    st->half = 0.5 * fs / fsc;
    st->step = st->actd / (double)CK_W;
    st->span = (int32_t)(st->act0 + 639.0 * st->step + 2.0 * st->half) - (int32_t)(st->act0 - st->half) + 6;
    if (st->span > CK_SPAN_MAX) st->span = CK_SPAN_MAX;
    uint64_t a = 315000000ull, b = 88ull * (uint64_t)fs_hz, x = a, y = b;
    while (y) { uint64_t t = x % y; x = y; y = t; }
    st->sc_p = a / x;
    st->sc_q = b / x;
    st->w_sc = TWO_PI * (double)st->sc_p / (double)st->sc_q;
    st->Ln = fs / (fsc * 2.0 / 455.0);   /* NTSC line: 455 / 2 subcarrier cycles */
}

static inline double sc_phase(const ck_state_t *st, uint64_t A)
{
    return TWO_PI * (double)(((A % st->sc_q) * st->sc_p) % st->sc_q) / (double)st->sc_q;
}
static inline float lerpf(const float *x, float p)
{
    int i = (int)p;
    return x[i] + (p - (float)i) * (x[i + 1] - x[i]);
}
static inline uint8_t u8f(float v)
{
    int iv = (int)(v + 0.5f);
    return (uint8_t)(iv < 0 ? 0 : (iv > 255 ? 255 : iv));
}
static double now_ns(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec * 1e9 + (double)t.tv_nsec;
}

/* shared per-row set-up (cheap, a few transcendental calls): identical in all variants */
typedef struct { int64_t i0; int32_t n; float fp0, step, half, lo_re, lo_im, osc_dc, osc_ds; double dph; } ck_setup_t;

static void setup(const ck_state_t *st, double e, ck_setup_t *s)
{
    const int64_t ifl0 = ifl(e + st->act0 - st->half) - 1;
    s->i0 = ifl0 - 1;
    s->n = st->span + 1;
    float pll_amp = sqrtf(st->pll_c * st->pll_c + st->pll_s * st->pll_s);
    float acc_mul = (pll_amp > 0.025f) ? (0.15f / pll_amp) : 1.0f;
    if (acc_mul < 0.25f) acc_mul = 0.25f;
    if (acc_mul > 2.40f) acc_mul = 2.40f;
    const float c_gain = 2.35f * st->c_sat * acc_mul;
    const double w_sc = st->w_sc, w_sc_eff = w_sc + (double)st->fsc_dphi / st->Ln;
    const double cb_mid = 6.55 * st->us;
    const double fp0 = e - (double)s->i0 + st->act0;
    s->dph = w_sc_eff * st->step;
    s->osc_dc = (float)cos(s->dph);
    s->osc_ds = (float)sin(s->dph);
    double ph = sc_phase(st, st->base + (uint64_t)s->i0) + w_sc * fp0 +
                (w_sc_eff - w_sc) * ((e - (double)ifl(e)) + st->act0 - cb_mid);
    float c0 = (float)cos(ph), s0 = (float)sin(ph);
    const float c_scale = 0.5f * c_gain * st->c_inv_span;
    s->lo_re =  (c0 * st->ref_c - s0 * st->ref_s) * c_scale;
    s->lo_im = -(s0 * st->ref_c + c0 * st->ref_s) * c_scale;
    s->fp0 = (float)fp0;
    s->step = (float)st->step;
    s->half = (float)st->half;
}

static const float KU = 255.0f * 1.14673f * 1.285f / 14.0f, KV = 255.0f * 0.81312f * 1.285f / 14.0f;

/* ---------------- reference: PR #93 order of operations ---------------- */
CK_NOINLINE static void gather_ref(ck_state_t *st, const ck_setup_t *s)
{
    for (int32_t j = 0; j < s->n; j++) {
        uint64_t k = (uint64_t)(s->i0 + j);
        st->cx[j] = (float)(int32_t)(st->pre[k & CK_MASK] - st->pre[(k - 1u) & CK_MASK]);
    }
}
CK_NOINLINE static void pixel_ref(ck_state_t *st, const ck_setup_t *s, int half_rate)
{
    const float *xr = st->cx;
    float *u_raw = st->cu + 3, *v_raw = st->cv + 3;
    float lo_re = s->lo_re, lo_im = s->lo_im, fpos = s->fp0;
    if (!half_rate) {
        for (int x = 0; x < CK_W; x++, fpos += s->step) {
            float raw = lerpf(xr, fpos);
            float avg = 0.5f * (lerpf(xr, fpos - s->half) + lerpf(xr, fpos + s->half));
            float c = raw - avg;
            u_raw[x] = c * lo_re;
            v_raw[x] = c * lo_im;
            float nr = lo_re * s->osc_dc + lo_im * s->osc_ds;
            lo_im    = lo_im * s->osc_dc - lo_re * s->osc_ds;
            lo_re    = nr;
        }
    } else {
        const float dc2 = s->osc_dc * s->osc_dc - s->osc_ds * s->osc_ds, ds2 = 2.0f * s->osc_dc * s->osc_ds;
        for (int x = 0; x < CK_W; x += 2, fpos += 2.0f * s->step) {
            float raw = lerpf(xr, fpos);
            float avg = 0.5f * (lerpf(xr, fpos - s->half) + lerpf(xr, fpos + s->half));
            float c = raw - avg, du = c * lo_re, dv = c * lo_im;
            u_raw[x] = du; u_raw[x + 1] = du;
            v_raw[x] = dv; v_raw[x + 1] = dv;
            float nr = lo_re * dc2 + lo_im * ds2;
            lo_im    = lo_im * dc2 - lo_re * ds2;
            lo_re    = nr;
        }
    }
}
CK_NOINLINE static void box_ref(ck_state_t *st)
{
    float *u_pad = st->cu, *v_pad = st->cv, *u_raw = st->cu + 3, *v_raw = st->cv + 3;
    u_pad[0] = u_pad[1] = u_pad[2] = u_raw[0];
    v_pad[0] = v_pad[1] = v_pad[2] = v_raw[0];
    u_raw[CK_W] = u_raw[CK_W + 1] = u_raw[CK_W + 2] = u_raw[CK_W - 1];
    v_raw[CK_W] = v_raw[CK_W + 1] = v_raw[CK_W + 2] = v_raw[CK_W - 1];
    float us = u_pad[0] + u_pad[1] + u_pad[2] + u_pad[3] + u_pad[4] + u_pad[5] + u_pad[6];
    float vs = v_pad[0] + v_pad[1] + v_pad[2] + v_pad[3] + v_pad[4] + v_pad[5] + v_pad[6];
    for (int x = 0; x < CK_W; x += 2) {
        float u2 = us, v2 = vs;
        us += u_pad[x + 7] - u_pad[x];
        vs += v_pad[x + 7] - v_pad[x];
        u2 += us; v2 += vs;
        if (x + 8 < CK_W + 6) { us += u_pad[x + 8] - u_pad[x + 1]; vs += v_pad[x + 8] - v_pad[x + 1]; }
        st->uv[x] = u8f(128.0f + KU * u2);
        st->uv[x + 1] = u8f(128.0f + KV * v2);
    }
}

/* "truth": same filter, every quantity in double, positions and LO phase computed exactly per pixel */
static void pixel_truth(ck_state_t *st, double e)
{
    const int64_t i0 = ifl(e + st->act0 - st->half) - 2;
    float pll_amp = sqrtf(st->pll_c * st->pll_c + st->pll_s * st->pll_s);
    float acc_mul = (pll_amp > 0.025f) ? (0.15f / pll_amp) : 1.0f;
    if (acc_mul < 0.25f) acc_mul = 0.25f;
    if (acc_mul > 2.40f) acc_mul = 2.40f;
    const double c_scale = 0.5 * 2.35 * st->c_sat * acc_mul * st->c_inv_span;
    const double w_sc = st->w_sc, w_eff = w_sc + (double)st->fsc_dphi / st->Ln;
    const double fp0 = e - (double)i0 + st->act0, cb_mid = 6.55 * st->us;
    const double ph0 = sc_phase(st, st->base + (uint64_t)i0) + w_sc * fp0 + (w_eff - w_sc) * ((e - (double)ifl(e)) + st->act0 - cb_mid);
    const double rc = st->ref_c, rs = st->ref_s;
    const float *xr = st->cx;
    for (int x = 0; x < CK_W; x++) {
        double p = fp0 + (double)x * st->step, pm = p - st->half, pp = p + st->half;
        int i = (int)p, im = (int)pm, ip = (int)pp;
        double raw = xr[i] + (p - i) * ((double)xr[i + 1] - xr[i]);
        double a = xr[im] + (pm - im) * ((double)xr[im + 1] - xr[im]);
        double b = xr[ip] + (pp - ip) * ((double)xr[ip + 1] - xr[ip]);
        double c = raw - 0.5 * (a + b), ph = ph0 + (double)x * w_eff * st->step;
        double co = cos(ph), si = sin(ph);
        st->cu[3 + x] = (float)(c * (co * rc - si * rs) * c_scale);
        st->cv[3 + x] = (float)(-c * (si * rc + co * rs) * c_scale);
    }
}
void ck_render_truth(ck_state_t *st, double e)
{
    ck_setup_t s; setup(st, e, &s); gather_ref(st, &s); pixel_truth(st, e);
    /* boxcar in double */
    float *up = st->cu, *vp = st->cv;
    up[0] = up[1] = up[2] = up[3]; vp[0] = vp[1] = vp[2] = vp[3];
    up[CK_W + 3] = up[CK_W + 4] = up[CK_W + 5] = up[CK_W + 2]; vp[CK_W + 3] = vp[CK_W + 4] = vp[CK_W + 5] = vp[CK_W + 2];
    for (int x = 0; x < CK_W; x += 2) {
        double u2 = (double)up[x] + up[x + 7], v2 = (double)vp[x] + vp[x + 7];
        for (int k = 1; k <= 6; k++) { u2 += 2.0 * up[x + k]; v2 += 2.0 * vp[x + k]; }
        st->uv[x] = u8f((float)(128.0 + (double)KU * u2));
        st->uv[x + 1] = u8f((float)(128.0 + (double)KV * v2));
    }
}

void ck_render_ref(ck_state_t *st, double e)
{
    ck_setup_t s; setup(st, e, &s); gather_ref(st, &s); pixel_ref(st, &s, 0); box_ref(st);
}
void ck_render_half(ck_state_t *st, double e)
{
    ck_setup_t s; setup(st, e, &s); gather_ref(st, &s); pixel_ref(st, &s, 1); box_ref(st);
}
void ck_render_ref_prof(ck_state_t *st, double e, ck_prof_t *p)
{
    ck_setup_t s; setup(st, e, &s);
    double t0 = now_ns(); gather_ref(st, &s);
    double t1 = now_ns(); pixel_ref(st, &s, 0);
    double t2 = now_ns(); box_ref(st);
    double t3 = now_ns();
    p->gather += t1 - t0; p->pixel += t2 - t1; p->box += t3 - t2;
}

/* ---------------- fast: same maths, no serial chains ---------------- */
CK_NOINLINE static void gather_fast(ck_state_t *st, const ck_setup_t *s)
{
    const uint32_t r = (uint32_t)(uint64_t)(s->i0 - 1) & CK_MASK;
    if (r + (uint32_t)s->n + 1u <= CK_RING) {             /* no wrap: one contiguous, vectorisable pass */
        const uint32_t *restrict p = st->pre + r;
        float *restrict x = st->cx;
        int32_t j = 0;
#if defined(__aarch64__) && defined(CK_NEON)
        for (; j + 4 <= s->n; j += 4) {
            uint32x4_t d = vsubq_u32(vld1q_u32(p + j + 1), vld1q_u32(p + j));
            vst1q_f32(x + j, vcvtq_f32_s32(vreinterpretq_s32_u32(d)));
        }
#endif
        for (; j < s->n; j++) x[j] = (float)(int32_t)(p[j + 1] - p[j]);
    } else {
        gather_ref(st, s);
    }
}

CK_NOINLINE static void pixel_fast(ck_state_t *st, const ck_setup_t *s)
{
    const float *restrict xr = st->cx;
    float *restrict cd = st->cd;
    const float fp0 = s->fp0, step = s->step, hf = s->half;
#if defined(__aarch64__) && defined(CK_NEON) && !defined(CK_ACC_POS) && !defined(CK_REF_LO)
    {
        /* comb + demod fused, 4 pixels per step. Each two-tap interpolation fetches x[i], x[i+1] with one LD2 (lane),
           so the gather is 3 loads per pixel instead of 6 scalar loads plus 3 int->float conversions of the index. */
        float lr[4], li[4];
        lr[0] = s->lo_re; li[0] = s->lo_im;
        for (int l = 1; l < 4; l++) {
            lr[l] = lr[l - 1] * s->osc_dc + li[l - 1] * s->osc_ds;
            li[l] = li[l - 1] * s->osc_dc - lr[l - 1] * s->osc_ds;
        }
        float32x4_t vr = vld1q_f32(lr), vi = vld1q_f32(li);
        const float32x4_t c4 = vdupq_n_f32((float)cos(4.0 * s->dph)), s4 = vdupq_n_f32((float)sin(4.0 * s->dph));
        const float32x4_t vstep = vdupq_n_f32(step), vhf = vdupq_n_f32(hf), vfp0 = vdupq_n_f32(fp0);
        const float32x4_t four = vdupq_n_f32(4.0f), halfv = vdupq_n_f32(0.5f);
        static const float lane0[4] = {0.0f, 1.0f, 2.0f, 3.0f};
        float32x4_t vx = vld1q_f32(lane0);
        float *restrict u_raw = st->cu + 3, *restrict v_raw = st->cv + 3;
#define CK_LD2(q, iv, l) q = vld2q_lane_f32(xr + vgetq_lane_s32(iv, l), q, l)
        for (int x = 0; x < CK_W; x += 4, vx = vaddq_f32(vx, four)) {
            const float32x4_t p = vaddq_f32(vfp0, vmulq_f32(vx, vstep));
            const float32x4_t pm = vsubq_f32(p, vhf), pp = vaddq_f32(p, vhf);
            const int32x4_t i = vcvtq_s32_f32(p), im = vcvtq_s32_f32(pm), ip = vcvtq_s32_f32(pp);
            /* every lane is loaded below: fresh registers, no value carried from the last step */
            const float32x4_t z = vdupq_n_f32(0.0f);
            float32x4x2_t q0 = {{z, z}}, qm = q0, qp = q0;
            CK_LD2(q0, i, 0);  CK_LD2(q0, i, 1);  CK_LD2(q0, i, 2);  CK_LD2(q0, i, 3);
            CK_LD2(qm, im, 0); CK_LD2(qm, im, 1); CK_LD2(qm, im, 2); CK_LD2(qm, im, 3);
            CK_LD2(qp, ip, 0); CK_LD2(qp, ip, 1); CK_LD2(qp, ip, 2); CK_LD2(qp, ip, 3);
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
#undef CK_LD2
        (void)cd;
        return;
    }
#endif
    /* pass A: comb, independent per pixel (3 two-tap interpolations) */
#ifdef CK_ACC_POS
    float pacc = fp0;
    for (int x = 0; x < CK_W; x++, pacc += step) {
        const float p = pacc, pm = p - hf, pp = p + hf;
#else
    for (int x = 0; x < CK_W; x++) {
        const float p = fp0 + (float)x * step, pm = p - hf, pp = p + hf;
#endif
        const int i = (int)p, im = (int)pm, ip = (int)pp;
        const float raw = xr[i] + (p - (float)i) * (xr[i + 1] - xr[i]);
        const float a = xr[im] + (pm - (float)im) * (xr[im + 1] - xr[im]);
        const float b = xr[ip] + (pp - (float)ip) * (xr[ip + 1] - xr[ip]);
        cd[x] = raw - 0.5f * (a + b);
    }
#ifdef CK_REF_LO
    { float lr0 = s->lo_re, li0 = s->lo_im; float *u = st->cu + 3, *v = st->cv + 3;
      for (int x = 0; x < CK_W; x++) { u[x] = cd[x] * lr0; v[x] = cd[x] * li0;
        float nr = lr0 * s->osc_dc + li0 * s->osc_ds; li0 = li0 * s->osc_dc - lr0 * s->osc_ds; lr0 = nr; }
      return; }
#endif
    /* pass B: LO in 4 lanes, lane l at pixel x = 4 m + l holds lo0 * conj(z)^x; each step multiplies by conj(z)^4 */
    float lr[4], li[4];
    lr[0] = s->lo_re; li[0] = s->lo_im;
    for (int l = 1; l < 4; l++) {
        lr[l] = lr[l - 1] * s->osc_dc + li[l - 1] * s->osc_ds;
        li[l] = li[l - 1] * s->osc_dc - lr[l - 1] * s->osc_ds;
    }
    const float d4c = (float)cos(4.0 * s->dph), d4s = (float)sin(4.0 * s->dph);
    float *restrict u_raw = st->cu + 3, *restrict v_raw = st->cv + 3;
#if defined(__aarch64__) && defined(CK_NEON)
    float32x4_t vr = vld1q_f32(lr), vi = vld1q_f32(li);
    const float32x4_t c4 = vdupq_n_f32(d4c), s4 = vdupq_n_f32(d4s);
    for (int x = 0; x < CK_W; x += 4) {
        float32x4_t c = vld1q_f32(cd + x);
        vst1q_f32(u_raw + x, vmulq_f32(c, vr));
        vst1q_f32(v_raw + x, vmulq_f32(c, vi));
        float32x4_t nr = vfmaq_f32(vmulq_f32(vr, c4), vi, s4);
        vi = vfmsq_f32(vmulq_f32(vi, c4), vr, s4);
        vr = nr;
    }
#else
    for (int x = 0; x < CK_W; x += 4) {
        for (int l = 0; l < 4; l++) {
            u_raw[x + l] = cd[x + l] * lr[l];
            v_raw[x + l] = cd[x + l] * li[l];
        }
        for (int l = 0; l < 4; l++) {
            float nr = lr[l] * d4c + li[l] * d4s;
            li[l]    = li[l] * d4c - lr[l] * d4s;
            lr[l]    = nr;
        }
    }
#endif
}

CK_NOINLINE static void box_fast(ck_state_t *st)
{
#ifdef CK_REF_BOX
    box_ref(st); return;
#endif
    float *restrict up = st->cu, *restrict vp = st->cv;
    up[0] = up[1] = up[2] = up[3];
    vp[0] = vp[1] = vp[2] = vp[3];
    up[CK_W + 3] = up[CK_W + 4] = up[CK_W + 5] = up[CK_W + 2];
    vp[CK_W + 3] = vp[CK_W + 4] = vp[CK_W + 5] = vp[CK_W + 2];
    uint8_t *restrict o = st->uv;
#if defined(__aarch64__) && defined(CK_NEON)
    {
        /* 8 pairs per step. With E[j] = pad[2j], O[j] = pad[2j+1] (LD2 de-interleaves), the pair at x = 2j is
           E[j] + 2 (O[j] + E[j+1] + O[j+1] + E[j+2] + O[j+2] + E[j+3]) + O[j+3]. Rounding as u8f: +0.5, truncate,
           saturate to 0..255 (SQXTUN / UQXTN). */
        const float32x4_t ku = vdupq_n_f32(KU), kv = vdupq_n_f32(KV), c128 = vdupq_n_f32(128.0f), h = vdupq_n_f32(0.5f);
        const float32x4_t two = vdupq_n_f32(2.0f);
#define CK_BOX(pad, j) ({ float32x4x2_t a0 = vld2q_f32(pad + 2 * (j)), a1 = vld2q_f32(pad + 2 * (j) + 2), \
                               a2 = vld2q_f32(pad + 2 * (j) + 4), a3 = vld2q_f32(pad + 2 * (j) + 6); \
            float32x4_t in = vaddq_f32(vaddq_f32(vaddq_f32(a0.val[1], a1.val[0]), vaddq_f32(a1.val[1], a2.val[0])), \
                                       vaddq_f32(a2.val[1], a3.val[0])); \
            vfmaq_f32(vaddq_f32(a0.val[0], a3.val[1]), two, in); })
#define CK_Q(k, sum) vqmovun_s32(vcvtq_s32_f32(vaddq_f32(vaddq_f32(c128, vmulq_f32(k, sum)), h)))
        for (int j = 0; j < CK_W / 2; j += 8) {
            uint8x8x2_t w;
            w.val[0] = vqmovn_u16(vcombine_u16(CK_Q(ku, CK_BOX(up, j)), CK_Q(ku, CK_BOX(up, j + 4))));
            w.val[1] = vqmovn_u16(vcombine_u16(CK_Q(kv, CK_BOX(vp, j)), CK_Q(kv, CK_BOX(vp, j + 4))));
            vst2_u8(o + 2 * j, w);
        }
#undef CK_BOX
#undef CK_Q
        return;
    }
#endif
    /* pair at x: (sum pad[x..x+6]) + (sum pad[x+1..x+7]) = pad[x] + 2 (pad[x+1] + .. + pad[x+6]) + pad[x+7] */
    for (int x = 0; x < CK_W; x += 2) {
        float u2 = up[x] + up[x + 7] + 2.0f * (up[x + 1] + up[x + 2] + up[x + 3] + up[x + 4] + up[x + 5] + up[x + 6]);
        float v2 = vp[x] + vp[x + 7] + 2.0f * (vp[x + 1] + vp[x + 2] + vp[x + 3] + vp[x + 4] + vp[x + 5] + vp[x + 6]);
        o[x] = u8f(128.0f + KU * u2);
        o[x + 1] = u8f(128.0f + KV * v2);
    }
}

void ck_render_fast(ck_state_t *st, double e)
{
    ck_setup_t s; setup(st, e, &s); gather_fast(st, &s); pixel_fast(st, &s); box_fast(st);
}
void ck_render_fast_prof(ck_state_t *st, double e, ck_prof_t *p)
{
    ck_setup_t s; setup(st, e, &s);
    double t0 = now_ns(); gather_fast(st, &s);
    double t1 = now_ns(); pixel_fast(st, &s);
    double t2 = now_ns(); box_fast(st);
    double t3 = now_ns();
    p->gather += t1 - t0; p->pixel += t2 - t1; p->box += t3 - t2;
}
