"""Speed patch 2: NEON-vectorizable discriminator (no loop-carried state), sampled block check."""
p = 'C:/dev/ggl-analog-fix/cvbs_snap.c'
s = open(p, encoding='utf-8').read()


def rep(old, new):
    global s
    assert s.count(old) == 1, ('not unique / missing', old[:80])
    s = s.replace(old, new, 1)


rep('''    /* 1. FM discriminator + click clamp */
    float pi_ = (float)iq[li] - dci, pq = (float)iq[li + 1u] - dcq;
    float last_good = 0.0f;
    uint32_t clicks = 0u;
    {
        const int16_t *q = iq + stride + li;
        for (int k = 0; k < n; k++, q += stride) {
            float ci = (float)q[0] - dci;
            float cq = (float)q[1] - dcq;
            float cross = pi_ * cq - pq * ci;
            float dot = pi_ * ci + pq * cq;
            float d = f_atan2(cross, dot);
            int c = __builtin_fabsf(d) > 2.6f;
            clicks += (uint32_t)c;
            d = c ? last_good : d;
            last_good = d;
            g_d[k] = d;
            pi_ = ci;
            pq = cq;
        }
    }''', '''    /* 1. FM discriminator (vectorizable: constant stride, no loop-carried state) */
    if (stride == 4u) disc_stride4(iq + li, n, dci, dcq);
    else if (stride == 2u) disc_stride2(iq + li, n, dci, dcq);
    else disc_generic(iq + li, n, stride, dci, dcq);
    /* click clamp: |dphi| near pi is an FM click -> hold the previous value */
    float last_good = 0.0f;
    uint32_t clicks = 0u;
    for (int k = 0; k < n; k++) {
        float d = g_d[k];
        int c = __builtin_fabsf(d) > 2.6f;
        clicks += (uint32_t)c;
        d = c ? last_good : d;
        last_good = d;
        g_d[k] = d;
    }''')

rep('''static int detect_pulses(const float *s, int n, float thr)''', '''#define DISC_BODY(S)                                                        \\
    for (int k = 0; k < n; k++) {                                           \\
        float ai = (float)q[(k) * (S)] - dci;                               \\
        float aq = (float)q[(k) * (S) + 1] - dcq;                           \\
        float bi = (float)q[(k + 1) * (S)] - dci;                           \\
        float bq = (float)q[(k + 1) * (S) + 1] - dcq;                       \\
        g_d[k] = f_atan2(ai * bq - aq * bi, ai * bi + aq * bq);             \\
    }

static void disc_stride4(const int16_t *q, int n, float dci, float dcq) { DISC_BODY(4) }
static void disc_stride2(const int16_t *q, int n, float dci, float dcq) { DISC_BODY(2) }
static void disc_generic(const int16_t *q, int n, uint32_t stride, float dci, float dcq)
{
    const int S = (int)stride;
    DISC_BODY(S)
}

static int detect_pulses(const float *s, int n, float thr)''')

rep('''                const int16_t *v = (const int16_t *)(buf + b * blk);
                int maxa = 0, lane1_nz = 0, over = 0;
                for (uint32_t k = 0; k < blk / 8u; k++) {''', '''                const int16_t *v = (const int16_t *)(buf + b * blk);
                int maxa = 0, lane1_nz = 0, over = 0;
                /* every 7th step of the 512 in a block is enough to tell the formats apart */
                for (uint32_t k = 0; k < blk / 8u; k += 7u) {''')
open(p, 'w', encoding='utf-8', newline='\n').write(s)
print('patched OK')
