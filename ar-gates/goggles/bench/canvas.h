/*
 * canvas.h - see canvas.c. A canvas of 1920 x 1080 as WhoopGates has it, and behind its tiles which parts of each row are lit.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#ifndef FAR_CANVAS_H
#define FAR_CANVAS_H
#include "far.h"

enum { CANVAS_TILES = WG_TILES(FAR_CW) * WG_TILES(FAR_CH) };
_Static_assert(CANVAS_TILES % 2 == 0, "the parts lie behind the tiles");
static inline far_lit *canvas_lit(const wg_canvas *c) { return (far_lit *)(void *)(c->tiles + CANVAS_TILES); }
wg_canvas canvas_new(void);
void canvas_wipe(const wg_canvas *c);
void canvas_tube(const wg_canvas *c, const wg_bead *bead, int n, int closed, uint32_t rgb);
void canvas_mask(const wg_canvas *c, const uint8_t *text);
void canvas_dim(const wg_canvas *c, double level);
void canvas_copy(uint8_t *to, size_t stride, far_lit *had, const wg_canvas *c);
#endif
