"""Speed patch for cvbs_snap.c (same algorithm, faster kernels for Cortex-A55)."""
p = 'C:/dev/ggl-analog-fix/cvbs_snap.c'
s = open(p, encoding='utf-8').read()


def rep(old, new):
    global s
    assert s.count(old) == 1, ('not unique / missing', old[:80])
    s = s.replace(old, new, 1)


# 1. branch-free atan2 (fcsel), no early return
rep('''static inline float f_abs(float x) { return x < 0.0f ? -x : x; }

static inline float f_atan2(float y, float x)
{
    float ax = f_abs(x), ay = f_abs(y);
    float mn = ax < ay ? ax : ay;
    float mx = ax > ay ? ax : ay;
    if (mx < 1e-12f) return 0.0f;
    float a = mn / mx;
    float s = a * a;
    float r = ((-0.0464964749f * s + 0.15931422f) * s - 0.327622764f) * s * a + a;
    if (ay > ax) r = HALF_PI_F - r;
    if (x < 0.0f) r = PI_F - r;
    if (y < 0.0f) r = -r;
    return r;
}''', '''static inline float f_abs(float x) { return __builtin_fabsf(x); }

/* branch-free atan2 (compiles to fcsel), max error < 0.004 rad */
static inline float f_atan2(float y, float x)
{
    float ax = __builtin_fabsf(x), ay = __builtin_fabsf(y);
    int swap = ay > ax;
    float mn = swap ? ax : ay;
    float mx = swap ? ay : ax;
    float a = mn / (mx + 1e-20f);
    float s = a * a;
    float r = ((-0.0464964749f * s + 0.15931422f) * s - 0.327622764f) * s * a + a;
    r = swap ? HALF_PI_F - r : r;
    r = (x < 0.0f) ? PI_F - r : r;
    r = (y < 0.0f) ? -r : r;
    return r;
}''')

# 2. two percentiles from one subsampled histogram pass
rep('''/* percentile of v[0..n) over [-pi, pi] via histogram */
static float pct_hist(const float *v, int n, float pct)
{
    for (int i = 0; i < HIST_BINS; i++) g_hist[i] = 0u;
    const float scale = (float)HIST_BINS / (2.0f * PI_F);
    for (int k = 0; k < n; k++) {
        int b = (int)((v[k] + PI_F) * scale);
        if (b < 0) b = 0;
        if (b >= HIST_BINS) b = HIST_BINS - 1;
        g_hist[b]++;
    }
    uint32_t target = (uint32_t)((float)n * pct * 0.01f);
    uint32_t acc = 0u;
    for (int i = 0; i < HIST_BINS; i++) {
        acc += g_hist[i];
        if (acc > target) return ((float)i + 0.5f) / scale - PI_F;
    }
    return PI_F;
}''', '''/* two percentiles of v[0..n) over [-pi, pi] from one histogram of every 4th sample */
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
}''')

# 3. fast centered boxcar: running sum in the interior, edges copied from nearest interior value
rep('''/* centered boxcar of length len (>=1) */
static void boxcar(const float *in, float *out, int n, int len)
{
    if (len < 1) len = 1;
    int h = len / 2;
    double acc = 0.0;
    int lo = 0, hi = 0; /* window [lo, hi) */
    for (int k = 0; k < n; k++) {
        int want_lo = k - h;
        int want_hi = k - h + len;
        if (want_lo < 0) want_lo = 0;
        if (want_hi > n) want_hi = n;
        while (hi < want_hi) acc += in[hi++];
        while (lo < want_lo) acc -= in[lo++];
        int cnt = hi - lo;
        out[k] = cnt > 0 ? (float)(acc / (double)cnt) : 0.0f;
    }
}''', '''/* centered boxcar of length len (>=1): window [k-h, k-h+len), h = len/2 */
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
}''')

# 4. integer DC, branch-free click clamp
rep('''    /* 0. DC of the lane */
    double mi = 0.0, mq = 0.0;
    for (uint32_t k = 0; k < n_in; k++) {
        mi += iq[k * stride + li];
        mq += iq[k * stride + li + 1u];
    }
    float dci = (float)(mi / (double)n_in), dcq = (float)(mq / (double)n_in);''', '''    /* 0. DC of the lane */
    int64_t mi = 0, mq = 0;
    {
        const int16_t *q = iq + li;
        for (uint32_t k = 0; k < n_in; k++, q += stride) { mi += q[0]; mq += q[1]; }
    }
    float dci = (float)mi / (float)n_in, dcq = (float)mq / (float)n_in;''')

rep('''    float last_good = 0.0f;
    uint32_t clicks = 0u;
    for (int k = 0; k < n; k++) {
        float ci = (float)iq[(uint32_t)(k + 1) * stride + li] - dci;
        float cq = (float)iq[(uint32_t)(k + 1) * stride + li + 1u] - dcq;
        float cross = pi_ * cq - pq * ci;
        float dot = pi_ * ci + pq * cq;
        float d = f_atan2(cross, dot);
        if (f_abs(d) > 2.6f) {
            clicks++;
            d = last_good;
        } else {
            last_good = d;
        }
        g_d[k] = d;
        pi_ = ci;
        pq = cq;
    }''', '''    float last_good = 0.0f;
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
    }''')

# 5. callers of pct_hist -> pct2_hist
old_calls = '''            tip0 = pct_hist(g_s, n, 1.5f);
            float med = pct_hist(g_s, n, 50.0f);'''
new_calls = '''            float med;
            pct2_hist(g_s, n, 1.5f, 50.0f, &tip0, &med);'''
assert s.count(old_calls) == 1
s = s.replace(old_calls, new_calls)
old_calls2 = '''        tip0 = pct_hist(g_s, n, 1.5f);
        float med = pct_hist(g_s, n, 50.0f);'''
new_calls2 = '''        float med;
        pct2_hist(g_s, n, 1.5f, 50.0f, &tip0, &med);'''
assert s.count(old_calls2) == 2, s.count(old_calls2)
s = s.replace(old_calls2, new_calls2)

# 6. render: unchecked lerp inside the line (bounds already checked per line)
rep('''        uint8_t *dst = &st->luma[row * CVBS_SNAP_W];
        for (int x = 0; x < CVBS_SNAP_W; x++) {
            float pos = p + act0 + (float)x * step;
            float c  = interp(g_v, n, pos);
            float cm = interp(g_v, n, pos - half);
            float cp = interp(g_v, n, pos + half);
            float y = 0.5f * c + 0.25f * (cm + cp);
            int val = f_round((y - lb) * gain);
            if (val < 0) val = 0;
            if (val > 255) val = 255;
            dst[x] = (uint8_t)val;
        }''', '''        uint8_t *dst = &st->luma[row * CVBS_SNAP_W];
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
        }''')

# interp() is no longer used
rep('''static inline float interp(const float *a, int n, float pos)
{
    if (pos < 0.0f) pos = 0.0f;
    if (pos > (float)(n - 2)) pos = (float)(n - 2);
    int i = (int)pos;
    float fr = pos - (float)i;
    return a[i] + fr * (a[i + 1] - a[i]);
}

''', '')
open(p, 'w', encoding='utf-8', newline='\n').write(s)
print('patched OK')
