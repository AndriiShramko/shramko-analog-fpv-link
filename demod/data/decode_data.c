/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Host decoder for the recorded inputs in demod/data/ (see README.md there).
 * The files are already clean, time-contiguous runs, so there is no ring unroll and no
 * foreign-window search here: each file goes straight into cvbs_snap_decode_i16.
 *
 * usage: decode_data out.pgm file1.iq single|pair [file2.iq single|pair ...]
 *   single = [I,Q] int16 LE per sample (stride 2)
 *   pair   = [Ia,Qa,Ib,Qb] int16 LE per sample (stride 4)
 * env (same meaning as in test_cvbs_snap.c):
 *   LANE=0|1|mrc|div   which lane of a pair file, or both combined (default 0)
 *   FS_AUTO=1          let the decoder detect the sample rate (default: hint 15.36 MS/s)
 *   DESPIKE=1          run the AnalG3N 3-tap median despiker ahead of the click clamp (default off)
 *   NOCLAMP=1          skip the click clamp (hold-last-good), so the despiker runs alone (default off)
 * The printed line has the same fields as test_cvbs_snap, so results can be compared.
 *
 * build (from the repository root):
 *   python -m ziglang cc -O2 -I demod/cvbs_snap -o decode_data demod/data/decode_data.c demod/cvbs_snap/cvbs_snap.c
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cvbs_snap.h"

static cvbs_snap_t g_st;
static int16_t g_buf[CVBS_SNAP_MAX_N * 4];

int main(int argc, char **argv)
{
    if (argc < 4) { fprintf(stderr, "usage: %s out.pgm file.iq single|pair ...\n", argv[0]); return 1; }
    cvbs_snap_init(&g_st);
    const char *ln = getenv("LANE");
    uint32_t lane = !ln ? 0u : (ln[0] == 'm' ? CVBS_SNAP_LANE_MRC : ln[0] == 'd' ? CVBS_SNAP_LANE_DIV : (uint32_t)atoi(ln));
    uint32_t fs_hint = getenv("FS_AUTO") ? 0u : 15360000u;
    if (getenv("DESPIKE")) g_st.despike = 1;
    if (getenv("NOCLAMP")) g_st.noclamp = 1;
    for (int a = 2; a + 1 < argc; a += 2) {
        uint32_t stride = strcmp(argv[a + 1], "pair") == 0 ? 4u : 2u;
        FILE *f = fopen(argv[a], "rb");
        if (!f) { perror(argv[a]); return 1; }
        size_t nb = fread(g_buf, 1, sizeof(g_buf), f);
        fclose(f);
        uint32_t steps = (uint32_t)(nb / (2u * stride));
        int lines = cvbs_snap_decode_i16(&g_st, g_buf, steps, stride, stride == 4u ? lane : 0u, fs_hint);
        printf("%s: %zu B steps=%u stride=%u  fs=%u L=%.2f H=%u EQ=%u BR=%u vref=%d clicks=%u/1000 lines=%d rej=%u "
               "wa=%u qa=%.4f qb=%.4f fr=%d  tip=%.3f blank=%.3f\n",
               argv[a], nb, steps, stride, g_st.fs, g_st.line_samples, g_st.n_h, g_st.n_eq, g_st.n_broad,
               g_st.vref, g_st.clicks_pm, lines, g_st.lines_rejected, g_st.lane_a_weight_pm, (double)g_st.lane_q_a,
               (double)g_st.lane_q_b, (int)g_st.ln_frac_x1000, g_st.tip, g_st.blank);
    }
    int filled = 0;
    for (int r = 0; r < g_st.out_h; r++) if (g_st.row_seq[r]) filled++;
    printf("field rows filled %d/%d\n", filled, g_st.out_h);
    FILE *o = fopen(argv[1], "wb");
    if (!o) { perror(argv[1]); return 1; }
    fprintf(o, "P5\n%d %d\n255\n", CVBS_SNAP_W, g_st.out_h);
    fwrite(g_st.luma, 1, (size_t)CVBS_SNAP_W * (size_t)g_st.out_h, o);
    fclose(o);
    return 0;
}
