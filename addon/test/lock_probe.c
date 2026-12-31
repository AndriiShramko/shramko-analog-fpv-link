// SPDX-License-Identifier: AGPL-3.0-or-later
/* lock_probe.c — what one build of the receiver's demodulator makes of one signal: the sync evidence and the
 * lock flag, one line.
 *
 * tests/test_addon_lock.py builds this against a pristine receiver tree (only its view/fm_cvbs_demod.c and .h,
 * colour off) and runs it once a signal:
 *
 *   lock_probe <fs> clean          a made clean NTSC picture: the demodulator has to lock (a control)
 *   lock_probe <fs> carrier        a carrier with no sync in it: it has to stay unlocked (the other control)
 *   lock_probe <fs> false-carrier  the clean picture where the carrier belongs: the carrier control's negative
 *                                  control, it has to lock so that a lock on anything is caught
 *   lock_probe <fs> lane <file> <off> <stride> <name>
 *                                  one lane of a recording in demod/data, in one call of
 *                                  fm_cvbs_process_i16_strided: <off> and <stride> in int16 words (a single
 *                                  file: 0 and 2; a pair's lane 0: 0 and 4, lane 1: 2 and 4, as
 *                                  demod/data/README.md gives them)
 *
 * Each run prints one line: <name>, a tab, and locked=… hsync=… on_time=… missed=… vsync=… fields=… — the
 * demodulator's own telemetry (fm_cvbs_demod.h: hsync_locked and the counts beside it). Nothing but argv goes
 * in: no clock, no randomness, no environment, so one build prints the same lines on every run. The clean
 * signal's levels are those upstream measured on real recordings (their test/sync_test.c: blanking at -0.65
 * radians a sample, the sync tip 0.45 below it, picture up to 1.1 above), its timing is NTSC's: 63.5555 us a
 * line, 262.5 lines a field, 4.7 us line syncs, the vertical interval's 2.3 us equalising and 27.1 us broad
 * pulses. The carrier is the blanking frequency held: a transmitter with no video on it.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "fm_cvbs_demod.h"

#define AMP     1000.0        /* stays well within the ±2048 of the recordings */
#define BLANK   (-0.65)       /* radians a sample: blanking; the sync tip lies 0.45 below it */
#define SYNC    (BLANK - 0.45)
#define LINE_HZ 15734.2657    /* NTSC's line rate */
#define CHUNK   2048          /* complex samples a call of the demodulator */
#define SECONDS 0.3           /* a control signal is this long: upstream's own test has its picture lock in 250 ms */

static double fs, pl, us;     /* the sample rate, samples a line, samples a microsecond */
static fm_cvbs_demod_t d;
static int16_t buf[2 * CHUNK];

/* The frequency a clean NTSC camera's signal carries at sample n, in radians a sample. */
static double video(double n)
{
    const double t = n / pl;
    const long half = (long)floor(2 * t);
    const long j = ((half % 525) + 525) % 525;                /* the half-line of the field (262.5 lines) */
    const double x = (2 * t - (double)half) * pl / 2 / us;    /* us into the half-line */
    if (j < 18) {                                             /* the vertical interval */
        const double w = (j >= 6 && j < 12) ? 27.1 : 2.3;     /* broad pulses, else equalising ones */
        return x < w ? SYNC : BLANK;
    }
    if (half % 2 == 0) {                                      /* the start of a picture line */
        if (x < 4.7) return SYNC;
        if (x > 10.9 && x < 62.0)
            return BLANK + 1.1 * (((int)((x - 10.9) / 6.4) & 1) ? 0.3 : 0.8);
    }
    return BLANK;
}

static double carrier(double n) { (void)n; return BLANK; }

/* The signal of gen(), FM'd into int16 I/Q and fed to the demodulator, as the recordings are fed. */
static void synth(double (*gen)(double))
{
    const long n = (long)(SECONDS * fs);
    double phase = 0;
    for (long at = 0; at < n; ) {
        const long k = n - at < CHUNK ? n - at : CHUNK;
        for (long i = 0; i < k; i++) {
            phase += gen((double)(at + i));
            phase -= 2 * M_PI * floor(phase / (2 * M_PI));
            buf[2 * i]     = (int16_t)lrint(AMP * cos(phase));
            buf[2 * i + 1] = (int16_t)lrint(AMP * sin(phase));
        }
        fm_cvbs_process_i16_strided(&d, buf, (uint32_t)k, 2, 0, 0);
        at += k;
    }
}

/* One lane of a recording: all of it in one call, from its int16 word <off>, one sample every <stride> words. */
static void lane(const char *file, long off, long stride)
{
    FILE *f = fopen(file, "rb");
    long bytes;
    int16_t *iq;
    if (!f) { fprintf(stderr, "lock_probe: cannot open %s\n", file); exit(2); }
    if (fseek(f, 0, SEEK_END) != 0 || (bytes = ftell(f)) < 4 || fseek(f, 0, SEEK_SET) != 0) {
        fprintf(stderr, "lock_probe: cannot measure %s\n", file);
        exit(2);
    }
    iq = malloc((size_t)bytes);
    if (!iq || fread(iq, 1, (size_t)bytes, f) != (size_t)bytes) {
        fprintf(stderr, "lock_probe: cannot read %s\n", file);
        exit(2);
    }
    fclose(f);
    const long words = bytes / 2;
    if (off < 0 || stride < 2 || words < off + 2) {
        fprintf(stderr, "lock_probe: %s holds %ld int16 words, no lane at %ld every %ld\n", file, words, off, stride);
        exit(2);
    }
    const long count = (words - 2 - off) / stride + 1;        /* whole complex samples the lane has */
    fm_cvbs_process_i16_strided(&d, iq + off, (uint32_t)count, (uint32_t)stride, 0, 0);
    free(iq);
}

static int report(const char *name)
{
    printf("%s\tlocked=%d hsync=%u on_time=%u missed=%d vsync=%u fields=%u\n", name,
           d.hsync_locked, d.hsync_count, d.hsync_on_time, d.missed_hsync, d.vsync_count, d.frames_completed);
    return 0;
}

int main(int argc, char **argv)
{
    const char *mode;
    if (argc != 3 && !(argc == 7 && !strcmp(argv[2], "lane"))) {
        fprintf(stderr, "use: lock_probe <fs> clean|carrier|false-carrier\n"
                        "     lock_probe <fs> lane <file> <off> <stride> <name>\n");
        return 2;
    }
    fs = atof(argv[1]);
    if (fs < 1e6) { fprintf(stderr, "lock_probe: %s is no sample rate\n", argv[1]); return 2; }
    pl = fs / LINE_HZ;
    us = fs / 1e6;
    mode = argv[2];
    fm_cvbs_init(&d, (uint32_t)(fs + 0.5), 0);                /* colour off */
    if (!strcmp(mode, "clean"))         { synth(video);   return report("clean"); }
    if (!strcmp(mode, "carrier"))       { synth(carrier); return report("carrier"); }
    if (!strcmp(mode, "false-carrier")) { synth(video);   return report("carrier"); }
    if (!strcmp(mode, "lane")) {
        lane(argv[3], atol(argv[4]), atol(argv[5]));
        return report(argv[6]);
    }
    fprintf(stderr, "lock_probe: %s is no mode\n", mode);
    return 2;
}
