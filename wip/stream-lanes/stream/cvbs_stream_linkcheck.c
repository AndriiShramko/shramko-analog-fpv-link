/* cvbs_stream_linkcheck.c -- freestanding link check: cvbs_stream.c must need no libc symbol.
 * SPDX-License-Identifier: AGPL-3.0-or-later */
#include "cvbs_stream.h"
static cvbs_stream_t st;
static void cb(void *c, int r, int f, const uint8_t *l, uint64_t s, uint32_t fl) { (void)c; (void)r; (void)f; (void)l; (void)s; (void)fl; }
void cvs_link_check(void)
{
    static int8_t buf[15360];
    cvbs_stream_stats_t s;
    cvbs_stream_init(&st, 15360000u, cb, 0);
    cvbs_stream_feed(&st, buf, sizeof buf, 0);
    cvbs_stream_lane_switch(&st);
    cvbs_stream_get_stats(&st, &s);
    for (;;) { }
}
