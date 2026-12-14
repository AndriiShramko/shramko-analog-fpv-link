/*
 * test_m7_d2x.c -- host test of the M7 ABS8-D2 opt-ins (dev/hook_r13_m7/stream/ap_abs8_kernel.h, ABS8_D2_HB and
 * ABS8_DCTRK; a development copy, not the release v0.3.1 source). SPDX-License-Identifier: AGPL-3.0-or-later
 *
 * Build once per flag set (run_m7_test.sh does it): gcc -O2 -I<dev stream> -I<release hook_r13/stream> [-DABS8_D2_HB=1]
 *   [-DABS8_DCTRK=1]
 *   test_m7_d2x selftest                       T1: abs8x_code == abs8f_code for all 65536 (i8, q8), random other bits
 *   test_m7_d2x run in.iq out.bin layout lane  the hook's D2 kernel over a recording: layout 1 = [I,Q], 2 = [Ia,Qa,Ib,Qb]
 *                                              (lane 0/1, stride 2, as apk_chunk_x calls it); 256-step blocks, state
 *                                              carried across blocks as in the hook. Without opt-ins: abs8f_d2_block.
 *   test_m7_d2x runsw in.iq out.bin K policy   (DCTRK) T5: layout 2, the sent lane alternates every K blocks.
 *                                              policy 0 = the hook itself: the recording is the ring and every
 *                                              segment is one call of the dev ap_ph_kernel.h apk_chunk_x (a8 == 2,
 *                                              mode = lane), so its own call site runs (abs8_dc_lane before the block,
 *                                              the other lane's a8p coded raw); checked against a fresh
 *                                              abs8f_d2x_block per segment with a zeroed tracker, started from the raw
 *                                              code of the other lane's last step. policy 1 = the earlier draft (dc[2],
 *                                              the unsent lane's estimate and gate left stale), a harness model written
 *                                              for comparison only.
 *   test_m7_d2x hbph in.ph                     T4: the integer half-band rule (transposed, abs8_hb_out) against the
 *                                              DSP review harness rule (T4 re-states the kernel's transposed update
 *                                              inline because a .ph file holds step codes, not ring words; T2 checks
 *                                              the kernel itself against m7_ref.py) (rows.c --d2 hb --hb hb7i.txt: float history,
 *                                              output at even absolute index, round half away, clip +-127) over the
 *                                              int8 step codes of a .ph file; prints mismatches (must be 0).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define APK_NOINLINE __attribute__((unused))   /* apk_chunk_x is called by T5 (DCTRK builds) only */
#include "ap_ph_kernel.h"   /* the dev copy (first on the include path): apk_chunk_x, APK_BLK, ap_abs8_kernel.h */

static uint8_t g_tab[ABS8_FOLD_SIZE];

static int selftest(void)
{
#ifdef ABS8_D2X
    uint32_t x = 0x2545f491u, bad = 0;
    for (uint32_t k = 0; k < 65536u * 4u; k++) {
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        uint32_t idx = k & 0xffffu;   /* i8 = bits 4..11, q8 = bits 20..27, the rest random */
        uint32_t w = (x & 0xf00ff00fu) | ((idx & 0xffu) << 4) | ((idx >> 8) << 20);
        if (abs8x_code(w, g_tab) != abs8f_code(w, g_tab)) bad++;
    }
    printf("T1 abs8x_code vs abs8f_code: %u mismatches over %u words\n", bad, 65536u * 4u);
    /* abs8_hb_out against the plain definition over the whole reachable range */
    uint32_t bad2 = 0;
    for (int32_t acc = -5000; acc <= 5000; acc++) {
        double v = acc / 32.0; int y = (int)(v >= 0 ? v + 0.5 : v - 0.5); y = y > 127 ? 127 : (y < -127 ? -127 : y);
        if (abs8_hb_out(acc) != y) bad2++;
    }
    printf("T1b abs8_hb_out vs round-half-away/clip: %u mismatches over 10001 values\n", bad2);
    return (bad || bad2) ? 1 : 0;
#else
    printf("T1 skipped (no opt-in built)\n");
    return 0;
#endif
}

static int run(const char *inp, const char *outp, uint32_t layout, uint32_t lane)
{
    FILE *f = fopen(inp, "rb"); if (!f) { perror(inp); return 2; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    uint32_t *w = malloc((size_t)sz); if (fread(w, 1, (size_t)sz, f) != (size_t)sz) return 2; fclose(f);
    uint32_t steps = (uint32_t)(sz / 4) / layout, stride = layout;
    int8_t *o = malloc(steps / 2u + 16u);
    uint32_t prev = 0, no = 0;
#ifdef ABS8_D2X
    abs8_hb_t hb; abs8_dc_t dc; memset(&hb, 0, sizeof hb); memset(&dc, 0, sizeof dc);
#endif
    for (uint32_t s = 0; s + 1u < steps; s += APK_BLK) {
        uint32_t nb = steps - s < APK_BLK ? steps - s : APK_BLK; nb &= ~1u;
        const uint32_t *in = w + (size_t)s * layout + lane;
#ifdef ABS8_D2X
        abs8f_d2x_block(in, stride, nb, o + no, g_tab, &prev, &hb, &dc);
#else
        abs8f_d2_block(in, stride, nb, o + no, g_tab, &prev);
#endif
        no += nb / 2u;
    }
    FILE *g = fopen(outp, "wb"); if (!g) { perror(outp); return 2; }
    fwrite(o, 1, no, g); fclose(g);
    printf("run %s lane %u: %u steps -> %u D2 bytes\n", inp, lane, steps, no);
    free(w); free(o);
    return 0;
}

#ifdef ABS8_DCTRK
static int runsw(const char *inp, const char *outp, uint32_t K, uint32_t policy)
{
    FILE *f = fopen(inp, "rb"); if (!f) { perror(inp); return 2; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    uint32_t *w = malloc((size_t)sz); if (fread(w, 1, (size_t)sz, f) != (size_t)sz) return 2; fclose(f);
    const uint32_t steps = ((uint32_t)(sz / 8) / APK_BLK) * APK_BLK;    /* layout 2, whole blocks */
    int8_t *o = malloc(steps / 2u + 16u), *r = malloc(steps / 2u + 16u);
    uint32_t a8p[2] = { 0, 0 }, no = 0;
    abs8_hb_t hb; abs8_dc_t dc2[2];
    memset(&hb, 0, sizeof hb); memset(dc2, 0, sizeof dc2);
    if (policy == 0u) {                  /* the hook's chunk kernel: ring = the recording, one call per segment */
        static uint32_t stg[2u * APK_BLK];
        apk_t k; memset(&k, 0, sizeof k); apk_reset_prev(&k);
        const apk_kc_t kc = { g_tab, (uint8_t *)0, 2u, (void (*)(void *))0, (void *)0, 1u };
        for (uint32_t s = 0; s < steps; s += K * APK_BLK) {
            const uint32_t ln = (s / (K * APK_BLK)) & 1u, len = steps - s < K * APK_BLK ? steps - s : K * APK_BLK;
            no += apk_chunk_x(&k, w, steps, s, len, ln, 0u, stg, (uint8_t *)(o + no), (const int8_t *)0, &kc);
        }
    } else {
        for (uint32_t s = 0, b = 0; s < steps; s += APK_BLK, b++) {
            const uint32_t ln = (b / K) & 1u, *stg = w + (size_t)s * 2u, last = stg[2u * (APK_BLK - 1u) + (ln ^ 1u)];
            abs8f_d2x_block(stg + ln, 2u, APK_BLK, o + no, g_tab, &a8p[ln], &hb, &dc2[ln]);
            a8p[ln ^ 1u] = abs8f_code(ABS8_SSUB16(last, dc2[ln ^ 1u].dcw), g_tab);
            no += APK_BLK / 2u;
        }
    }
    int bad = 0;
    if (policy == 0u) {   /* reference: one call per segment, a zeroed tracker, prev = raw code of the other lane */
        abs8_hb_t h2; memset(&h2, 0, sizeof h2);
        uint32_t prev = 0, nr = 0;
        for (uint32_t s = 0; s < steps; s += K * APK_BLK) {
            const uint32_t ln = (s / (K * APK_BLK)) & 1u, len = steps - s < K * APK_BLK ? steps - s : K * APK_BLK;
            abs8_dc_t z; memset(&z, 0, sizeof z);
            abs8f_d2x_block(w + (size_t)s * 2u + ln, 2u, len, r + nr, g_tab, &prev, &h2, &z);
            nr += len / 2u;
            prev = abs8f_code(w[(size_t)(s + len - 1u) * 2u + (ln ^ 1u)], g_tab);
        }
        bad = memcmp(o, r, no) != 0 || nr != no;
        printf("T5 %s  lane switch every %u blocks: apk_chunk_x vs fresh kernel per segment (%u D2 bytes)\n",
               bad ? "DIFF " : "EQUAL", K, no);
    }
    FILE *g = fopen(outp, "wb"); if (!g) { perror(outp); return 2; }
    fwrite(o, 1, no, g); fclose(g);
    free(w); free(o); free(r);
    return bad;
}
#endif

#ifdef ABS8_D2X
static int hbph(const char *inp)
{
    FILE *f = fopen(inp, "rb"); if (!f) { perror(inp); return 2; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *buf = malloc((size_t)sz); if (fread(buf, 1, (size_t)sz, f) != (size_t)sz) return 2; fclose(f);
    static const float hbt[7] = { -0.03125f, 0, 0.28125f, 0.5f, 0.28125f, 0, -0.03125f };   /* hb7i.txt */
    float hist[7] = { 0 };
    int32_t ha = 0, hbb = 0, ep = 0, pend_e = 0, have_e = 0;
    uint64_t nout = 0, bad = 0, nsat = 0; long p = 0;
    while (p + 32 <= sz) {
        uint64_t si; uint32_t n; memcpy(&si, buf + p + 8, 8); memcpy(&n, buf + p + 16, 4);
        const int8_t *pl = (const int8_t *)(buf + p + 32); p += 32 + (long)n;
        for (uint32_t j = 0; j < n; j++) {
            for (int q = 6; q > 0; q--) hist[q] = hist[q - 1];
            hist[0] = (float)pl[j];
            if (((si + j) & 1u) == 0u) {               /* rows.c: output when the newest index is even */
                float acc = 0; for (int q = 0; q < 7; q++) acc += hbt[q] * hist[q];
                int v = (int)(acc >= 0 ? acc + 0.5f : acc - 0.5f); v = v > 127 ? 127 : (v < -127 ? -127 : v);
                /* integer transposed form, pair (e, o) = (d[i], d[i+1]); y needs only e = d[i] and the state */
                const int32_t e = pl[j];
                const int32_t y = abs8_hb_out(ha - e);
                if (y != v) bad++;
                if (v == 127 || v == -127) nsat++;
                nout++;
                pend_e = e; have_e = 1;
            } else if (have_e) {                        /* odd index: o = d[i+1] completes the pair: state update */
                const int32_t e = pend_e, o = pl[j], t = 9 * e;
                ha = hbb + t; hbb = t + 16 * o - ep; ep = e; have_e = 0;
            }
        }
    }
    printf("T4 %s: integer HB vs rows.c float HB: %llu outputs, %llu mismatches, %llu saturated\n", inp,
           (unsigned long long)nout, (unsigned long long)bad, (unsigned long long)nsat);
    free(buf);
    return bad ? 1 : 0;
}
#endif

int main(int argc, char **argv)
{
    abs8_fold_build(g_tab);
    if (argc >= 2 && !strcmp(argv[1], "selftest")) return selftest();
    if (argc >= 6 && !strcmp(argv[1], "run")) return run(argv[2], argv[3], (uint32_t)atoi(argv[4]), (uint32_t)atoi(argv[5]));
#ifdef ABS8_D2X
    if (argc >= 3 && !strcmp(argv[1], "hbph")) return hbph(argv[2]);
#endif
#ifdef ABS8_DCTRK
    if (argc >= 6 && !strcmp(argv[1], "runsw")) return runsw(argv[2], argv[3], (uint32_t)atoi(argv[4]), (uint32_t)atoi(argv[5]));
#endif
    fprintf(stderr, "usage: %s selftest | run in.iq out.bin layout lane | runsw in.iq out.bin K policy | hbph in.ph\n", argv[0]);
    return 1;
}
