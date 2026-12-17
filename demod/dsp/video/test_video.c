// SPDX-License-Identifier: AGPL-3.0-or-later
/* Host harness for demod/dsp/video — an adaptation of tinkglass mods/analog/test/video_test.c.
 * video.h: "No video signal" goes when a picture's lines arrive, and only then. The original also
 * drives the real decoder (fm_cvbs_demod.c) on signals made from a transmitter model; that part
 * lives in the decoder's own port (#194) and is covered by its harness, so what is left here is
 * video.h's own logic: the noise measure, the edge-of-range hysteresis, and the first second. */
#include "video.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

/* The noise measure on phase streams made here: a still picture's phase steps are small, a fade's
 * are big, noise alone is bigger still — the same ordering the decoder's seconds show. */
static unsigned steps_of(const uint8_t *ph, int n) { return noise_steps(ph, n); }

static void noise_measure(void) {
    static uint8_t ph[2048];
    /* a smooth ramp: every step is 1, none is over the video's deviation allows */
    for (int i = 0; i < 2048; i++) ph[i] = (uint8_t)(i * 3);
    CHECK(steps_of(ph, 2048) == 0, "a smooth ramp measures as noise");
    /* a slow fade plus a little noise: a few steps over the limit */
    unsigned seed = 1;
    int phase = 0;
    for (int i = 0; i < 2048; i++) {
        seed = seed * 1103515245u + 12345u;
        phase += 4 + (int)((seed >> 16) % 9) - 4;
        ph[i] = (uint8_t)phase;
    }
    const unsigned slow = steps_of(ph, 2048);
    /* white noise: about a quarter of the steps are over the limit */
    for (int i = 0; i < 2048; i++) { seed = seed * 1103515245u + 12345u; ph[i] = (uint8_t)(seed >> 16); }
    const unsigned loud = steps_of(ph, 2048);
    CHECK(slow < 30 && loud > slow * 3, "the noise measure orders the streams: %u and %u of 2048", slow, loud);
}

/* At the edge of range good and bad seconds alternate: what is on the screen stays, either way */
static void edge_of_range(void) {
    const video_second_t good = { .fields = 60, .noise = 15, .syncs = 200, .on_time = 70 }, bad = { .fields = 60, .noise = 19, .syncs = 40, .on_time = 20 };
    video_t v;
    for (int from = 0; from < 2; from++) {
        v = (video_t){ .video = from };
        for (int i = 0; i < 20; i++) CHECK(video_next(&v, i & 1 ? &bad : &good, 0) == from, "turned %s in second %d", from ? "off" : "on", i);
    }
    CHECK(!video_next(&v, &bad, 0) && !video_next(&v, &bad, 0), "two bad seconds");
    CHECK(!video_next(&v, &good, 0) && video_next(&v, &good, 0), "two good seconds");
}

/* The first second comes in quarters: its lines alone decide nothing, its clear fields do */
static void first_second(void) {
    const video_second_t lines = { .fields = 15, .noise = 12, .syncs = 200, .on_time = 95 }, clear = { .fields = 15, .clear = 15, .syncs = 240, .on_time = 95 };
    video_t v;
    CHECK(!video_link(&lines, 1) && video_link(&lines, 0), "a link by a quarter second's lines");
    CHECK(video_link(&clear, 1), "no link with clear fields");
    v = (video_t){ .video = 0 };
    for (int i = 0; i < 4; i++) CHECK(!video_next(&v, &lines, 1), "on in quarter %d", i);
    CHECK(!video_next(&v, &lines, 0) && video_next(&v, &lines, 0), "two seconds after the first");
}

int main(void) {
    noise_measure();
    edge_of_range();
    first_second();
    if (fails) return 1;
    puts("video: ok");
    return 0;
}