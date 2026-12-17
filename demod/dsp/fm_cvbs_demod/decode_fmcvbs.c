/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Host harness for the ported fm_cvbs_demod (this folder): feed recorded .iq captures from
 * demod/data/, print the lock telemetry, and dump the decoded luma plane as a P5 PGM so a test
 * can compare the port against the cvbs_snap oracle the same way tests/test_fm_ntsc.py does.
 *
 * usage: decode_fmcvbs out.pgm file1.iq single|pair [file2.iq single|pair ...]
 *   single = [I,Q] int16 LE per sample (stride 2)
 *   pair   = [Ia,Qa,Ib,Qb] int16 LE per sample (stride 4; antenna A is decoded)
 * The files go into one demodulator instance in order (the state carries across calls), so a
 * short capture can be joined with another to fill a field, exactly as decode_data.c does.
 *
 * build (from the repository root; -DCVBS_OUT_YUV makes out_y the luma plane the PGM dumps):
 *   python -m ziglang cc -O2 -DCVBS_OUT_YUV -I demod/dsp/fm_cvbs_demod \
 *       -o decode_fmcvbs demod/dsp/fm_cvbs_demod/decode_fmcvbs.c demod/dsp/fm_cvbs_demod/fm_cvbs_demod.c
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fm_cvbs_demod.h"

static fm_cvbs_demod_t g_d;

int main(int argc, char **argv)
{
    if (argc < 4 || ((argc - 2) & 1)) {
        fprintf(stderr, "usage: %s out.pgm file.iq single|pair [...]\n", argv[0]);
        return 1;
    }
    const char *out_pgm = argv[1];
    fm_cvbs_init(&g_d, 15360000u, 1);          /* the recordings are 15.36 MS/s Sparrow2 I/Q */
    int total_fields = 0;
    for (int a = 2; a + 1 < argc; a += 2) {
        uint32_t stride = strcmp(argv[a + 1], "pair") == 0 ? 4u : 2u;
        FILE *f = fopen(argv[a], "rb");
        if (!f) { perror(argv[a]); return 1; }
        fseek(f, 0, SEEK_END);
        long nb = ftell(f);
        fseek(f, 0, SEEK_SET);
        int16_t *buf = (int16_t *) malloc((size_t) nb);
        if (!buf || fread(buf, 1, (size_t) nb, f) != (size_t) nb) { fprintf(stderr, "read fail %s\n", argv[a]); return 1; }
        fclose(f);
        uint32_t steps = (uint32_t) (nb / (2 * stride));
        int fields = stride == 2u ? fm_cvbs_process_i16(&g_d, buf, steps)
                                  : fm_cvbs_process_i16_strided(&g_d, buf, steps, stride, 0, 0);
        free(buf);
        total_fields += fields;
        printf("%s: %ld B steps=%u stride=%u fields=%d\n", argv[a], nb, steps, stride, fields);
    }
    printf("out_h=%d hsync=%u vsync=%u frames=%u fields=%d color_locked=%d snr_db=%.2f\n",
           g_d.out_h, g_d.hsync_count, g_d.vsync_count, g_d.frames_completed, total_fields,
           g_d.color_locked, (double) g_d.est_snr_db);
    FILE *o = fopen(out_pgm, "wb");
    if (!o) { perror(out_pgm); return 1; }
    fprintf(o, "P5\n%d %d\n255\n", CVBS_OUT_W, g_d.out_h);
    fwrite(g_d.out_y, 1, (size_t) CVBS_OUT_W * (size_t) g_d.out_h, o);
    fclose(o);
    return 0;
}