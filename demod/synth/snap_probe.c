/* SPDX-License-Identifier: AGPL-3.0-or-later
 * snap_probe.c — test seam for demod/synth: runs cvbs_snap_decode_i16 on one int16 I/Q file and prints, as JSON,
 * the decoder's snapshot diagnostics plus every H pulse it found (sub-sample position) and the field row it
 * assigned, and the picture rows this snapshot wrote (rows_written, from st.row_seq). The decoder is compiled
 * into this file unchanged (#include of cvbs_snap.c, with the existing CVBS_SNAP_HOST_DEBUG hook), so the
 * per-line positions are the decoder's own, not a re-implementation.
 *
 * usage: snap_probe file.iq single|pair [lane 0|1|mrc|div] [fs_hint_hz, 0 = auto] [pic_out.raw]
 *   Any other type or lane is refused: one line on stderr, exit code 2, nothing on stdout.
 *   pic_out.raw (optional): the picture the decoder wrote, raw uint8 out_h x 640 (CVBS_SNAP_W), row-major,
 *   dumped from st.luma after the decode — read-only on the decoder state, its behaviour is not altered.
 * build: cc -O2 -I demod/cvbs_snap -o snap_probe demod/synth/snap_probe.c
 */
#define CVBS_SNAP_HOST_DEBUG 1
static int g_dbg_n;
static int g_dbg_vb[1024];
static float g_dbg_ln[1024], g_dbg_lf[1024];
void cvbs_snap_debug_line(int vb, float ln, float lf, float lf0)
{
    (void)lf0;
    if (g_dbg_n < 1024) { g_dbg_vb[g_dbg_n] = vb; g_dbg_ln[g_dbg_n] = ln; g_dbg_lf[g_dbg_n] = lf; }
    g_dbg_n++;
}
#include "cvbs_snap.c"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static cvbs_snap_t st;
static int16_t buf[CVBS_SNAP_MAX_N * 4];

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: %s file.iq single|pair [lane] [fs_hint] [pic_out.raw]\n", argv[0]); return 2; }
    if (strcmp(argv[2], "single") != 0 && strcmp(argv[2], "pair") != 0) {
        fprintf(stderr, "%s: unknown type '%s', expected single or pair\n", argv[1], argv[2]);
        return 2;
    }
    uint32_t stride = strcmp(argv[2], "pair") == 0 ? 4u : 2u;
    uint32_t lane = 0u;
    if (argc <= 3 || strcmp(argv[3], "0") == 0) lane = 0u;
    else if (strcmp(argv[3], "1") == 0) lane = 1u;
    else if (strcmp(argv[3], "mrc") == 0) lane = CVBS_SNAP_LANE_MRC;
    else if (strcmp(argv[3], "div") == 0) lane = CVBS_SNAP_LANE_DIV;
    else { fprintf(stderr, "unknown lane '%s', expected 0, 1, mrc or div\n", argv[3]); return 2; }
    uint32_t fs_hint = argc > 4 ? (uint32_t)strtoul(argv[4], 0, 10) : 0u;
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 2; }
    size_t nb = fread(buf, 1, sizeof(buf), f);
    fclose(f);
    uint32_t steps = (uint32_t)(nb / (2u * stride));
    cvbs_snap_init(&st);
    g_dbg_n = 0;
    int lines = cvbs_snap_decode_i16(&st, buf, steps, stride, stride == 4u ? lane : 0u, fs_hint);
    const int first_active = st.is_pal ? 22 : 17;
    printf("{\"steps\":%u,\"fs\":%u,\"L\":%.4f,\"is_pal\":%d,\"out_h\":%d,\"n_h\":%u,\"n_eq\":%u,\"n_broad\":%u,"
           "\"vref\":%d,\"clicks_pm\":%u,\"lines\":%d,\"rejected\":%u,\"lane_a_weight_pm\":%u,\"q_a\":%.6f,\"q_b\":%.6f,"
           "\"ln_frac_x1000\":%d,\"tip\":%.5f,\"blank\":%.5f,\"h\":[",
           steps, st.fs, st.line_samples, st.is_pal, st.out_h, st.n_h, st.n_eq, st.n_broad, st.vref, st.clicks_pm,
           lines, st.lines_rejected, st.lane_a_weight_pm, (double)st.lane_q_a, (double)st.lane_q_b,
           (int)st.ln_frac_x1000, (double)st.tip, (double)st.blank);
    /* g_h holds the H pulses of the final classify(); the debug hook ran once per H pulse in the same order */
    int nh = (int)st.n_h;
    for (int i = 0; i < nh && i < MAX_H; i++) {
        int row = -1, vb = -2;
        float ln = 0.0f;
        if (i < g_dbg_n && i < 1024) {
            vb = g_dbg_vb[i]; ln = g_dbg_ln[i];
            row = f_round(g_dbg_ln[i] - g_dbg_lf[i]) - first_active;
        }
        int written = (row >= 0 && row < st.out_h && st.row_seq[row] == st.seq) ? 1 : 0;
        printf("%s[%.4f,%d,%.4f,%d,%d]", i ? "," : "", (double)g_h[i], vb, (double)ln, row, written);
    }
    /* the picture rows this snapshot wrote: row_seq is the decoder's own record of what is in st.luma */
    printf("],\"rows_written\":[");
    for (int r = 0, first_r = 1; r < st.out_h; r++)
        if (st.row_seq[r] == st.seq) { printf("%s%d", first_r ? "" : ",", r); first_r = 0; }
    printf("],\"dbg_calls\":%d}\n", g_dbg_n);
    if (argc > 5) {
        FILE *pf = fopen(argv[5], "wb");
        if (!pf) { perror(argv[5]); return 2; }
        fwrite(st.luma, 1, (size_t)st.out_h * CVBS_SNAP_W, pf);
        fclose(pf);
    }
    return 0;
}
