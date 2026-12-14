/* SPDX-License-Identifier: AGPL-3.0-or-later
 * live_check: drives the real live decoder (colour-live/source/daemon_c1/stream/cvbs_stream.c, PR #93) with a full
 * synthetic NTSC signal and dumps the Cb,Cr bytes of every delivered row, so a CVS_NEON=0 build and a CVS_NEON=1 build
 * can be compared on the same input. PC only (x86-64, or aarch64 under qemu-user); nothing here talks to a device.
 *
 * Signal: 525-line interlaced NTSC (equalising and serrated broad pulses, field 2 starting mid-line), 20 IRE burst on
 * -U, SMPTE 75 % bars, VTX subcarrier off by --ppm, written as int8 FM phase-increment codes (code = -30 + IRE, so
 * sync tip -70, blank -30, peak white 70) and fed in 4096-sample blocks like the daemon's records.
 *
 *   live_check [--frames N] [--ppm P] [--noise CODES] [--chroma SCALE] [--nocolour] [--out FILE]
 * Prints rows seen, colour rows, Cb,Cr summary per bar; with --out writes field,row,640 bytes per colour row.
 */
#include "cvbs_stream.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern uint32_t cvbs_stream_colour;

#define FS 15360000u
static const double FSC = 3579545.45;
typedef struct { double y, cpp, ph; } bar_t;
static const bar_t BARS[7] = {
    {76.9, 0.0, 0.0}, {69.0, 62.1, 167.1}, {56.1, 87.7, 283.5}, {48.2, 81.9, 240.7},
    {36.2, 81.9, 60.7}, {28.2, 87.7, 103.5}, {15.4, 62.1, 347.1},
};

typedef struct { FILE *out; long rows, colour_rows; double sum_cb[7], sum_cr[7]; long n[7]; int last; const cvbs_stream_t *st; } ctx_t;

static void on_line(void *vctx, int row, int field, const uint8_t *luma, uint64_t sync_index, uint32_t flags)
{
    ctx_t *c = vctx;
    (void)luma; (void)sync_index; (void)flags;
    c->rows++;
    if (!c->st->uv_on) return;
    c->colour_rows++;
    if (c->out) {
        uint8_t hdr[2] = {(uint8_t)field, (uint8_t)row};
        fwrite(hdr, 1, 2, c->out);
        fwrite(c->st->uv, 1, CVBS_STREAM_W, c->out);
    }
    if (!c->last || row < 20 || row > 220) return;
    for (int b = 1; b < 7; b++) {
        int xa = (int)((b + 0.25) * CVBS_STREAM_W / 7.0) & ~1, xb = (int)((b + 0.75) * CVBS_STREAM_W / 7.0) & ~1;
        for (int x = xa; x < xb; x += 2) { c->sum_cb[b] += c->st->uv[x] - 128.0; c->sum_cr[b] += c->st->uv[x + 1] - 128.0; c->n[b]++; }
    }
}

static uint32_t rng = 1u;
static double g_chroma = 0.5;   /* bars chroma scale; 0.5 keeps PR #93's gain (set for its own signal) off the 0/255 rails */
static double gauss(void)
{
    double s = 0; for (int i = 0; i < 12; i++) { rng = rng * 1664525u + 1013904223u; s += (double)(rng >> 8) / 16777216.0; }
    return s - 6.0;
}

/* IRE at time t (us) inside half-line h (0..1049) of the frame; k = absolute sample for the subcarrier */
static double ntsc_ire(int h, double t, double wk)
{
    const double HL = 1e6 / (FSC * 2.0 / 455.0) / 2.0;   /* half-line, us */
    int f2 = h >= 525, hh = f2 ? h - 525 : h;             /* half-line index from the start of this field's V interval */
    if (hh < 18) {                                        /* 3 lines equalising, 3 broad, 3 equalising */
        if (hh < 6 || hh >= 12) return t < 2.3 ? -40.0 : 0.0;
        return t < HL - 4.7 ? -40.0 : 0.0;
    }
    int line_half = f2 ? (h - 525 + 1) % 2 : h % 2;     /* 0 = the half that starts a line */
    double tl = line_half == 0 ? t : t + HL;              /* us from this line's H sync edge */
    if (tl < 4.7) return -40.0;
    if (tl >= 5.3 && tl < 7.8) return 10.0 * sin(wk + M_PI);
    int line_in_field = (hh + (f2 ? 1 : 0)) / 2;          /* 0-based line within the field */
    if (line_in_field < 20 || tl < 9.5 || tl >= 62.1) return 0.0;
    int b = (int)((tl - 9.5) / (52.6 / 7.0)); if (b > 6) b = 6;
    return BARS[b].y + g_chroma * 0.5 * BARS[b].cpp * sin(wk + BARS[b].ph * M_PI / 180.0);
}

int main(int argc, char **argv)
{
    int frames = 10, nocolour = 0; double ppm = 20.0, noise = 0.0; const char *outp = NULL;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--frames") && i + 1 < argc) frames = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--ppm") && i + 1 < argc) ppm = atof(argv[++i]);
        else if (!strcmp(argv[i], "--noise") && i + 1 < argc) noise = atof(argv[++i]);
        else if (!strcmp(argv[i], "--out") && i + 1 < argc) outp = argv[++i];
        else if (!strcmp(argv[i], "--chroma") && i + 1 < argc) g_chroma = atof(argv[++i]);
        else if (!strcmp(argv[i], "--nocolour")) nocolour = 1;
        else { fprintf(stderr, "usage: live_check [--frames N] [--ppm P] [--noise CODES] [--chroma SCALE] [--nocolour] [--out FILE]\n"); return 2; }
    }
    static cvbs_stream_t st;
    ctx_t c; memset(&c, 0, sizeof c);
    c.st = &st;
    if (outp && !(c.out = fopen(outp, "wb"))) { perror(outp); return 1; }
    cvbs_stream_colour = nocolour ? 0u : 1u;
    cvbs_stream_init(&st, FS, on_line, &c);

    const double us = FS * 1e-6, HL = 1e6 / (FSC * 2.0 / 455.0) / 2.0 * us;   /* half-line in samples */
    const double wsc = 2.0 * M_PI * FSC * (1.0 + ppm * 1e-6) / (double)FS;
    const double e0 = 37.29;                                                     /* first half-line start */
    const uint64_t total = (uint64_t)(HL * 1050.0 * frames);
    enum { BLK = 4096 };
    int8_t blk[BLK];
    uint64_t k = 0;
    while (k < total) {
        uint32_t n = 0;
        for (; n < BLK && k < total; n++, k++) {
            double hp = ((double)k - e0) / HL;
            double ire = -30.0 + 30.0;                  /* before the first half-line: blank */
            if (hp >= 0) {
                uint64_t hi = (uint64_t)hp;
                int h = (int)(hi % 1050u);
                double t = (hp - (double)hi) * HL / us;
                ire = ntsc_ire(h, t, wsc * (double)k);
            }
            double v = -30.0 + ire + (noise > 0 ? noise * gauss() : 0.0);
            long q = lround(v); if (q < -127) q = -127; if (q > 127) q = 127;
            blk[n] = (int8_t)q;
        }
        c.last = k > total - (uint64_t)(HL * 1050.0 * 2);   /* summarise the last two frames */
        cvbs_stream_feed(&st, blk, n, k - n);
    }
    if (c.out) fclose(c.out);
    cvbs_stream_stats_t s; cvbs_stream_get_stats(&st, &s);
    printf("samples %llu lines_out %llu fields %llu vsync %llu rows %ld colour_rows %ld\n",
           (unsigned long long)s.samples, (unsigned long long)s.lines_out, (unsigned long long)s.fields,
           (unsigned long long)s.vsync_seen, c.rows, c.colour_rows);
    static const char *nm[7] = {"grey", "yellow", "cyan", "green", "magenta", "red", "blue"};
    static const double R[7] = {.75,.75,0,0,.75,.75,0}, G[7] = {.75,.75,.75,.75,0,0,0}, B[7] = {.75,0,.75,0,.75,0,.75};
    for (int b = 1; b < 7; b++) {
        if (!c.n[b]) continue;
        double Y = 0.299 * R[b] + 0.587 * G[b] + 0.114 * B[b];
        double wh = atan2(0.713 * (R[b] - Y), 0.564 * (B[b] - Y)) * 180.0 / M_PI;
        double cb = c.sum_cb[b] / c.n[b], cr = c.sum_cr[b] / c.n[b];
        double h = atan2(cr, cb) * 180.0 / M_PI;
        printf("%-8s Cb %+7.2f Cr %+7.2f hue %+7.2f (want %+7.2f, err %+6.2f)\n", nm[b], cb, cr, h, wh, remainder(h - wh, 360.0));
    }
    return (nocolour || c.colour_rows > 0) ? 0 : 1;
}
