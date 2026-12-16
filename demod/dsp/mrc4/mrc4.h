/* SPDX-License-Identifier: AGPL-3.0-or-later
 * mrc4.h — integer-only 4-antenna maximal-ratio combining, 8-bit I/Q in and out.
 *
 * Ported for shramko-analog-fpv-link (issue #189) from the tinkglass analog mod:
 *   tinkglass-org/tinkglass, mods/analog/hook/cp_mrc4.h (AGPL-3.0-or-later).
 * In tinkglass the same header is shared by the Sparrow2 CP Cortex-M7 hook
 * (mods/analog/hook/cp_hook.c) and a host unit test; the goggles filter the combined
 * result and take its phase (mods/analog/view/iqlp.c): the channel filter only helps
 * before the phase, and it does not fit in here.
 *
 * What it does. The streaming path has several receive antennas (8-bit I/Q each). An
 * equal-gain sum lets a weak or phase-rotated antenna drag the sum down. Maximal-ratio
 * combining gives every antenna its own complex weight — the conjugate of its running
 * correlation with the strongest ("reference") antenna — so each antenna is pulled onto
 * the reference in phase and scaled by how well it correlates, and the sum is the
 * maximum-ratio estimate of the signal. The weights are recomputed every MRC4_W_BLOCK
 * samples from every MRC4_W_STEP-th sample (the antennas move, so one static weight set
 * loses 2-6 dB against per-block weights, simulated in tinkglass), with an integer-only
 * normalisation into int8: sum |W| <= MRC4_W_SUM and max |W| <= 127. No float, no libm,
 * no libc — it links into both the Cortex-M7 radio-core hook and the host.
 *
 * Differences from the tinkglass original (this port):
 *   - The Cortex-M7 zero-spill Thumb-2 DSP assembly inner loop (cp_mrc4_asm, the
 *     30.1 cycles/sample measured path) is NOT ported; only the portable C path is kept.
 *     The asm version is a later optimisation for the radio core and does not change the
 *     algorithm, the weights or the output. It stays available in tinkglass to port from.
 *   - Renamed to the mrc4_ / MRC4_ namespace to match this repo's demod/dsp modules.
 *   - The `../view/iq_pack.h` include of the original is dropped (nothing from it is used
 *     by this header); the input packing is documented below.
 * The weight maths, the reference selection, the IIR smoothing and the integer
 * normalisation are unchanged from the original.
 *
 * Input packing. `src` points at 4-antenna 8-bit I/Q. With stride 2 each sample is two
 * uint32 words: word0 = [I0,Q0,I1,Q1] and word1 = [I2,Q2,I3,Q3], each byte an int8, so
 * antenna a sits in byte 2a (I) and 2a+1 (Q) of the two words. With stride 4 the second
 * pair of words is averaged into the first (shadd8) for the 16-bit-packed variant.
 * `dst` receives 2n bytes of combined [I Q], each an int8.
 */
#ifndef MRC4_H
#define MRC4_H

#include <stdint.h>

#ifndef MRC4_W_BLOCK
/* samples with weights of their own, as a frame of the goggles' combining (mrc4.c): with one set for 4 frames moving
 * antennas lost 2 to 6 dB against it (simulated) */
#define MRC4_W_BLOCK 4096u
#endif
#define MRC4_W_STEP  64u                  /* the weights come from every 64th sample */
#define MRC4_W_SUM 252                    /* sum of |W| at most */

typedef struct {
    int32_t p[4], cr[4], ci[4];         /* smoothed power & correlation with ref */
    int32_t ref;
    int32_t have;
    int8_t  W[8];                       /* cached MRC weights */
    int32_t b[2];                       /* cached DC bias */
} mrc4_t;

static inline void mrc4_reset(mrc4_t *m)
{
    for (int i = 0; i < 4; i++) { m->p[i] = 0; m->cr[i] = 0; m->ci[i] = 0; }
    m->ref = 0; m->have = 0;
    for (int i = 0; i < 8; i++) m->W[i] = 0;
    m->b[0] = m->b[1] = 0;
}

/* Per-byte (a+b)>>1 over the four int8 lanes of two packed words (the stride-4 fold). */
static inline uint32_t mrc4_shadd8(uint32_t a, uint32_t b)
{
    uint32_t r = 0u;
    for (uint32_t j = 0; j < 4u; j++) {
        const int32_t x = (int8_t)(a >> (8u * j));
        const int32_t y = (int8_t)(b >> (8u * j));
        r |= ((uint32_t)((x + y) >> 1) & 0xffu) << (8u * j);
    }
    return r;
}

/* The combined sum's bits 8 up, clipped to a byte (the weights carry `up`). */
static inline uint8_t mrc4_byte(int32_t y) { y >>= 8; return (uint8_t)(y > 127 ? 127 : y < -128 ? -128 : y); }

/* Computes 8-bit MRC weights W[8] (sum |W| <= MRC4_W_SUM) and DC bias b[2] from every 64th sample. */
static inline void mrc4_weights(mrc4_t *m, const uint32_t *src, uint32_t n, uint32_t stride,
                                uint32_t dc, int8_t W[8], int32_t b[2])
{
    for (int tries = 0; tries < 2; tries++) {
        const int r = m->ref;
        int32_t p[4] = { 0, 0, 0, 0 }, cr[4] = { 0, 0, 0, 0 }, ci[4] = { 0, 0, 0, 0 };
        for (uint32_t k = 0; k < n; k += MRC4_W_STEP) {
            const uint32_t *x = src + k * stride;
            uint32_t w0 = x[0], w1 = x[1];
            if (stride == 4u) { w0 = mrc4_shadd8(w0, x[2]); w1 = mrc4_shadd8(w1, x[3]); }
            int32_t I[4] = { (int8_t)w0, (int8_t)(w0 >> 16), (int8_t)w1, (int8_t)(w1 >> 16) };
            int32_t Q[4] = { (int8_t)(w0 >> 8), (int8_t)(w0 >> 24), (int8_t)(w1 >> 8), (int8_t)(w1 >> 24) };
            const int32_t ri = I[r], rq = Q[r];
            for (int a = 0; a < 4; a++) {
                p[a]  += I[a] * I[a] + Q[a] * Q[a];
                cr[a] += I[a] * ri + Q[a] * rq;
                ci[a] += Q[a] * ri - I[a] * rq;
            }
        }
        if (!m->have) {
            for (int a = 0; a < 4; a++) { m->p[a] = p[a]; m->cr[a] = cr[a]; m->ci[a] = ci[a]; }
            m->have = 1;
        } else {
            for (int a = 0; a < 4; a++) {
                m->p[a]  += (p[a]  - m->p[a])  >> 2;
                m->cr[a] += (cr[a] - m->cr[a]) >> 2;
                m->ci[a] += (ci[a] - m->ci[a]) >> 2;
            }
        }
        int best = 0;
        for (int a = 1; a < 4; a++) if (m->p[a] > m->p[best]) best = a;
        if (m->p[best] <= 2 * m->p[r]) break;
        m->ref = best;
        m->have = 0;
    }

    int32_t wr[4], wi[4], sum = 0, top = 0;
    for (int a = 0; a < 4; a++) {
        wr[a] = m->cr[a];
        wi[a] = -m->ci[a];
        const int32_t ar = wr[a] < 0 ? -wr[a] : wr[a];
        const int32_t ai = wi[a] < 0 ? -wi[a] : wi[a];
        sum += ar + ai;
        if (ar > top) top = ar;
        if (ai > top) top = ai;
    }

    if (sum <= 0 || top <= 0) {
        for (int j = 0; j < 8; j++) W[j] = 0;
        W[2 * m->ref] = 127;
    } else {
        /* Scale weights into int8 with sum(|W|) <= MRC4_W_SUM and max(|W|) <= 127 (32-bit integer only) */
        uint32_t usum = (uint32_t)sum, utop = (uint32_t)top, norm_sh = 0u;
        while (usum > 65535u) { usum >>= 1; utop >>= 1; norm_sh++; }
        if (usum == 0u) usum = 1u;
        if (utop == 0u) utop = 1u;
        const uint32_t s_sum = ((uint32_t)MRC4_W_SUM << 16) / usum;
        const uint32_t s_top = (127u << 16) / utop;
        const uint32_t g = s_sum < s_top ? s_sum : s_top;
        for (int a = 0; a < 4; a++) {
            const int32_t nr = wr[a] >> norm_sh;
            const int32_t ni = wi[a] >> norm_sh;
            int32_t vr = (nr * (int32_t)g + (nr >= 0 ? 32768 : -32768)) >> 16;
            int32_t vi = (ni * (int32_t)g + (ni >= 0 ? 32768 : -32768)) >> 16;
            if (vr > 127) vr = 127; if (vr < -127) vr = -127;
            if (vi > 127) vi = 127; if (vi < -127) vi = -127;
            W[2 * a] = (int8_t)vr;
            W[2 * a + 1] = (int8_t)vi;
        }
        for (;;) {
            int32_t s = 0, big = 0, bigv = 0;
            for (int j = 0; j < 8; j++) {
                const int32_t av = W[j] < 0 ? -W[j] : W[j];
                s += av;
                if (av > bigv) { bigv = av; big = j; }
            }
            if (s <= MRC4_W_SUM) break;
            W[big] = (int8_t)(W[big] > 0 ? W[big] - 1 : W[big] + 1);
        }
    }

    int32_t br = 0, bi = 0;
    for (int a = 0; a < 4; a++) {
        br += (int32_t)W[2 * a] - (int32_t)W[2 * a + 1];
        bi += (int32_t)W[2 * a] + (int32_t)W[2 * a + 1];
    }
    b[0] = (br * (int32_t)dc) >> 2;
    b[1] = (bi * (int32_t)dc) >> 2;
}

/* n samples with one set of weights, 2n bytes of [I Q]. Portable C path (the Cortex-M7
 * zero-spill DSP asm of the original is not ported; see the header note). */
static inline void mrc4_block(const mrc4_t *m, const uint32_t *src, uint32_t n, uint32_t stride, uint32_t up, uint8_t *dst)
{
    const int8_t *const W = m->W;
    const int32_t g = 1 << up, b0 = m->b[0] * g + 128, b1 = m->b[1] * g + 128;
    const int32_t w0r = W[0], w0i = W[1], w1r = W[2], w1i = W[3];
    const int32_t w2r = W[4], w2i = W[5], w3r = W[6], w3i = W[7];
    for (uint32_t k = 0; k < n; k++) {
        const uint32_t *x = src + k * stride;
        uint32_t u0 = x[0], u1 = x[1];
        if (stride == 4u) {
            u0 = mrc4_shadd8(u0, x[2]);
            u1 = mrc4_shadd8(u1, x[3]);
        }
        const int32_t x0i = (int8_t)u0,       x0q = (int8_t)(u0 >> 8);
        const int32_t x1i = (int8_t)(u0 >> 16), x1q = (int8_t)(u0 >> 24);
        const int32_t x2i = (int8_t)u1,       x2q = (int8_t)(u1 >> 8);
        const int32_t x3i = (int8_t)(u1 >> 16), x3q = (int8_t)(u1 >> 24);

        const int32_t yi = b0 + g * (w0r * x0i - w0i * x0q + w1r * x1i - w1i * x1q
                              + w2r * x2i - w2i * x2q + w3r * x3i - w3i * x3q);
        const int32_t yq = b1 + g * (w0r * x0q + w0i * x0i + w1r * x1q + w1i * x1i
                              + w2r * x2q + w2i * x2i + w3r * x3q + w3i * x3i);

        dst[2u * k] = mrc4_byte(yi);
        dst[2u * k + 1u] = mrc4_byte(yq);
    }
}

/* Combines n samples of 4-antenna 8-bit I/Q from `src` (stride 2 or 4 words) into 2n bytes of [I Q] at `dst`: every
 * MRC4_W_BLOCK samples with weights of their own. Returns the samples' peak, scanned in a separate sparse pass. */
static inline uint32_t mrc4_run(mrc4_t *m, const uint32_t *src, uint32_t n, uint32_t stride,
                                uint32_t dc, uint32_t up, uint32_t fg_top4,
                                uint8_t *dst,
                                uint32_t *out_full, uint32_t *out_looked)
{
    /* Sparse fastgain peak scan (every 32nd sample, as the AP does for IQ8X4, kept out of the hot sample loop) */
    uint32_t pk = 0u, full = 0u, looked = 0u;
    for (uint32_t k = 0; k < n; k += 32u) {
        const uint32_t *x = src + k * stride;
        const uint32_t u0 = x[0], u1 = x[1];
        for (uint32_t j = 0; j < 4u; j++) {
            const int32_t vx = (int8_t)(u0 >> (8u * j));
            const int32_t vy = (int8_t)(u1 >> (8u * j));
            const uint32_t ax = (uint32_t)(vx < 0 ? -vx : vx);
            const uint32_t ay = (uint32_t)(vy < 0 ? -vy : vy);
            if (ax > pk) pk = ax;
            if (ay > pk) pk = ay;
            full += (ax >= fg_top4) + (ay >= fg_top4);
        }
        looked += 8u;
    }

    for (uint32_t at = 0u; at < n; at += MRC4_W_BLOCK) {
        const uint32_t len = n - at < MRC4_W_BLOCK ? n - at : MRC4_W_BLOCK;
        mrc4_weights(m, src + at * stride, len, stride, dc, m->W, m->b);
        mrc4_block(m, src + at * stride, len, stride, up, dst + 2u * at);
    }

    if (out_full) *out_full = full;
    if (out_looked) *out_looked = looked;
    return pk << 4;
}

#endif /* MRC4_H */