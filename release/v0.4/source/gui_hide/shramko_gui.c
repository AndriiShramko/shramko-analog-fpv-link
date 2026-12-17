/* shramko_gui.c - Shramko Analog FPV Link v0.4: hides DJI's GUI plane while the analog picture is shown.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 *
 * Adapted from tinkerglass-org/tinkerglass device/core/display/display.c at f5042f0 (Copyright (c) 2026 Zuim,
 * AGPL-3.0-or-later): the atomic entry detour of duss_hal_display_push_frame, the GUI plane capture and its
 * blending_set (global alpha 0 hides the GUI, per-pixel alpha with gfx0 order 2 / gfx1 order 1 is stock).
 * Only the process that owns a display plane may change its blending (tinkerglass docs/architecture.md; the driver
 * refuses it from analog_view: "fail to set plane blending vop[0] plane[5]", 2026-12-13), so this library is
 * LD_PRELOADed into a dji_glasses that analog_v04.sh starts in place of the stock one for the session; the stock
 * service is started again by the stop path. Nothing is written outside /data/local/tmp/shramko-v04/run.
 *
 * Control: while RUN/gui_hide exists (analog_view creates it when its picture is on the plane, removes it at close),
 * every GUI plane this process pushed to is set to global alpha 0; when the file is gone, stock blending comes back.
 * State goes to RUN/gui_state, one line. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#define RUN "/data/local/tmp/shramko-v04/run"
#define F_HIDE  RUN "/gui_hide"
#define F_STATE RUN "/gui_state"

typedef int (*push_frame_fn)(void *, int, void *);
typedef struct __attribute__((packed)) {
    unsigned char enable, glb_alpha_en, pre_blend, pad0;
    unsigned int glb_alpha_val;
    unsigned char alg, order, pad1[2];
    unsigned int pos;
    int x, y;
} gui_blend_t;
typedef int (*blending_set_fn)(void *disp, signed char plane, void *cfg);

static push_frame_fn g_real_push_frame;
static void *volatile g_handle[8];          /* per plane: the display handle this process pushed GUI frames with */
static volatile int g_active;
static char g_detour[48] = "not installed";

static void state(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void state(const char *fmt, ...) {
    char line[256], tmp[] = F_STATE ".tmp";
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof line - 1, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    if (n > (int)sizeof line - 2) n = (int)sizeof line - 2;
    line[n++] = '\n';
    int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (fd < 0) return;
    (void)!write(fd, line, (size_t)n);
    close(fd);
    rename(tmp, F_STATE);
}

/* ---- atomic entry detour (tinkerglass display.c, proven there on hardware) ----
 * Only the aligned first word of push_frame is replaced by `B <veneer>`, once.
 *   veneer:    LDR X16,[PC,#8]; BR X16; .quad hook
 *   call-orig: <orig insn0>; LDR X16,[PC,#8]; BR X16; .quad target+4 */
static void flush_icache(void *addr, long size) { __builtin___clear_cache((char *)addr, (char *)addr + size); }

#define STUB_RANGE 0x7000000L
static void *try_stub(unsigned long hint, unsigned long near) {
    void *p = mmap((void *)(hint & ~0xFFFUL), 0x1000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED) return NULL;
    long off = (long)((unsigned long)p - near);
    if (off > -STUB_RANGE && off < STUB_RANGE) return p;
    munmap(p, 0x1000);
    return NULL;
}
static void *map_stub_near(unsigned long near) {
    static const long deltas[] = { -0x200000L, 0x200000L, -0x2000000L, 0x2000000L, -0x6000000L, 0x6000000L };
    for (int i = 0; i < 6; i++) { void *p = try_stub(near + (unsigned long)deltas[i], near); if (p) return p; }
    FILE *f = fopen("/proc/self/maps", "re");
    if (!f) return NULL;
    unsigned long hints[16], prev = 0x10000;
    int nh = 0;
    char line[512];
    while (nh < 16 && fgets(line, sizeof line, f)) {
        unsigned long start, end;
        if (sscanf(line, "%lx-%lx", &start, &end) != 2) continue;
        if (start >= prev + 0x3000) {
            unsigned long lo = prev + 0x1000, hi = start - 0x2000;
            unsigned long hint = near < lo ? lo : near > hi ? hi : near;
            long off = (long)(hint - near);
            if (off > -STUB_RANGE && off < STUB_RANGE) hints[nh++] = hint;
        }
        if (end > prev) prev = end;
    }
    fclose(f);
    for (int i = 0; i < nh; i++) { void *p = try_stub(hints[i], near); if (p) return p; }
    return NULL;
}
static push_frame_fn install_detour(void *target, void *hook) {
    unsigned int *t = target, insn0 = t[0];
    void *stub = map_stub_near((unsigned long)target);
    if (!stub) { snprintf(g_detour, sizeof g_detour, "no stub page"); return NULL; }
    unsigned int *s = stub;
    int i = 0;
    push_frame_fn call_orig = (push_frame_fn)(void *)&s[i];
    s[i++] = insn0;
    s[i++] = 0x58000050;                       /* ldr x16,[pc,#8] */
    s[i++] = 0xD61F0200;                       /* br  x16         */
    *(unsigned long *)&s[i] = (unsigned long)target + 4; i += 2;
    unsigned int *veneer = &s[i];
    s[i++] = 0x58000050;
    s[i++] = 0xD61F0200;
    *(unsigned long *)&s[i] = (unsigned long)hook; i += 2;
    mprotect(stub, 0x1000, PROT_READ | PROT_EXEC);
    flush_icache(stub, i * 4);
    long off = (long)((unsigned long)veneer - (unsigned long)target);
    if (off <= -0x8000000L || off >= 0x8000000L) { snprintf(g_detour, sizeof g_detour, "veneer out of range"); munmap(stub, 0x1000); return NULL; }
    unsigned int b = 0x14000000u | ((unsigned int)(off >> 2) & 0x03FFFFFFu);
    unsigned long page = (unsigned long)target & ~0xFFFUL;
    if (mprotect((void *)page, 0x2000, PROT_READ | PROT_WRITE | PROT_EXEC) < 0) {
        snprintf(g_detour, sizeof g_detour, "mprotect: %s", strerror(errno)); return NULL;
    }
    __atomic_store_n(t, b, __ATOMIC_RELEASE);
    flush_icache(target, 4);
    snprintf(g_detour, sizeof g_detour, "detoured");
    return call_orig;
}

/* Exported: LD_PRELOAD interposition catches calls through the PLT, the detour the rest. GUI planes are 5 and 6
 * (gfx0, gfx1); the video plane (4) and the writeback (7) are never touched. */
__attribute__((visibility("default")))
int duss_hal_display_push_frame(void *handle, int plane, void *frame) {
    if ((plane == 5 || plane == 6) && !g_handle[plane]) g_handle[plane] = handle;
    if (!g_real_push_frame) g_real_push_frame = (push_frame_fn)dlsym(RTLD_NEXT, "duss_hal_display_push_frame");
    return g_real_push_frame ? g_real_push_frame(handle, plane, frame) : 0;
}

static void *worker(void *arg) {
    (void)arg;
    blending_set_fn bset = NULL;
    int hidden = 0;
    long tick = 0;
    struct timespec ts = { 0, 100 * 1000000L };
    for (;; nanosleep(&ts, NULL), tick++) {
        int want = access(F_HIDE, F_OK) == 0;
        if (want == hidden) {
            if (tick % 50 == 0) state("pid %d | push_frame %s | gui planes%s%s | %s", (int)getpid(), g_detour,
                                      g_handle[5] ? " 5" : "", g_handle[6] ? " 6" : "", hidden ? "hidden" : "stock");
            continue;
        }
        if (!g_handle[5] && !g_handle[6]) continue;         /* the GUI has not pushed a frame yet */
        if (!bset) bset = (blending_set_fn)dlsym(RTLD_DEFAULT, "duss_hal_display_plane_blending_set");
        if (!bset) { state("pid %d | no duss_hal_display_plane_blending_set", (int)getpid()); continue; }
        int r5 = 0, r6 = 0;
        for (int p = 5; p <= 6; p++) {
            if (!g_handle[p]) continue;
            gui_blend_t b = { 1, (unsigned char)want, 0, 0, want ? 0u : 255u, 0, (unsigned char)(p == 6 ? 1 : 2), { 0, 0 }, 0, 0, 0 };
            int r = bset(g_handle[p], (signed char)p, &b);
            if (p == 5) r5 = r; else r6 = r;
        }
        if (r5 == 0 && r6 == 0) hidden = want;
        state("pid %d | push_frame %s | gui %s: plane 5 %d, plane 6 %d", (int)getpid(), g_detour, want ? "hide" : "stock", r5, r6);
    }
    return NULL;
}

__attribute__((constructor))
static void shramko_gui_init(void) {
    char exe[64] = { 0 };
    if (readlink("/proc/self/exe", exe, sizeof exe - 1) < 0 || strcmp(exe, "/system/bin/dji_glasses")) return;
    if (__atomic_exchange_n(&g_active, 1, __ATOMIC_ACQ_REL)) return;
    unsetenv("LD_PRELOAD");                              /* DJI's helpers started by the UI run without us */
    push_frame_fn real = (push_frame_fn)dlsym(RTLD_NEXT, "duss_hal_display_push_frame");
    if (real) {
        push_frame_fn tramp = install_detour((void *)real, (void *)duss_hal_display_push_frame);
        g_real_push_frame = tramp ? tramp : real;
        if (!tramp) strncat(g_detour, ", preload only", sizeof g_detour - strlen(g_detour) - 1);
    } else snprintf(g_detour, sizeof g_detour, "push_frame not found");
    pthread_t t;
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    if (pthread_create(&t, &a, worker, NULL)) state("pid %d | no worker thread", (int)getpid());
    pthread_attr_destroy(&a);
    state("pid %d | loaded | push_frame %s", (int)getpid(), g_detour);
}
