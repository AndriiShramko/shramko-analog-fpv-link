// SPDX-License-Identifier: AGPL-3.0-or-later
/* record_test.c: leaving analog while DJI's recorder refuses to stop. record.c with a stand-in recorder.
 *   record_test          all cases; exit code 0 if all are right
 *   record_test asked    how often a recorder that refuses three times is asked to stop
 *   record_test press    only: the person presses twice in O4 while the first stop is still under way */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <stdint.h>
#include <time.h>
static int64_t ns_now = 1000000000;     /* the test's own clock: a round is 250 ms, a call takes what the case says */
static int test_clock(clockid_t c, struct timespec *t) { (void)c; t->tv_sec = ns_now / 1000000000; t->tv_nsec = ns_now % 1000000000; return 0; }
#define clock_gettime(c, t) test_clock(c, t)
#include "../record.c"
#include <stdarg.h>

static int state_now, refuse, stops, analog_ui, lines, warns, fails, takes_ms, presses, theirs, theirs_stopped;
static int64_t last_call;
static char last[200];
#define CHECK(c, what) do { if (!(c)) { fails++; printf("FAIL %s (%s; stops %d, state %d, lines %d)\n", what, #c, stops, state_now, lines); } } while (0)

int capture_full(int on) { (void)on; return CAPTURE_OK; }
int stock_ui_analog(void) { return analog_ui; }
int stock_ui_post(void (*fn)(void *), void *arg) { fn(arg); return 0; }          /* upstream's record.c uses it from c9d6d80 on */
static void *get(void) { static char rm[64]; return rm; }
static int start(void *rm) { (void)rm; state_now = RECORDING; return 0; }
/* DJI's own button in O4: it stops what runs, or starts one of theirs */
static void dji_press(void)
{
    if (record_press(BY_TOOL_BAR, 0)) return;
    theirs = state_now != RECORDING;
    state_now = theirs ? RECORDING : IDLE;
}
static int stop(void *rm)
{
    (void)rm;
    stops++;
    last_call = ns_now;
    ns_now += takes_ms * 1000000LL;
    if (theirs) { theirs_stopped++; state_now = STOPPING; return 0; }
    for (; presses; presses--) dji_press();
    if (refuse) { refuse--; return -1; }
    state_now = STOPPING;
    return 0;
}
static int now(void *rm) { (void)rm; return state_now; }
static void note(char level, const char *who, const char *f, ...)
{
    va_list a;
    (void)who;
    va_start(a, f);
    vsnprintf(last, sizeof last, f, a);
    va_end(a);
    lines++;
    warns += level == TG_WARN;
}

/* The person records in analog, then leaves it; the recorder refuses n times */
static void goes(int n)
{
    static const tg_host host = { .mod_id = "analog", .log = note };
    H = &host;
    R.get = get; R.start = start; R.stop = stop; R.state = now;
    state_now = IDLE; refuse = takes_ms = presses = theirs = theirs_stopped = 0; analog_ui = 1;
    ns_now += 60000000000LL;
    record_step(0, NULL);                       /* whatever an earlier case left behind */
    record_step(1, NULL);
    record_press(BY_QUICK_BAR, 0);
    record_step(1, NULL);
    CHECK(state_now == RECORDING && F_GET(g_ours), "a recording of ours runs");
    stops = lines = warns = 0; refuse = n; analog_ui = 0;
    F_SET(F.t1, 0);
}

static void leaves(int n) { goes(n); record_step(0, NULL); }

static void rounds(int n) { for (int i = 0; i < n; i++) { ns_now += 250000000; record_step(0, NULL); } }

/* The same, but nobody pressed: upstream's Auto REC began the recording when the picture locked (since v0.10.0) */
static void leaves_by_itself(int n)
{
    static const char picture[] = "state=viewing\nlink=1\nvideo=1\n";
    leaves(0);
    state_now = IDLE; rounds(1);
    analog_ui = 1;
    record_auto(0, NULL);
    record_auto(1, picture);
    record_step(1, picture);
    CHECK(state_now == RECORDING && F_GET(g_ours), "Auto REC began a recording of ours");
    stops = lines = warns = 0; refuse = n; analog_ui = 0;
    record_auto(0, NULL);
    record_step(0, NULL);
}

static void presses_during_the_call(void)
{
    goes(1000);                                 /* the first call: ours ends, theirs begins, then the refusal comes back */
    presses = 2;
    record_step(0, NULL);
    CHECK(theirs && state_now == RECORDING && stops == 1, "their recording began during the first call");
    rounds(30);
    CHECK(!theirs_stopped && state_now == RECORDING && stops == 1, "their recording is stopped after presses during the first call");

    leaves(1000);                               /* the same during a later call */
    rounds(2);
    presses = 2;
    rounds(1);
    CHECK(theirs && stops == 4, "their recording began during a later call");
    rounds(30);
    CHECK(!theirs_stopped && state_now == RECORDING && stops == 4, "their recording is stopped after presses during a later call");

    goes(1000);                                 /* one press only: it says what is to happen with the recorder, no more asking */
    presses = 1;
    record_step(0, NULL);
    state_now = RECORDING;
    rounds(30);
    CHECK(stops == 1, "asked again although somebody pressed during the call");
}

int main(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "press")) {
        presses_during_the_call();
        printf("%s: %d failures\n", fails ? "FAILED" : "ok", fails);
        return fails != 0;
    }
    leaves(3);
    rounds(10);
    if (argc > 1) { printf("%d\n", stops); return 0; }
    CHECK(stops == 4 && state_now == STOPPING && F_GET(F.t1), "refused three times: stopped at the fourth, its end is noted for the frame times");
    CHECK(lines == 2 && !warns && strstr(last, "after all, asked 3 times more"), "with one line more");

    leaves_by_itself(3);
    rounds(10);
    CHECK(stops == 4 && state_now == STOPPING, "one that began by itself is asked again too");

    leaves(0);
    rounds(10);
    CHECK(stops == 1 && lines == 1, "not refused: asked once, as upstream does");

    leaves(1000);
    int64_t began = ns_now;
    rounds(100);
    CHECK(stops == 21 && lines == 2 && warns == 1 && strstr(last, "runs on"), "refused for ever: for 5 s, one line, then left alone");
    CHECK(last_call - began == 5000000000LL, "the last call 5 s after the first");

    goes(1000);                                 /* a recorder that takes a second for each refusal: the clock counts, not the rounds */
    takes_ms = 1000;
    began = ns_now;
    record_step(0, NULL);
    rounds(100);
    CHECK(stops == 5 && last_call - began == 5000000000LL && warns == 1, "slow calls do not make it longer");

    goes(1000);                                 /* one call that takes longer than all of it */
    takes_ms = 7000;
    record_step(0, NULL);
    rounds(20);
    CHECK(stops == 1 && warns == 1, "after 5 s in one call none follows");

    leaves(1000);                               /* ours ends, a round sees it, the person starts one in O4 */
    rounds(2);
    state_now = IDLE; rounds(1);
    stops = refuse = 0;
    state_now = RECORDING; rounds(30);
    CHECK(!stops && state_now == RECORDING, "their recording after ours ended goes on");

    leaves(1000);                               /* the same between two rounds: two presses, DJI does what they say */
    rounds(2);
    CHECK(record_press(BY_TOOL_BAR, 0) == 0 && record_press(BY_TOOL_BAR, 0) == 0, "presses in O4 are DJI's");
    stops = refuse = 0;
    rounds(30);
    CHECK(!stops && state_now == RECORDING, "their recording goes on, although no round saw ours end");

    leaves(1000);                               /* ours ends by itself, DJI starts one with the motors */
    rounds(2);
    record_press(BY_MOTOR_UP, 0);
    stops = refuse = 0;
    rounds(30);
    CHECK(!stops && state_now == RECORDING, "a recording that starts with the motors goes on");

    leaves(1000);                               /* back to analog, the recording still runs: the person's to stop */
    analog_ui = 1;
    record_step(1, NULL);
    stops = refuse = 0;
    for (int i = 0; i < 30; i++) record_step(1, NULL);
    CHECK(!stops, "back in analog nothing is stopped");

    state_now = IDLE; rounds(2);                /* one of theirs, from the start */
    analog_ui = 0; stops = 0; state_now = RECORDING; rounds(30);
    CHECK(!stops, "a recording that never was ours goes on");

    presses_during_the_call();
    printf("%s: %d failures\n", fails ? "FAILED" : "ok", fails);
    return fails != 0;
}
