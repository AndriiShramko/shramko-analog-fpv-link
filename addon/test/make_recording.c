// SPDX-License-Identifier: AGPL-3.0-or-later
/* make_recording.c: a recording for `analog_view -r` without a camera. Every line of every field carries the field's
 * number as grey bars, so a reader of the picture can tell which field it got, and whether all its lines are from it.
 *
 *   make_recording FILE ntsc|pal SECONDS [NOISE_FROM NOISE_TO]     noise only, instead of video, in these fields
 *
 * A line of picture, in 32 cells: 0 light, 1 dark, 2-11 the number's bits (light 1), highest first, 12-15 mid grey,
 * 16-31 a slope that moves by field; between the lines 90 and 110 cells 20-27 are fine black and white stripes, which
 * the receiver takes for the flight controller's text and draws in its own way. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../view/iq_pack.h"

#define FS 15360000.0
#define N  8176u                        /* samples a frame: 8192 bytes with the header */

static uint64_t rs = 88172645463325252ull;
static double urand(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return (double)(rs >> 11) / 9007199254740992.0; }

int main(int argc, char **argv)
{
    if (argc != 4 && argc != 6) { fprintf(stderr, "usage: %s FILE ntsc|pal SECONDS [NOISE_FROM NOISE_TO]\n", argv[0]); return 2; }
    const int pal = !strcmp(argv[2], "pal"), noise0 = argc == 6 ? atoi(argv[4]) : -1, noise1 = argc == 6 ? atoi(argv[5]) : -1;
    const double line = FS / (pal ? 15625.0 : 15734.2657), us = FS / 1e6;
    const long half = pal ? 625 : 525, group = pal ? 5 : 6;         /* half lines a field, pulses a group */
    FILE *f = fopen(argv[1], "wb");
    if (!f) { perror(argv[1]); return 1; }
    static uint8_t out[sizeof(struct iqp_frame_hdr) + N];
    struct iqp_frame_hdr h = { .magic = IQP_MAGIC, .fmt = IQP_FMT_PHASE8, .n = N, .peak = 1200 };
    double phase = 0;
    const long total = (long)(atof(argv[3]) * FS / N);
    for (long k = 0; k < total; k++) {
        h.seq = (uint16_t)k;
        memcpy(out, &h, sizeof h);
        for (unsigned i = 0; i < N; i++) {
            const double at = (double)k * N + i + 400.0, t = 2 * at / line;
            const long hl = (long)floor(t), field = hl / half, j = hl % (2 * half), fj = hl % half;
            const double x = (t - (double)hl) * line / 2 / us;      /* us into the half line */
            const int start = j % 2 == 0, eq = fj < group || (fj >= 2 * group && fj < 3 * group), broad = fj >= group && fj < 2 * group;
            const double lx = start ? x : x + line / 2 / us;        /* us into the line */
            double v = -0.65;                                       /* blanking, radians a sample; sync 0.45 below, white 1.1 above */
            if ((eq && x < 2.3) || (broad && x < 27.1) || (fj >= 3 * group && start && x < 4.7)) v = -1.10;
            else if (fj >= 40 && lx > 10.9 && lx < 62.0) {
                const double c = (lx - 10.9) / 51.1 * 32;
                const int cell = (int)c, row = (int)(fj / 2) - 20;
                double g = 0.45;
                if (cell == 0) g = 0.65;
                else if (cell == 1) g = 0.25;
                else if (cell < 12) g = field >> (11 - cell) & 1 ? 0.65 : 0.25;
                else if (cell >= 20 && cell < 28 && row >= 90 && row < 110) g = (int)(c * 2) & 1 ? 1.0 : 0.02;
                else if (cell >= 16) g = 0.3 + 0.3 * fmod((c - 16) / 16 + (double)(field % 50) / 50, 1.0);
                v += 1.1 * g;
            }
            phase += v + 0.03 * (urand() + urand() - 1);
            out[sizeof h + i] = field >= noise0 && field < noise1 ? (uint8_t)(urand() * 256) : (uint8_t)((long)lrint(phase * 256 / (2 * M_PI)) & 255);
        }
        phase = fmod(phase, 2 * M_PI);
        if (fwrite(out, sizeof out, 1, f) != 1) { perror(argv[1]); return 1; }
    }
    return fclose(f) ? 1 : 0;
}
