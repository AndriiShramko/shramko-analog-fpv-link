// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_addon.h: what the add-on's lines in view.c and screen.c stand for (addon/seams.json of
 * shramko-analog-fpv-link). A feature that is not in shramko_config.h leaves nothing behind. */
#ifndef SHRAMKO_ADDON_H
#define SHRAMKO_ADDON_H
#include "shramko_config.h"

/* ---- standalone: analog_view without tinkerglass on the goggles ---- */
#ifdef SHRAMKO_STANDALONE
#include <stdio.h>
#include <string.h>
#ifndef SHRAMKO_VERSION_TEXT
#define SHRAMKO_VERSION_TEXT "analog_view: " SHRAMKO_BASE " (Copyright (c) 2026 Zuim, AGPL-3.0) + Shramko Analog FPV Link add-on\n" \
    "toolya \xe2\x80\x94 https://toolya.dev | natartos (grom-labs) | OpenDJI (MIT, LAP87) | see NOTICE.tinkerglass"
#endif
/* No tinkerglass UI above us: there is no lease to take and no quick bar. The launcher holds the goggles (its lock),
 * and DJI's liveview gives up the plane when no aircraft is linked. */
#define SHRAMKO_NO_LEASE(r) return r
#define SHRAMKO_VERBS(argc, argv) \
    if (argc == 2 && !strcmp(argv[1], "version")) { puts(SHRAMKO_VERSION_TEXT); return 0; }
#else
#define SHRAMKO_NO_LEASE(r)
#define SHRAMKO_VERBS(argc, argv)
#endif

/* ---- tap: the decoded picture for another program ---- */
#ifdef SHRAMKO_TAP
#include "shramko_tap.h"
#else
#define SHRAMKO_TAP_START()
#define SHRAMKO_TAP_BEGIN(field, out_h, lower, slot)
#define SHRAMKO_TAP_LINES(out_y, lines, sent)
#define SHRAMKO_TAP_END(out_y, t_us, sent, clear)
#define SHRAMKO_TAP_TEXT(shown, slot, text, h, width)
#define SHRAMKO_TAP_VSYNC(t)
#endif
#endif
