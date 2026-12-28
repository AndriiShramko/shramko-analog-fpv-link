// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_record.h: a recording of ours that DJI's recorder did not want to stop when analog was left. Included in
 * record.c, whose state and helpers it uses.
 *
 * Upstream asks once. Refused, the recording runs on into O4 until the person notices. Here it is asked again, every
 * round of the worker (250 ms) for 5 s.
 *
 * It must never stop a recording the person started in O4 themselves. Such a one can only begin after ours has ended:
 *  - a round that does not see the recorder running ends the asking for good. DJI's source goes back to O4 only in a round
 *    that sees it idle (source_step), and that is later in the same round;
 *  - every press, and DJI's own start with the motors, comes through record_press() first and ends the asking too. So a
 *    press that ends our recording, and the next one that starts theirs, are both safe even between two rounds.
 * Also when the asking ends without a stop: rather a recording too long than one of theirs cut off. */
#ifndef SHRAMKO_RECORD_H
#define SHRAMKO_RECORD_H
#include "shramko_config.h"
#ifdef SHRAMKO_RECORD

#define SHRAMKO_STOP_ROUNDS 20
static int g_shramko_stop;              /* atomic: rounds left in which it is asked again, + 1 in the round of the refusal */

static void shramko_stop_again(int analog)
{
    int left = F_GET(g_shramko_stop);
    if (!left) return;
    int next = left - 1, r = 1;
    if (analog || !record_runs()) next = 0;
    else if (left <= SHRAMKO_STOP_ROUNDS) {
        if (F_GET(g_shramko_stop) != left) return;          /* a press came since */
        r = R.stop(R.get());
        if (r == 0) { F_SET(F.t1, now_ns(CLOCK_MONOTONIC)); next = 0; }
    }
    /* a press that came meanwhile has ended it: that stays */
    if (!__atomic_compare_exchange_n(&g_shramko_stop, &left, next, 0, __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) return;
    if (r == 0) TG_LOG(H, TG_INFO, "recording: stopped with analog after all, asked %d times more", SHRAMKO_STOP_ROUNDS + 1 - left);
    else if (left == 1 && !analog && record_runs()) TG_LOG(H, TG_WARN, "recording: DJI's recorder does not stop, it runs on");
}

#define SHRAMKO_STOP_PRESS() F_SET(g_shramko_stop, 0)
#define SHRAMKO_STOP_ANSWER(r) F_SET(g_shramko_stop, (r) ? SHRAMKO_STOP_ROUNDS + 1 : 0)
#define SHRAMKO_STOP_AGAIN(analog) shramko_stop_again(analog)
#else
#define SHRAMKO_STOP_PRESS()
#define SHRAMKO_STOP_ANSWER(r)
#define SHRAMKO_STOP_AGAIN(analog)
#endif
#endif
