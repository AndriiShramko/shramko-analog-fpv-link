// SPDX-License-Identifier: AGPL-3.0-or-later
/* menu_test.c: the channel menu (channels.c) with a screen that only notes what it is told, and keys from a script.
 *
 *   TG_ROOT=DIR menu_test KEYS [--entry-search]
 *
 * KEYS, one letter each: u d l r o b the joystick, OK and BACK; . nothing for a while; F the search ends (DIR/new.txt
 * becomes the results). Printed: a line for every key with the page the user saw after it. The commands to the radio
 * are in DIR/analog.cmd. */
#define main channels_main
#include "../channels.c"
#undef main
#include <stdarg.h>

static const char *g_keys, *g_dir;
static char g_seen[400];
static int g_n;

static void path_of(char *out, size_t n, const char *name) { snprintf(out, n, "%s/%s", g_dir, name); }

tg_ui *tg_ui_open_popup(const char *app) { (void)app; return (tg_ui *)&g_n; }
void tg_ui_close(tg_ui *ui) { (void)ui; }
int tg_ui_present(tg_ui *ui) { (void)ui; return 0; }
void tg_ui_rect(tg_ui *ui, int x, int y, int w, int h, int r, uint32_t c) { (void)ui; (void)x; (void)y; (void)w; (void)h; (void)r; (void)c; }
void tg_ui_outline(tg_ui *ui, int x, int y, int w, int h, int r, int t, uint32_t c) { (void)ui; (void)x; (void)y; (void)w; (void)h; (void)r; (void)t; (void)c; }
int tg_ui_text(tg_ui *ui, int f, int x, int y, const char *s, uint32_t c) { (void)ui; (void)f; (void)x; (void)y; (void)c; return (int)strlen(s) * 10; }
int tg_ui_text_width(tg_ui *ui, int f, const char *s) { (void)ui; (void)f; return (int)strlen(s) * 10; }

void tg_ui_pane(tg_ui *ui, const tg_ui_screen *s)
{
    (void)ui;
    const char *row = s->tab == TAB_DETECTED && s->sel >= 0 && s->sel < s->n ? s->items[s->sel].label : "-";
    snprintf(g_seen, sizeof g_seen, "%s %s row=%s note=%s", s->tabs[s->tab].label, s->focus ? "content" : "rail", row, s->head.note ? s->head.note : "-");
}

int tg_ui_key(tg_ui *ui, int timeout_ms)
{
    static const char LETTER[] = "udlrob";
    static const int KEY[] = { TG_UI_UP, TG_UI_DOWN, TG_UI_LEFT, TG_UI_RIGHT, TG_UI_OK, TG_UI_BACK };
    (void)ui;
    if (g_n) printf("%c %s | %s\n", g_keys[g_n - 1], timeout_ms < 0 ? "after " : "search", g_seen);
    const char k = g_keys[g_n];
    if (!k) return TG_UI_EXIT;
    g_n++;
    if (k == 'F') {
        char from[512], to[512];
        path_of(from, sizeof from, "new.txt");
        path_of(to, sizeof to, "scan-results.txt");
        rename(from, to);
        return TG_UI_NONE;
    }
    const char *p = strchr(LETTER, k);
    return p ? KEY[p - LETTER] : TG_UI_NONE;
}

char *tgc_path(char *out, size_t n, const char *path) { (void)path; snprintf(out, n, "%s", g_dir); return out; }
char *tgc_join(char *out, size_t n, const char *a, const char *b) { snprintf(out, n, "%s/%s", a, b); return out; }
int tgc_mkdirs(const char *path, mode_t mode) { (void)path; (void)mode; return 0; }
long tgc_read(const char *path, char *buf, size_t n)
{
    FILE *f = fopen(path, "r");
    if (!f) return -1;
    const size_t got = fread(buf, 1, n - 1, f);
    buf[got] = 0;
    fclose(f);
    return (long)got;
}
int tgc_write_atomic(const char *path, const void *data, size_t len, mode_t mode)
{
    (void)mode;
    FILE *f = fopen(path, "w");
    if (!f) return -1;
    const int ok = fwrite(data, 1, len, f) == len;
    return fclose(f) == 0 && ok ? 0 : -1;
}
int64_t tgc_mono_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000; }
void tgc_sleep_ms(int ms) { usleep((useconds_t)ms * 1000); }
void tgc_log(char level, const char *comp, const char *fmt, ...) { (void)level; (void)comp; (void)fmt; }
int tgc_cfg_get(const char *mod, const char *key, char *out, size_t n) { (void)mod; (void)key; (void)out; (void)n; return -1; }

int main(int argc, char **argv)
{
    g_dir = getenv("TG_ROOT");
    if (!g_dir || argc < 2) return 2;
    g_keys = argv[1];
    char *rest[] = { argv[0], argc > 2 ? argv[2] : NULL, NULL };
    return channels_main(argc > 2 ? 2 : 1, rest);
}
