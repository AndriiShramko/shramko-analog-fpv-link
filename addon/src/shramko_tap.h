// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_tap.h: the receiver's side of the tap (shramko_tap.c), for view.c. Readers use shramko_tap_shm.h alone. */
#ifndef SHRAMKO_TAP_H
#define SHRAMKO_TAP_H
#include "picture.h"
#include "shramko_tap_shm.h"

_Static_assert(FIELD_W == SHRAMKO_TAP_WIDTH && FIELD_H == SHRAMKO_TAP_HEIGHT, "the decoder's field has another size: a new SHRAMKO_TAP_VERSION");
_Static_assert(sizeof ((scaler_t *)0)->text == SHRAMKO_TAP_HEIGHT * SHRAMKO_TAP_COLS, "the text blocks have another shape: a new SHRAMKO_TAP_VERSION");

/* The thread that waits for readers. Call it at normal priority. */
void shramko_tap_start(void);
/* The decoder's thread: a field of out_h lines begins; slot: the scaler's place for it, -1: the scaler does not get it */
void shramko_tap_begin(unsigned field, int out_h, int lower, int slot);
/* `lines` lines from the top are decoded. sent: when the last one was on the air (us) */
void shramko_tap_lines(const uint8_t *out_y, int lines, double sent);
void shramko_tap_end(const uint8_t *out_y, uint64_t t_us, double sent, int clear);
/* The scaler's thread, after the slot's field ended */
void shramko_tap_text(int shown, unsigned slot, const uint8_t *text, int h, int width);
/* The pacing thread */
void shramko_tap_vsync(double t_us);

#define SHRAMKO_TAP_START() shramko_tap_start()
#define SHRAMKO_TAP_BEGIN(field, out_h, lower, slot) shramko_tap_begin(field, out_h, lower, slot)
#define SHRAMKO_TAP_LINES(out_y, lines, sent) shramko_tap_lines((out_y)[0], lines, sent)
#define SHRAMKO_TAP_END(out_y, t_us, sent, clear) shramko_tap_end((out_y)[0], t_us, sent, clear)
#define SHRAMKO_TAP_TEXT(shown, slot, text, h, width) shramko_tap_text(shown, slot, (text)[0], h, width)
#define SHRAMKO_TAP_VSYNC(t) shramko_tap_vsync(t)
#endif
