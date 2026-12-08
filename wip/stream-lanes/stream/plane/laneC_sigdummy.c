/* SPDX-License-Identifier: AGPL-3.0-or-later
 * laneC_sigdummy: stand-in for sdr_plane_out in the RUNBOOK step 5 kill test (no HAL, no display, no files).
 * Same signal pattern as sdr_plane_out: SIGINT/SIGTERM/SIGHUP set a flag, the main loop leaves, logs
 * "signal N: stopping", a cleanup marker and "exit 0". Static aarch64-linux-musl, run only by test_kill_runbook.sh. */
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static volatile int stop;
static struct timespec t0;

static void lg(const char *fmt, ...) {
    char b[256];
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    long long us = (t.tv_sec - t0.tv_sec) * 1000000LL + (t.tv_nsec - t0.tv_nsec) / 1000;
    int n = snprintf(b, sizeof b, "[%5lld.%03lld] ", us / 1000000, us / 1000 % 1000);
    va_list ap;
    va_start(ap, fmt);
    n += vsnprintf(b + n, sizeof b - (size_t)n - 1, fmt, ap);
    va_end(ap);
    if (n > (int)sizeof b - 2) n = (int)sizeof b - 2;
    b[n++] = '\n';
    (void)!write(2, b, (size_t)n);
}

static void on_stop(int sig) { stop = sig; }

int main(int argc, char **argv) {
    int seconds = 60;
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "--seconds") && i + 1 < argc) seconds = atoi(argv[++i]);
    clock_gettime(CLOCK_MONOTONIC, &t0);
    signal(SIGINT, on_stop); signal(SIGTERM, on_stop); signal(SIGHUP, on_stop); signal(SIGPIPE, SIG_IGN);
    alarm((unsigned)seconds + 5);
    lg("laneC_sigdummy: pid %d, running %d s", (int)getpid(), seconds);
    struct timespec d = { 0, 2000000 };
    for (long i = 0; !stop && i < seconds * 500L; i++) nanosleep(&d, 0);
    if (stop) lg("signal %d: stopping", stop);
    else lg("watchdog: %d s reached", seconds);
    alarm(0);
    lg("hal display_release_plane(#0, plane 4) -> 0 (dummy: no HAL)");
    lg("exit 0");
    return 0;
}
