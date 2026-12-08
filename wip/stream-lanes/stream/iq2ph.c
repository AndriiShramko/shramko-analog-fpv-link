/*
 * iq2ph.c -- host tool: a Sparrow2 ring dump (.iq) or an on-AP FM-S8 file (.s8) -> .ph records (stream_ph.h).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane A, 2026-12-08).
 *
 * usage: iq2ph in.iq out.ph [--lane a|b] [--float] [--dc] [--fs N] [--off st_off]
 *        iq2ph --s8 in.s8 out.ph [--laps]
 *   .iq: the clean contiguous run is found with cvbs_snap_find_run() (same call as test_cvbs_snap); sample_index 0
 *        is the run start. The payload is computed with fm_mrc_lut.h fmk_one_block() exactly as the M7 will
 *        (no DC removal, LUT full_scale 32768 = 127 codes per pi unless --fs). --lane picks a lane of a pair capture
 *        ([Ia,Qa,Ib,Qb]); without it the file is single-antenna [I,Q,0,0].
 *        --float: float atan2 of the same conjugate product, same quantisation (for comparison). --dc: subtract the
 *        run's I/Q mean first (what cvbs_snap does).
 *   .s8: int8 phase bytes as they are; --laps inserts a gap wherever the H sync phase jumps (a lap of the M7 reader):
 *        the index is advanced so that H stays in phase (whole lost lines cannot be known and are counted as 0).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "../cvbs_snap.h"
#include "fm_mrc_lut.h"
#include "stream_ph.h"

static uint8_t g_buf[0x200000], g_rot[0x200000];

static void put_records(FILE *f, const int8_t *p, uint32_t n, uint64_t idx, uint32_t *seq, int gap, uint8_t lane,
                        uint16_t cpp)
{
    for (uint32_t o = 0; o < n; o += PH_CHUNK_SAMPLES) {
        uint32_t m = n - o < PH_CHUNK_SAMPLES ? n - o : PH_CHUNK_SAMPLES;
        ph_hdr_t h;
        memset(&h, 0, sizeof h);
        h.magic = PH_MAGIC;
        h.seq = (*seq)++;
        h.sample_index = idx + o;
        h.n = m;
        h.lane = lane;
        h.flags = (uint8_t)((gap && o == 0) ? PH_HF_GAP : 0);
        h.codes_per_pi = cpp;
        h.q_a = h.q_b = 0xffff;
        fwrite(&h, sizeof h, 1, f);
        fwrite(p + o, 1, m, f);
    }
}

/* simple H edge list of an int8 phase stream: falling crossings of a 15-sample box below the 30 % level */
static int s8_laps(const int8_t *p, uint32_t n, uint32_t *cut, int64_t *adj, int maxc)
{
    static int hist[256];
    memset(hist, 0, sizeof hist);
    for (uint32_t k = 0; k < n; k += 4) hist[p[k] + 128]++;
    int acc = 0, tip = 0, med = 0, ta = (int)(n / 4 * 0.015), tb = (int)(n / 8);
    for (int i = 0; i < 256; i++) { acc += hist[i]; if (!tip && acc > ta) tip = i - 128; if (acc > tb) { med = i - 128; break; } }
    int thr = (tip + (med - tip) * 3 / 10) * 15;
    double L = 15360000.0 / 15734.2657, last = -1.0;
    int nc = 0, s = 0, below = 0;
    for (uint32_t k = 0; k < 15 && k < n; k++) s += p[k];
    for (uint32_t k = 15; k < n; k++) {
        s += p[k] - p[k - 15];
        int b = s < thr;
        if (b && !below) {
            double e = (double)k;
            if (last >= 0) {
                double sp = e - last, r = sp / L, fr = r - floor(r + 0.5);
                /* H, EQ and broad edges all sit on multiples of L/2 */
                double fr2 = 2.0 * r - floor(2.0 * r + 0.5);
                if (fabs(fr2) > 0.05 && sp > 0.3 * L && nc < maxc) {
                    cut[nc] = k - 20;
                    adj[nc] = (int64_t)llround(-fr * L);   /* index jump that keeps the next H in phase */
                    if (adj[nc] < 0) adj[nc] += (int64_t)llround(L);
                    nc++;
                }
            }
            last = e;
        }
        below = b;
    }
    return nc;
}

int main(int argc, char **argv)
{
    if (argc < 3) {
        fprintf(stderr, "usage: %s in.iq out.ph [--lane a|b] [--float] [--dc] [--fs N] [--off st_off]\n"
                        "       %s --s8 in.s8 out.ph [--laps]\n", argv[0], argv[0]);
        return 1;
    }
    if (!strcmp(argv[1], "--s8")) {
        FILE *f = fopen(argv[2], "rb");
        if (!f) { perror(argv[2]); return 1; }
        uint32_t n = (uint32_t)fread(g_buf, 1, sizeof g_buf, f);
        fclose(f);
        int laps = argc > 4 && !strcmp(argv[4], "--laps");
        FILE *o = fopen(argv[3], "wb");
        uint32_t seq = 0;
        if (!laps) {
            put_records(o, (const int8_t *)g_buf, n, 0, &seq, 0, 0, 127);
            printf("%s: %u samples, %u records, no lap detection\n", argv[2], n, seq);
        } else {
            static uint32_t cut[256];
            static int64_t adj[256];
            int nc = s8_laps((const int8_t *)g_buf, n, cut, adj, 256);
            uint32_t a = 0;
            uint64_t idx = 0;
            for (int c = 0; c <= nc; c++) {
                uint32_t b = c < nc ? cut[c] : n;
                if (b > a) put_records(o, (const int8_t *)g_buf + a, b - a, idx, &seq, c > 0, 0, 127);
                idx += b - a;
                if (c < nc) { idx += (uint64_t)adj[c]; printf("  lap at byte %u: index +%lld\n", b, (long long)adj[c]); }
                a = b;
            }
            printf("%s: %u samples, %u records, %d laps\n", argv[2], n, seq, nc);
        }
        fclose(o);
        return 0;
    }
    int lane = -1, use_float = 0, dc = 0;
    int32_t fsc = 32768;
    uint32_t off = 0;
    for (int i = 3; i < argc; i++) {
        if (!strcmp(argv[i], "--lane") && i + 1 < argc) { lane = argv[++i][0] == 'b' ? 1 : 0; }
        else if (!strcmp(argv[i], "--float")) use_float = 1;
        else if (!strcmp(argv[i], "--dc")) dc = 1;
        else if (!strcmp(argv[i], "--fs") && i + 1 < argc) fsc = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--off") && i + 1 < argc) off = (uint32_t)strtoul(argv[++i], 0, 0) & ~7u;
    }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    uint32_t nb = (uint32_t)fread(g_buf, 1, sizeof g_buf, f);
    fclose(f);
    memcpy(g_rot, g_buf + off, nb - off);
    memcpy(g_rot + (nb - off), g_buf, off);
    uint32_t start = 0;
    uint32_t len = cvbs_snap_find_run(g_rot, nb, off, lane >= 0, 0x28000u, 0xA0000u, &start);
    uint32_t n = len / 8u;
    if (n < 2) { fprintf(stderr, "no run\n"); return 1; }
    uint32_t *w = (uint32_t *)(g_rot + start);
    const uint32_t lw = lane > 0 ? 1u : 0u;
    if (dc) {
        int64_t si = 0, sq = 0;
        for (uint32_t k = 0; k < n; k++) { uint32_t x = w[2 * k + lw]; si += (int16_t)(x & 0xffff); sq += (int16_t)(x >> 16); }
        int32_t mi = (int32_t)llround((double)si / n), mq = (int32_t)llround((double)sq / n);
        for (uint32_t k = 0; k < n; k++) {
            uint32_t x = w[2 * k + lw];
            int32_t i = (int16_t)(x & 0xffff) - mi, q = (int16_t)(x >> 16) - mq;
            w[2 * k + lw] = (uint32_t)(uint16_t)(int16_t)i | ((uint32_t)(uint16_t)(int16_t)q << 16);
        }
    }
    int8_t *out = (int8_t *)malloc(n);
    if (!use_float) {
        static int8_t lut[FMK_LUT_SIZE];
        fmk_lut_build(lut, fsc);
        fmk_state_t s = { 0, 0, 0 };
        fmk_one_block(&s, w + lw, n, 2u, out, lut);
    } else {
        const double sc = 127.0 * 32768.0 / ((double)fsc * M_PI);
        out[0] = 0;
        for (uint32_t k = 1; k < n; k++) {
            uint32_t a = w[2 * (k - 1) + lw], b = w[2 * k + lw];
            double ai = (int16_t)(a & 0xffff), aq = (int16_t)(a >> 16), bi = (int16_t)(b & 0xffff), bq = (int16_t)(b >> 16);
            double v = atan2(ai * bq - aq * bi, ai * bi + aq * bq) * sc;
            long c = lround(v);
            out[k] = (int8_t)(c > 127 ? 127 : (c < -127 ? -127 : c));
        }
    }
    uint32_t sat = 0;
    for (uint32_t k = 0; k < n; k++) sat += (out[k] == 127 || out[k] == -127);
    FILE *o = fopen(argv[2], "wb");
    uint32_t seq = 0;
    put_records(o, out, n, 0, &seq, 0, (uint8_t)(lane > 0 ? 1 : 0), (uint16_t)lround(127.0 * 32768.0 / fsc));
    fclose(o);
    printf("%s: run %u B @%u -> %u samples, %u records, lane %c, %s%s, saturated %u\n", argv[1], len, start, n, seq,
           lane > 0 ? 'B' : 'A', use_float ? "float atan2" : "fm_mrc_lut", dc ? " +dc" : "", sat);
    free(out);
    return 0;
}
