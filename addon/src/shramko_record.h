// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_record.h: a recording of ours that DJI's recorder did not want to stop when analog was left. Included in
 * record.c, whose state and helpers it uses.
 *
 * Upstream asks once (it tries a refused stop again only while analog is on: ask_done() in record.c). Refused, the
 * recording runs on into O4 until the person notices. Here it is asked again, once in
 * every round of the worker (250 ms), and no call begins later than 5 s after the first.
 *
 * It is not to stop a recording the person started in O4 themselves. Such a one can only begin after ours has ended:
 *  - a round that does not see the recorder running ends the asking for good. DJI's source goes back to O4 only in a round
 *    that sees it idle (source_step), and that is later in the same round;
 *  - a press, and DJI's own start with the motors, comes through record_press() first and ends the asking too. The asking is
 *    armed before the first call, and a refusal does not arm it again, so a press during a call counts as well.
 * What this does not cover: a call to the recorder that is under way at the moment of the press. DJI's code decides then what
 * it stops, as it does with upstream's one call. And that no recording starts past record_press() is read from the code, it
 * was not tried on goggles.
 * Also when the asking ends without a stop: rather a recording too long than one of theirs cut off. */
#ifndef SHRAMKO_RECORD_H
#define SHRAMKO_RECORD_H
#include "shramko_config.h"
#ifdef SHRAMKO_RECORD

#define SHRAMKO_STOP_NS 5000000000LL
static int64_t g_shramko_stop;          /* atomic: until when it is asked again, 0: it is not. Any thread may set 0, only the ask below more */
static int g_shramko_asked;             /* the worker's own: rounds since, the one of the first call counts too */

static void shramko_stop_ask(void)
{
    g_shramko_asked = 0;
    F_SET(g_shramko_stop, now_ns(CLOCK_MONOTONIC) + SHRAMKO_STOP_NS);
}

static void shramko_stop_again(int analog)
{
    const int64_t until = F_GET(g_shramko_stop);
    if (!until) return;
    if (analog || !record_runs()) { F_SET(g_shramko_stop, 0); return; }
    if (!g_shramko_asked++) return;     /* it has refused in this very round */
    if (now_ns(CLOCK_MONOTONIC) > until) {
        F_SET(g_shramko_stop, 0);
        TG_LOG(H, TG_WARN, "recording: DJI's recorder does not stop, it runs on");
        return;
    }
    if (!F_GET(g_shramko_stop) || R.stop(R.get()) != 0) return;     /* a press since, or refused again */
    F_SET(F.t1, now_ns(CLOCK_MONOTONIC));
    F_SET(g_shramko_stop, 0);
    TG_LOG(H, TG_INFO, "recording: stopped with analog after all, asked %d times more", g_shramko_asked - 1);
}

#define SHRAMKO_STOP_PRESS() F_SET(g_shramko_stop, 0)
#define SHRAMKO_STOP_ASK() shramko_stop_ask()
#define SHRAMKO_STOP_ANSWER(r) do { if (!(r)) F_SET(g_shramko_stop, 0); } while (0)
#define SHRAMKO_STOP_AGAIN(analog) shramko_stop_again(analog)
#else
#define SHRAMKO_STOP_PRESS()
#define SHRAMKO_STOP_ASK()
#define SHRAMKO_STOP_ANSWER(r)
#define SHRAMKO_STOP_AGAIN(analog)
#endif
#endif
