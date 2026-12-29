// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_tap.h: the receiver's side of the tap (shramko_tap.c), for view.c. Readers use far_tap.h alone. */
#ifndef SHRAMKO_TAP_H
#define SHRAMKO_TAP_H
#include "picture.h"

#define SHRAMKO_TAP_WIDTH 640
#define SHRAMKO_TAP_LINES 288
_Static_assert(FIELD_W == SHRAMKO_TAP_WIDTH && FIELD_H == SHRAMKO_TAP_LINES, "shramko: the decoder's field has another size than far_tap.h says");

/* The thread that waits for a reader. Call it at normal priority. */
void shramko_tap_start(void);
/* The decoder's thread: a field begins; how many lines it will have, and whether they lie half a line lower */
void shramko_tap_begin(int out_h, int lower);
/* The same thread: it is complete. out_y: its lines from the top; t_us: when its last samples came, CLOCK_MONOTONIC */
void shramko_tap_field(const uint8_t *out_y, uint32_t number, uint64_t t_us, int clear);

#define SHRAMKO_TAP_START() shramko_tap_start()
#define SHRAMKO_TAP_BEGIN(out_h, lower) shramko_tap_begin(out_h, lower)
#define SHRAMKO_TAP_FIELD(out_y, number, t_us, clear) shramko_tap_field((out_y)[0], number, t_us, clear)
#endif
