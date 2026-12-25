/* SPDX-License-Identifier: AGPL-3.0-or-later
 * sharpen_probe.c — host-side seam for the daemon_r13gw demodulator's optional luma edge
 * peaking (port of tinkglass-mod-analog PR #60, AGPL-3.0).  Feeds FM-S8 int8 phase bytes
 * through fm_cvbs_process_phase_i8 at a given sharpen level and dumps the rendered
 * 640 x out_h ARGB8888 framebuffer, so tests/test_luma_sharpening.py can compare the
 * peaking levels on the decoder's own output, not a re-implementation.
 *
 * usage: sharpen_probe <phase.i8> <sample_rate_hz> <sharpen 0..3> <out.fb>
 * build: cc -O2 -I release/next/source/daemon_r13gw -o sharpen_probe \
 *            demod/synth/sharpen_probe.c release/next/source/daemon_r13gw/fm_cvbs_demod.c
 */
#include <stdio.h>
#include <stdlib.h>
#include "fm_cvbs_demod.h"

static fm_cvbs_demod_t g_d;
static int8_t g_buf[65536];

int main(int argc, char **argv)
{
    if (argc != 5) {
        fprintf(stderr, "usage: %s <phase.i8> <rate> <sharpen> <out.fb>\n", argv[0]);
        return 2;
    }
    FILE *fin = fopen(argv[1], "rb");
    if (!fin) { perror(argv[1]); return 1; }

    /* Luma only (enable_color = 0): isolates the peaking pass from the chroma path. */
    fm_cvbs_init(&g_d, (uint32_t)strtoul(argv[2], NULL, 10), 0);
    g_d.sharpen = atoi(argv[3]);

    size_t n;
    while ((n = fread(g_buf, 1, sizeof g_buf, fin)) > 0)
        fm_cvbs_process_phase_i8(&g_d, g_buf, (uint32_t)n);

    FILE *fout = fopen(argv[4], "wb");
    if (!fout) { perror(argv[4]); return 1; }
    fwrite(g_d.fb, sizeof g_d.fb[0], (size_t)CVBS_OUT_W * (size_t)g_d.out_h, fout);
    fclose(fout);
    fclose(fin);
    printf("sharpen_probe: rate=%u sharpen=%d out_h=%d frames=%u\n",
           g_d.sample_rate_hz, g_d.sharpen, g_d.out_h, g_d.frames_completed);
    return 0;
}