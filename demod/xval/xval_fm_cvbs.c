/*
 * xval_fm_cvbs.c -- M1 FM-S8 cross-validation adapter (shramko-analog-fpv-link).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 *
 * Feeds a recorded single-antenna I/Q capture into the vendored AnalG3N host
 * decoder and dumps the decoded frame plus its sync / colour-lock statistics.
 *
 * Why: the ecosystem deep-dive (docs/latency/ECOSYSTEM-DEEPDIVE-1211.md, M1) noted
 * that AnalG3N's fm_cvbs demodulator and our streaming decoder share the same FM-S8
 * contract (127 codes == pi rad/sample, demod/stream/stream_ph.h PH_CODES_PER_PI).
 * This adapter is the cheap half of that cross-validation: run BOTH decoders over the
 * exact same recorded input (demod/data/s8_1.iq / s8_6.iq) and compare the pictures,
 * so a regression in either decoder shows up as a picture difference.
 *
 * Input format (demod/data/README.md): a "single" capture -- raw signed 16-bit
 * little-endian interleaved [I,Q], one complex sample per 4 bytes, 15.36 MS/s,
 * 12-bit ADC values within +/-2048. That is exactly what fm_cvbs_process_i16 wants
 * (interleaved int16 I/Q, count = number of complex samples), so the file is fed
 * straight through with no re-layout.
 *
 * The decoder itself is AnalG3N's fm_cvbs_demod.c, vendored UNMODIFIED under
 * vendor/analg3n/ (GPL-3.0-or-later; this repo is AGPL-3.0-or-later, a clean
 * one-way combination). See vendor/analg3n/ATTRIBUTION.md. It is self-contained C99
 * (its own fast_atan2f, zero libm) and compiles for the host with the NEON paths
 * disabled, so no goggles and no special hardware are needed to run this.
 *
 * Build (from the repository root; zig as the C compiler: python -m pip install ziglang):
 *   python -m ziglang cc -O2 -I demod/xval/vendor/analg3n -o xval_fm_cvbs \
 *       demod/xval/xval_fm_cvbs.c demod/xval/vendor/analg3n/fm_cvbs_demod.c
 *
 * Usage:
 *   ./xval_fm_cvbs <in.iq> <out.ppm> [rate_hz]
 *
 * rate_hz defaults to 15360000 (the s8_ capture rate). Exit status is 0 when the
 * decoder locked at least one field, 1 otherwise, so the test can assert on it.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fm_cvbs_demod.h"

static uint8_t *read_file(const char *path, size_t *out_len)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
    long n = ftell(f);
    if (n <= 0) { fclose(f); return NULL; }
    rewind(f);
    uint8_t *buf = (uint8_t *)malloc((size_t)n);
    if (!buf) { fclose(f); return NULL; }
    if (fread(buf, 1, (size_t)n, f) != (size_t)n) { free(buf); fclose(f); return NULL; }
    fclose(f);
    *out_len = (size_t)n;
    return buf;
}

/* Same dump as AnalG3N's analog_offline.c: the decoder's own ARGB framebuffer. */
static int write_ppm(const char *path, const fm_cvbs_demod_t *d)
{
    FILE *f = fopen(path, "wb");
    if (!f) return -1;
    int h = d->out_h > 0 ? d->out_h : 240;
    fprintf(f, "P6\n640 %d\n255\n", h);
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < 640; x++) {
            uint32_t p = d->fb[y * 640 + x];
            uint8_t rgb[3] = { (uint8_t)(p >> 16), (uint8_t)(p >> 8), (uint8_t)p };
            fwrite(rgb, 1, 3, f);
        }
    }
    fclose(f);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc < 3) {
        fprintf(stderr, "Usage: %s <in.iq> <out.ppm> [rate_hz]\n"
                        "  in.iq: single-antenna capture, interleaved int16 [I,Q], 4 B/sample\n",
                argv[0]);
        return 2;
    }
    size_t len = 0;
    uint8_t *buf = read_file(argv[1], &len);
    if (!buf) { fprintf(stderr, "cannot read %s\n", argv[1]); return 1; }

    uint32_t rate  = (argc >= 4) ? (uint32_t)strtoul(argv[3], NULL, 0) : 15360000u;
    uint32_t nsamp = (uint32_t)(len / 4u); /* one complex sample per 4 bytes [I,Q] */

    fm_cvbs_demod_t d;
    fm_cvbs_init(&d, rate, 1);
    /* AnalG3N's sync separator + colour-burst PLL need at least one whole NTSC
     * field (262.5 lines) to lock, but the published demod/data snapshots are
     * ~172 lines -- under one field -- so fed exactly once they stay unlocked and
     * the frame comes out black. Feed the capture repeatedly until the decoder has
     * locked two fields. Its state (previous sample, DC estimate, AGC, flywheel)
     * carries across calls, so this is one continuous stream with a discontinuity
     * at each wrap that the free-run holdover rides through. A capture that is
     * already two fields long locks on the first pass and the loop runs once. */
    int fields = 0;
    for (int rep = 0; rep < 32 && fields < 2; rep++)
        fields += fm_cvbs_process_i16(&d, (const int16_t *)buf, nsamp);

    printf("xval fm_cvbs: in=%s rate=%u samples=%u fields=%d hsync=%u vsync=%u color_locked=%d out=640x%d\n",
           argv[1], rate, nsamp, fields, d.hsync_count, d.vsync_count, d.color_locked,
           d.out_h > 0 ? d.out_h : 240);

    if (write_ppm(argv[2], &d) != 0) {
        fprintf(stderr, "cannot write %s\n", argv[2]);
        free(buf);
        return 1;
    }

    /* A feed that is too short (or badly tuned) can make the decoder report a field
     * while still leaving the frame black -- that is exactly what a single ~172-line
     * snapshot did before the repeat loop above was added. So check the frame really
     * carries picture (luma spread) before calling the run a pass.
     * Exit 0 = locked AND drew a real picture; non-zero otherwise, so a test can
     * assert on it. var > 25 is ~std > 5: a black frame is ~0, a real picture is
     * in the thousands. */
    int    rows = d.out_h > 0 ? d.out_h : 240;
    double sum = 0.0, sumsq = 0.0;
    const int npix = 640 * rows;
    for (int i = 0; i < npix; i++) {
        uint32_t p = d.fb[i];
        double y = 0.299 * (double)((p >> 16) & 0xffu)
                 + 0.587 * (double)((p >> 8) & 0xffu)
                 + 0.114 * (double)(p & 0xffu);
        sum   += y;
        sumsq += y * y;
    }
    double mean = sum / npix;
    double var  = sumsq / npix - mean * mean;
    if (var < 0.0) var = 0.0;
    printf("xval luma: mean=%.1f var=%.0f (pass needs var>25, i.e. a real picture, not a black frame)\n",
           mean, var);
    printf("wrote %s\n", argv[2]);
    free(buf);
    return (fields > 0 && var > 25.0) ? 0 : 1;
}