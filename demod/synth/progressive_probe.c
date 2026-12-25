/*
 * progressive_probe.c -- host-side probe for the daemon_r13gw FM-CVBS demodulator's
 * progressive chroma stage (issue #73).  Reads a file of int8 FM-S8 phase bytes
 * (127 codes == pi rad/sample, the stream_ph.h contract), feeds them through
 * fm_cvbs_process_phase_i8, and prints the decoder's lock + progressive-chroma
 * diagnostics so a host test can assert on them.  Needs no goggles.
 *
 * Build (zig as the C compiler):
 *   python -m ziglang cc -O2 -I release/next/source/daemon_r13gw \
 *       -o progressive_probe demod/synth/progressive_probe.c \
 *       release/next/source/daemon_r13gw/fm_cvbs_demod.c
 *
 * Usage: progressive_probe <phase.i8> [rate_hz]
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "fm_cvbs_demod.h"

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "Usage: %s <phase.i8> [rate_hz]\n", argv[0]);
        return 2;
    }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { fprintf(stderr, "cannot read %s\n", argv[1]); return 1; }
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return 1; }
    long n = ftell(f);
    if (n <= 0) { fclose(f); return 1; }
    rewind(f);
    int8_t *buf = (int8_t *)malloc((size_t)n);
    if (!buf || fread(buf, 1, (size_t)n, f) != (size_t)n) { free(buf); fclose(f); return 1; }
    fclose(f);

    uint32_t rate = (argc >= 3) ? (uint32_t)strtoul(argv[2], NULL, 0) : 15360000u;
    fm_cvbs_demod_t d;
    fm_cvbs_init(&d, rate, 1);
    int fields = fm_cvbs_process_phase_i8(&d, buf, (uint32_t)n);

    printf("progressive_probe: rate=%u samples=%ld fields=%d hsync=%u vsync=%u "
           "color_locked=%d last_burst_amp=%.4f est_snr_db=%.2f chroma_stage=%d chroma_hist=%d out=640x%d\n",
           rate, n, fields, d.hsync_count, d.vsync_count, d.color_locked,
           d.last_burst_amp, d.est_snr_db, d.chroma_stage, d.chroma_hist,
           d.out_h > 0 ? d.out_h : 240);
    free(buf);
    return 0;
}