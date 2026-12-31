// SPDX-License-Identifier: AGPL-3.0-or-later
/* goggles_fake.c: screen.c, load.c and gfsk.c without goggles, for the add-on's tests on a PC: no display, and a radio
 * that is never there (the tests give analog_view a recording). A line of $SHRAMKO_FRAMES for every
 * picture that would go to the panel: a hash of all its pixels. $SHRAMKO_SLOW=n: every n-th picture takes 120 ms, so the
 * scaler falls behind and the decoder has to drop fields. $SHRAMKO_PANEL=1: a panel that the receiver can follow. */
#include "../view/gfsk.h"
#include "../view/load.h"
#include "../view/screen.h"
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

extern unsigned long long shramko_tap_ns __attribute__((weak)), shramko_tap_n __attribute__((weak));
static screen_buf_t b[2], *last;
static int busy[2], g_w, g_h, slow, panel;
static screen_stats_t st;
static FILE *frames;
static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;

int screen_open(int w, int h, int (*wait)(void))
{
    (void)wait;
    g_w = w; g_h = h;
    for (int i = 0; i < 2; i++) { b[i].y = calloc(1, (size_t)w * h * 3 / 2); b[i].uv = b[i].y + (size_t)w * h; b[i].stride = w; }
    slow = getenv("SHRAMKO_SLOW") ? atoi(getenv("SHRAMKO_SLOW")) : 0;
    panel = getenv("SHRAMKO_PANEL") != NULL;
    if (getenv("SHRAMKO_FRAMES")) frames = fopen(getenv("SHRAMKO_FRAMES"), "w");
    return 0;
}

screen_buf_t *screen_get(void)
{
    screen_buf_t *r = NULL;
    pthread_mutex_lock(&mu);
    for (int i = 0; i < 2 && !r; i++) if (!busy[i]) { busy[i] = 1; r = &b[i]; }
    pthread_mutex_unlock(&mu);
    return r;
}

void screen_put_back(screen_buf_t *x) { pthread_mutex_lock(&mu); busy[x - b] = 0; pthread_mutex_unlock(&mu); }

int screen_push(screen_buf_t *x)
{
    unsigned long long h = 14695981039346656037ull;
    for (long i = 0; i < (long)g_w * g_h * 3 / 2; i++) h = (h ^ x->y[i]) * 1099511628211ull;
    if (frames) { fprintf(frames, "%016llx\n", h); fflush(frames); }
    if (last) screen_put_back(last);
    last = x;
    st.pushed++;
    if (slow && st.pushed % (unsigned)slow == 0) usleep(120000);
    return 0;
}

screen_buf_t *screen_front(void) { return panel ? &b[0] : NULL; }
void screen_rows(screen_buf_t *x, int a, int c) { (void)x; (void)a; (void)c; }

int screen_vsync(void)
{
    if (!panel) return -1;
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    const double period = 1e6 / 59.94, now = (double)t.tv_sec * 1e6 + (double)t.tv_nsec / 1e3;
    usleep((useconds_t)(ceil(now / period) * period - now));
    return 0;
}

int screen_timing(int *h, int *v) { *h = 3465; *v = 1144; return panel ? 0 : -1; }
int screen_stop(int h, int v) { (void)h; (void)v; return panel ? 0 : -1; }
int screen_start(void) { return panel ? 0 : -1; }
int screen_back(void) { return 0; }
void screen_stats(screen_stats_t *s) { *s = st; }

void screen_close(void)
{
    if (&shramko_tap_ns && shramko_tap_n)
        printf("tap: %.2f us a field in the decoder (%llu fields)\n", (double)shramko_tap_ns / 1e3 / (double)shramko_tap_n, shramko_tap_n);
}

/* What the scaler was given. A test puts a call of the first where view.c copies lines for it, and of the second at the end of
 * the field: a line `number hash` of $SHRAMKO_FIELDS. A copy of our own, because the scaler works on its field while it
 * grows: by the end field_calm() has changed the lines in it. */
static uint8_t given[288][640];
void shramko_given(int line, const uint8_t *y, size_t bytes);
void shramko_given(int line, const uint8_t *y, size_t bytes) { memcpy(given[line], y, bytes); }
void shramko_whole(unsigned number, const uint8_t *now, int h);
void shramko_whole(unsigned number, const uint8_t *now, int h)
{
    static FILE *f;
    const uint8_t *y = getenv("SHRAMKO_FIELDS_NOW") ? now : given[0];
    unsigned long long k = 14695981039346656037ull;
    if (!f && !(f = fopen(getenv("SHRAMKO_FIELDS"), "w"))) return;
    for (int i = 0; i < h * 640; i++) k = (k ^ y[i]) * 1099511628211ull;
    fprintf(f, "%u %016llx\n", number, k);
    fflush(f);
}

int radio_load(const char *hook, const volatile int *stop) { (void)hook; (void)stop; return -1; }
int radio_stock(int wait) { (void)wait; return -1; }
int radio_hold(void) { return -1; }
int gfsk_quiet(void) { return -1; }
void gfsk_back(void) {}
