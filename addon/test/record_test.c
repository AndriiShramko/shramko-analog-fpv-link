// SPDX-License-Identifier: AGPL-3.0-or-later
/* record_test.c: leaving analog while DJI's recorder refuses to stop. record.c with a stand-in recorder.
 *   record_test          all cases; exit code 0 if all are right
 *   record_test asked    how often a recorder that refuses three times is asked to stop */
#include "../record.c"
#include <stdarg.h>

static int state_now, refuse, stops, analog_ui, lines, warns, fails;
static char last[200];
#define CHECK(c, what) do { if (!(c)) { fails++; printf("FAIL %s (%s; stops %d, state %d, lines %d)\n", what, #c, stops, state_now, lines); } } while (0)

int capture_full(int on) { (void)on; return CAPTURE_OK; }
int stock_ui_analog(void) { return analog_ui; }
int stock_ui_post(void (*fn)(void *), void *arg) { fn(arg); return 0; }          /* upstream's record.c uses it from c9d6d80 on */
static void *get(void) { static char rm[64]; return rm; }
static int start(void *rm) { (void)rm; state_now = RECORDING; return 0; }
static int stop(void *rm) { (void)rm; stops++; if (refuse) { refuse--; return -1; } state_now = STOPPING; return 0; }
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
static void leaves(int n)
{
    static const tg_host host = { .mod_id = "analog", .log = note };
    H = &host;
    R.get = get; R.start = start; R.stop = stop; R.state = now;
    state_now = IDLE; refuse = 0; analog_ui = 1;
    record_step(0, NULL);                       /* whatever an earlier case left behind */
    record_step(1, NULL);
    record_press(BY_QUICK_BAR, 0);
    record_step(1, NULL);
    CHECK(state_now == RECORDING && F_GET(g_ours), "a recording of ours runs");
    stops = lines = warns = 0; refuse = n; analog_ui = 0;
    F_SET(F.t1, 0);
    record_step(0, NULL);
}

static void rounds(int n) { for (int i = 0; i < n; i++) record_step(0, NULL); }

int main(int argc, char **argv)
{
    leaves(3);
    rounds(10);
    if (argc > 1) { printf("%d\n", stops); return 0; }
    CHECK(stops == 4 && state_now == STOPPING && F_GET(F.t1), "refused three times: stopped at the fourth, its end is noted for the frame times");
    CHECK(lines == 2 && !warns && strstr(last, "after all, asked 3 times more"), "with one line more");

    leaves(0);
    rounds(10);
    CHECK(stops == 1 && lines == 1, "not refused: asked once, as upstream does");

    leaves(1000);
    rounds(100);
    CHECK(stops == 21 && lines == 2 && warns == 1 && strstr(last, "runs on"), "refused for ever: 20 times more, one line, then left alone");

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
    printf("%s: %d failures\n", fails ? "FAILED" : "ok", fails);
    return fails != 0;
}
