// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_menu.h: the channel menu while a search runs. Included in channels.c, whose types and helpers it uses.
 *
 * A search takes about 13 s. Upstream shows the Search tab for that time and drops every key but BACK, which reads as
 * a dead menu. Here the joystick goes on working: from tab to tab, over the channel grid and over the last results.
 * OK does nothing yet, because the radio is busy, and says so. When the search ends, who moved stays where they are,
 * on the same channel; who did not sees what upstream shows. */
#ifndef SHRAMKO_MENU_H
#define SHRAMKO_MENU_H
#include "shramko_config.h"
#ifdef SHRAMKO_MENU

static const char SHRAMKO_BUSY[] = "Searching: OK works when it ends";
static struct { int moved, tab, focus, band, ch, more; } g_shramko_menu;    /* where the user was at the last key */

static void shramko_menu_grid(view_t *v, int k)
{
    if (v->mat_row == -1) {                     /* the bar above the channels */
        if (k == TG_UI_DOWN) { v->mat_row = 0; matrix_snap_tunable(v->page, &v->mat_row, &v->mat_col); }
        else if (k == TG_UI_LEFT) { if (v->mat_top > 0) v->mat_top = 0; else v->focus = 0; }
        else if (k == TG_UI_RIGHT) { if (v->mat_top == 0) v->mat_top = 1; else v->page ^= 1; }
        else if (k == TG_UI_OK && v->mat_top == 1) v->page ^= 1; /* OK on the bands: only another page of the list */
        return;
    }
    const int step = k == TG_UI_LEFT ? -1 : 1;
    if (k == TG_UI_UP) {
        if (v->mat_row == 0) { v->mat_row = -1; v->mat_top = v->mat_col >= 5; }
        else { v->mat_row--; matrix_snap_tunable(v->page, &v->mat_row, &v->mat_col); }
    } else if (k == TG_UI_DOWN) {
        if (v->mat_row < 4) { v->mat_row++; matrix_snap_tunable(v->page, &v->mat_row, &v->mat_col); }
    } else if (k == TG_UI_LEFT || k == TG_UI_RIGHT) {
        int col = v->mat_col + step;
        while (col >= 0 && col < 8 && !analog_tunable(PAGE_BANDS[v->page][v->mat_row], col)) col += step;
        if (col >= 0 && col < 8) v->mat_col = col;
        else if (k == TG_UI_LEFT) v->focus = 0;
    }
}

/* One key during the search. 1: draw again. */
static int shramko_menu_key(view_t *v, const list_t *l, int k)
{
    const int rows = l->n + (l->more ? 1 : 0);
    if (k != TG_UI_UP && k != TG_UI_DOWN && k != TG_UI_LEFT && k != TG_UI_RIGHT && k != TG_UI_OK) return 0;
    if (!v->focus) {
        if (k == TG_UI_UP) v->tab = (v->tab + NTABS - 1) % NTABS;
        else if (k == TG_UI_DOWN) v->tab = (v->tab + 1) % NTABS;
        else if (k != TG_UI_LEFT && (v->tab != TAB_DETECTED || rows)) v->focus = 1;
    } else if (v->tab == TAB_MATRIX) shramko_menu_grid(v, k);
    else if (k == TG_UI_LEFT) v->focus = 0;
    else if (v->tab == TAB_DETECTED && rows) {
        if (k == TG_UI_UP) v->det_sel = (v->det_sel + rows - 1) % rows;
        else if (k == TG_UI_DOWN) v->det_sel = (v->det_sel + 1) % rows;
    }
    const int on_row = v->tab == TAB_DETECTED && v->det_sel >= 0 && v->det_sel < l->n;
    g_shramko_menu.moved = 1;
    g_shramko_menu.tab = v->tab;
    g_shramko_menu.focus = v->focus;
    g_shramko_menu.band = on_row ? l->row[v->det_sel].band : -1;
    g_shramko_menu.ch = on_row ? l->row[v->det_sel].ch : -1;
    /* a choice only with channels above it: alone in the list (nothing found last time) the cursor has no other place */
    g_shramko_menu.more = v->tab == TAB_DETECTED && l->n && l->more && v->det_sel == l->n;
    /* the Search tab shows the search itself; elsewhere the head of the page has to */
    v->note = v->tab == TAB_SEARCH && k != TG_UI_OK ? NULL : SHRAMKO_BUSY;
    v->failed = 0;
    return 1;
}

/* After the search, once: l is the new list */
static void shramko_menu_back(view_t *v, const list_t *l)
{
    if (!g_shramko_menu.moved) return;
    const int rows = l->n + (l->more ? 1 : 0);
    g_shramko_menu.moved = 0;
    if (v->note == SHRAMKO_BUSY) v->note = NULL;
    v->focus = 1;
    if (g_shramko_menu.tab == TAB_SEARCH || (g_shramko_menu.tab == TAB_DETECTED && !rows)) return;     /* as upstream leaves it */
    v->tab = g_shramko_menu.tab;
    v->focus = g_shramko_menu.focus;
    if (v->tab != TAB_DETECTED) return;
    v->det_sel = g_shramko_menu.more && l->more ? l->n : 0;
    for (int i = 0; i < l->n; i++) if (l->row[i].band == g_shramko_menu.band && l->row[i].ch == g_shramko_menu.ch) v->det_sel = i;
}

#define SHRAMKO_MENU_KEYS(ui, c, sc, l, v, k) if (shramko_menu_key(v, l, k)) draw(ui, c, sc, l, v)
#define SHRAMKO_MENU_BACK(v, l) shramko_menu_back(v, l)
#else
#define SHRAMKO_MENU_KEYS(ui, c, sc, l, v, k)
#define SHRAMKO_MENU_BACK(v, l)
#endif
#endif
