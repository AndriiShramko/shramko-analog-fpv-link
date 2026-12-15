/* colour_gate.c -- PC gate of the colour port (brief stream/BRIEF-colour-port-2026-12-12.md): replay a .ph through the
 * REAL daemon publish path (stream/daemon_stream.h dstr_on_line / dstr_pub_row + stream/cvbs_stream.c), shm and its
 * UV extension in memory, the way research/release-noise-2026-12-10/clean_gate.c does for luma.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * usage: colour_gate in.ph --out P [--colour 0|1] [--d2] [--dec7 N] [--repeat N --period S]
 *   --repeat N --period S: feed the file N times, copy c at sample_index + c * S (a hole between copies; a short
 *   snapshot then still gets H, V and the burst PLL locked before the last copy). The shm keeps the last copy's rows.
 * Writes P_sum.txt (decoder counters, colour rows, host ns per delivered row, FNV-1a of every published luma row = the
 * identity proof, and of the UV extension), P_rows.bin (per written row: int32 row, field, int64 sync_index - copy
 * offset, 640 Y, 640 UV) and P_colour.ppm (the woven frame, Y + UV -> RGB, full-range BT.601).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <windows.h>
#include <math.h>

static uint64_t g_now;
#define DSTR_NOW_NS()        (g_now)
#define DSTR_FUTEX_WAKE(w)   ((void)(w))
#define DSTR_SET_CPP(dec, c) cvbs_stream_set_codes_per_pi((dec), (c))
#include "daemon_stream.h"

#define W 640
static dstr_t g_d;
static cvbs_stream_t g_dec;
static sdr_rows_shm_t *g_shm;
static sdr_rows_ext_uv_t *g_uvx;
static uint64_t g_pub_n, g_pub_h = 1469598103934665603ull, g_uv_h = 1469598103934665603ull;
static uint32_t g_wseq_seen;
static uint64_t g_off;                 /* sample_index offset of the copy being fed */
static int64_t g_row_off[SDR_ROWS_H_MAX];
static LARGE_INTEGER g_qf;
static int64_t qpc(void) { LARGE_INTEGER t; QueryPerformanceCounter(&t); return t.QuadPart; }
static uint32_t g_async;               /* --chroma-async 1: the decoder defers chroma to the worker ring */

/* the worker's per-row UV sink: the demodulated row goes straight into the shm UV extension */
static void gate_on_uv(void *ctx, int32_t row, const uint8_t *uv)
{
    (void)ctx;
    if (g_uvx && row >= 0 && row < (int32_t)SDR_ROWS_H_MAX) memcpy(g_uvx->uv[row], uv, W);
}

static void my_cb(void *ctx, int row, int field, const uint8_t *luma, uint64_t si, uint32_t flags)
{
    dstr_on_line(ctx, row, field, luma, si, flags);
    if (g_async) cvbs_stream_chroma_drain(gate_on_uv, 0);   /* run this line's deferred chroma before the UV is hashed */
    if (g_shm->write_seq != g_wseq_seen) {             /* one row published: hash it (luma as clean_gate, UV apart) */
        g_wseq_seen = g_shm->write_seq;
        for (int r = 0; r < (int)SDR_ROWS_H_MAX; r++) if (g_shm->row_seq[r] == g_wseq_seen) {
            uint64_t h = g_pub_h;
            const uint8_t *p = g_shm->rows[r];
            for (int x = 0; x < W; x++) { h ^= p[x]; h *= 1099511628211ull; }
            h ^= (uint64_t)r ^ (g_shm->row_sync_index[r] << 9); h *= 1099511628211ull;
            g_pub_h = h; g_pub_n++;
            if (g_uvx) { const uint8_t *u = g_uvx->uv[r]; for (int x = 0; x < W; x++) { g_uv_h ^= u[x]; g_uv_h *= 1099511628211ull; } }
            g_row_off[r] = (int64_t)g_off;
            break;
        }
    }
}

static uint8_t clamp8(double v) { return (uint8_t)(v < 0 ? 0 : (v > 255 ? 255 : (int)(v + 0.5))); }

int main(int argc, char **argv)
{
    const char *in = 0, *pre = "colour";
    int d2 = 0;
    uint32_t dec7 = 0, colour = 0, repeat = 1;
    uint64_t period = 0;
    QueryPerformanceFrequency(&g_qf);
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--d2")) d2 = 1;
        else if (!strcmp(argv[i], "--out") && i + 1 < argc) pre = argv[++i];
        else if (!strcmp(argv[i], "--dec7") && i + 1 < argc) dec7 = (uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i], "--colour") && i + 1 < argc) colour = (uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i], "--chroma-async") && i + 1 < argc) g_async = (uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i], "--repeat") && i + 1 < argc) repeat = (uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i], "--period") && i + 1 < argc) period = (uint64_t)_strtoui64(argv[++i], 0, 10);
        else if (argv[i][0] == '-') { fprintf(stderr, "unknown option %s\n", argv[i]); return 2; }
        else in = argv[i];
    }
    if (!in || (repeat > 1 && !period)) { fprintf(stderr, "usage: colour_gate in.ph --out P [--colour 1] [--repeat N --period S]\n"); return 2; }
    FILE *f = fopen(in, "rb");
    if (!f) { perror(in); return 1; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *buf = (uint8_t *)malloc((size_t)sz);
    if (fread(buf, 1, (size_t)sz, f) != (size_t)sz) { fprintf(stderr, "read failed\n"); return 1; }
    fclose(f);
    uint8_t *file = (uint8_t *)calloc(1, SDR_ROWS_FILE_BYTES_UV);   /* the shm file: header, hold ext, UV ext */
    g_shm = (sdr_rows_shm_t *)file;
    cvbs_stream_r7 = dec7;
    cvbs_stream_colour = colour;
    cvbs_stream_chroma_async = g_async;
    dstr_init(&g_d, 15360000u, &g_dec, g_shm);
    dstr_shm_init(g_shm, 1u);
    dstr_shm_ext(&g_d, (sdr_rows_ext_t *)(void *)(g_shm + 1));
    g_d.colour = colour ? 1u : 0u;
    dstr_shm_uv(&g_d, colour ? (sdr_rows_ext_uv_t *)(void *)(file + SDR_ROWS_FILE_BYTES) : 0);
    g_uvx = g_d.uvx;
    if (d2) dstr_set_fs(&g_d, 7680000u);
    g_dec.cb = my_cb; g_dec.ctx = &g_d;
    static int8_t conv[65536];
    uint64_t recs = 0;
    int64_t t_feed = 0;
    for (uint32_t c = 0; c < repeat; c++) {
        g_off = (uint64_t)c * period;
        long p = 0;
        while (p + 32 <= sz) {
            ph_hdr_t h;
            memcpy(&h, buf + p, 32);
            if (h.magic != PH_MAGIC || h.n == 0 || h.n > 65504u || p + 32 + (long)h.n > sz) { p++; continue; }
            const int8_t *pl = (const int8_t *)(buf + p + 32);
            p += 32 + (long)h.n;
            uint64_t si = h.sample_index + g_off;
            uint32_t n = h.n;
            if (h.codes_per_pi != g_d.cpp) { g_d.cpp = h.codes_per_pi; cvbs_stream_set_codes_per_pi(&g_dec, h.codes_per_pi); }
            g_now = (si + n) * 1000000000ull / 15360000ull;
            recs++;
            int64_t a = qpc();
            if (d2) {
                uint32_t s0 = (uint32_t)(si & 1u), m = (n - s0) / 2u;
                for (uint32_t j = 0; j < m; j++) conv[j] = (int8_t)(((int32_t)pl[s0 + 2u * j] + (int32_t)pl[s0 + 2u * j + 1u]) >> 1);
                cvbs_stream_feed(&g_dec, conv, m, (si + s0) >> 1);
            } else {
                cvbs_stream_feed(&g_dec, pl, n, si);
            }
            t_feed += qpc() - a;
        }
    }
    cvbs_stream_stats_t cs;
    cvbs_stream_get_stats(&g_dec, &cs);
    char path[512];
    double ns = (double)t_feed * 1e9 / (double)g_qf.QuadPart;
    snprintf(path, sizeof path, "%s_sum.txt", pre);
    FILE *fs = fopen(path, "w");
    fprintf(fs, "file=%s colour=%u d2=%d dec7=%u repeat=%u period=%llu records=%llu\n", in, colour, d2, (unsigned)dec7,
            (unsigned)repeat, (unsigned long long)period, (unsigned long long)recs);
    fprintf(fs, "dec: lines_out=%llu noisy=%llu hlocks=%llu vseen=%llu fields=%llu locked=%u colour_on=%u colour_rows=%llu "
                "dstr_colour_rows=%llu pll_amp=%.4f inst_amp=%.4f dphi=%.4f\n", (unsigned long long)cs.lines_out,
            (unsigned long long)cs.lines_noisy, (unsigned long long)cs.hlocks, (unsigned long long)cs.vsync_seen,
            (unsigned long long)cs.fields, cs.locked, g_dec.colour, (unsigned long long)g_dec.s_colour_rows,
            (unsigned long long)g_d.colour_rows, sqrt((double)g_dec.pll_c * g_dec.pll_c + (double)g_dec.pll_s * g_dec.pll_s),
            (double)g_dec.inst_amp, (double)g_dec.fsc_dphi);
    fprintf(fs, "cpu: host_ns_per_row=%.0f host_ns_per_record=%.0f\n", ns / (double)(cs.lines_out ? cs.lines_out : 1),
            ns / (double)(recs ? recs : 1));
    fprintf(fs, "pub: rows=%llu fnv=%016llx\n", (unsigned long long)g_pub_n, (unsigned long long)g_pub_h);
    fprintf(fs, "uv: ext_flags=%u fnv=%016llx\n", g_shm->ext_flags, (unsigned long long)g_uv_h);
    fclose(fs);
    /* rows and the woven picture */
    snprintf(path, sizeof path, "%s_rows.bin", pre);
    FILE *fr = fopen(path, "wb");
    static uint8_t img[2 * SDR_ROWS_H_MAX][W][3];
    int h = (int)g_shm->h, nrows = 0;
    for (int r = 0; r < h; r++) {
        if (!g_shm->row_seq[r]) continue;
        int32_t rf[2] = { r, 0 };
        int64_t sidx = (int64_t)g_shm->row_sync_index[r] - g_row_off[r];
        static uint8_t grey[W];
        const uint8_t *uv = g_uvx ? g_uvx->uv[r] : (memset(grey, 128, W), grey);
        /* the field of the row: the decoder's, as the daemon stored it for the newest row only; take it from
           the sync index parity against the newest row (rows of one field are 1 line apart) */
        fwrite(rf, 4, 2, fr); fwrite(&sidx, 8, 1, fr); fwrite(g_shm->rows[r], 1, W, fr); fwrite(uv, 1, W, fr);
        nrows++;
    }
    fclose(fr);
    /* woven frame: rows sorted by sync index; a row's frame line = 2 r + field, field from the line phase */
    int64_t s_min = -1;
    for (int r = 0; r < h; r++) if (g_shm->row_seq[r]) { int64_t s = (int64_t)g_shm->row_sync_index[r] - g_row_off[r]; if (s_min < 0 || s < s_min) s_min = s; }
    for (int r = 0; r < h; r++) {
        if (!g_shm->row_seq[r]) continue;
        int fl = (int)g_shm->field;          /* one field per snapshot run: all rows of the last copy share it */
        int y = 2 * r + (fl & 1);
        const uint8_t *Y = g_shm->rows[r];
        static uint8_t grey[W];
        const uint8_t *uv = g_uvx ? g_uvx->uv[r] : (memset(grey, 128, W), grey);
        for (int x = 0; x < W; x++) {
            double yy = Y[x], cb = uv[x & ~1] - 128.0, cr = uv[(x & ~1) + 1] - 128.0;
            img[y][x][0] = clamp8(yy + 1.402 * cr);
            img[y][x][1] = clamp8(yy - 0.344136 * cb - 0.714136 * cr);
            img[y][x][2] = clamp8(yy + 1.772 * cb);
            if (y + 1 < 2 * h) memcpy(img[y + 1][x], img[y][x], 3);   /* line-double: one field */
        }
    }
    snprintf(path, sizeof path, "%s_colour.ppm", pre);
    FILE *fp = fopen(path, "wb");
    fprintf(fp, "P6\n%d %d\n255\n", W, 2 * h);
    fwrite(img, 1, (size_t)W * 2 * h * 3, fp);
    fclose(fp);
    snprintf(path, sizeof path, "%s_sum.txt", pre);
    f = fopen(path, "r");
    char l[1024];
    while (fgets(l, sizeof l, f)) fputs(l, stdout);
    fclose(f);
    printf("rows written %d (h %d)\n", nrows, h);
    return 0;
}
