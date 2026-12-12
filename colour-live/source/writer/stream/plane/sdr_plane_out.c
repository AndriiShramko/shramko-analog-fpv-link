/*
 * sdr_plane_out.c -- analog picture onto the display's VIDEO0 hardware plane (T5), front-buffer test (T7).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 * Portions Copyright (c) 2026 grom-labs (natartos, AGPL-3.0-or-later), from mods/eyepiece/bridge/{dispout.c,hwdec.c,
 * eyepiece_bridge.c} at commit f51ba1de3c288e4bd931928750f281b464577c9e: the display method, the frame descriptor
 * layout, the blending struct, gui_hide_begin/end and the crash-path rule (on_crash: no HAL teardown, unlink, re-raise).
 *
 * Display method ported from natartos (zuim) mods/eyepiece/bridge/dispout.c, hwdec.c and the GUI-hide handshake in
 * eyepiece_bridge.c (AGPL-3.0-or-later): duss_hal_initialize(ion0 + dji_display) -> device_open -> display_open(vop)
 * -> aquire_plane(6, VIDEO0=4) -> plane_blending_set -> register_frame_cycle_callback -> push_frame; own ION NV12
 * frames (duss_hal_mem_alloc 0x80 align, stride 256-aligned), UV prefilled with 128 once, then luma writes only
 * (ION is uncached: never read plane memory back).
 *
 * Bionic executable built with zig and stub libs (build.sh). Modes:
 *   --pattern          moving vertical bar on a grey ramp (camera test)
 *   --shm [path]       rows from sdr_rows_shm.h (default: the contract macro SDR_ROWS_PATH); field 0 rows on frame
 *                      lines 2r, field 1 rows one frame line lower (plane_core.h)
 *   --front            push one buffer once, then write into it in place (T7). Combines with --pattern or --shm.
 *                      --front --shm: pc_front_rows, each field line on 4.5 panel rows (bob), the newest row last;
 *                      `front[2s]` logs the newest row's age when it is in plane memory
 *   --ruler            right PC_RULER_W columns = a fixed scale of 20 white/black bands (rows on GoPro footage)
 *   --flash N          every N s white over the picture for one panel period (GoPro glass-to-glass), logged with
 *                      CLOCK_MONOTONIC and CLOCK_REALTIME
 *   --log-pop          pop-callback period and jitter, push->pop, every 2 s and at exit
 * Pacing (C3, plane_core.h pc_pace_t): one push per panel latch, --margin-us before it, on the latch grid folded from
 * the pop times; the panel period is read at start from the active mode in /proc/display/timing (DJI switches between
 * 100.08 and 59.91 Hz), --panel-us overrides, else it is measured from the pops. Buffers (C4, pc_pick): only into a
 * buffer no VOP holds and that popped at least one panel period ago (it may be scanned until the next latch).
 *   --seconds N        watchdog (default 30): always exits, releases the plane, ends the GUI hide
 *   --dry-run          no HAL at all: plain memory buffers and a simulated 100 Hz display (logic check)
 * Every HAL return code is logged. Full cleanup (GUI-hide lease first, then the plane) on the soft watchdog and on
 * SIGINT/SIGTERM/SIGHUP, bounded by alarm(5); the plane release is its last HAL call (C1: never display_close). Crash signals and the hard watchdog (alarm(seconds+5), or the alarm(5)
 * above firing) take the natartos crash path: release our GUI-hide lease, make no HAL call (the main thread may hang
 * inside the HAL holding its locks), then die (_exit(3), or the signal's default action); the kernel closes the HAL
 * fds. main() ends with _exit() so DJI library atexit handlers and destructors never run (natartos does the same).
 */
#ifdef PLANE_HOST_TEST
#include "plane_host_prelude.h"     /* test_plane_sig.c only: Linux libc + fake HAL; never in the device build */
#else
#include "bionic_min.h"
#endif
#include "plane_hal.h"
#include "plane_core.h"

#define PLANE_VIDEO0   4
#define ACQUIRE_MODE   6
#define PANEL_W        1920
#define PANEL_H        1080
#define MAX_VOP        2
#define MAX_BUF        8
#define FRM_DESC_SZ    0x330
#define FRM_MEM        0x20
#define FRM_FMT        0x28
#define FRM_PTS        0x30
#define FRM_W          0x38
#define FRM_H          0x3c
#define FRM_STRIDE     0x40
#define FRM_Y_OFF      0x44
#define FRM_LUMA_H     0x4c
#define FRM_VALID_A    0x50
#define FRM_UV_STRIDE  0x5c
#define FRM_UV_OFF     0x60
#define FRM_UV_H       0x68
#define FRM_VALID_B    0x6c
#define FRM_PLANES     0xb0
#define PIXFMT_NV12    2
#define U32(p, o) (*(uint32_t *)((uint8_t *)(p) + (o)))
#define U64(p, o) (*(uint64_t *)((uint8_t *)(p) + (o)))
#define PTR(p, o) (*(void **)((uint8_t *)(p) + (o)))
#define NPOP 4096

typedef struct __attribute__((packed)) {           /* duss_hal_display_plane_blending_set (natartos dispout.c) */
    uint8_t enable, glb_alpha_en, pre_blend, _pad0;
    uint32_t glb_alpha_val;
    uint8_t alg, order, _pad1[2];
    uint32_t pos;
    int32_t hoffset, voffset;
} disp_blend_t;

typedef struct {
    void *desc, *mem;
    uint8_t *va;
    uint32_t size;
    int refs;                       /* VOPs still holding it (atomic); 0 = free */
    uint32_t seq;                   /* push sequence number */
    uint64_t t_push_us;
    uint64_t t_free_us;             /* time of its last pop (C4: not drawn into for one panel period after it) */
    uint64_t aimed_us;              /* latch its last push aimed at (C3 backlog check), 0 = none */
    uint64_t dry_scan_until;        /* --dry-run model: may be scanned until this latch */
    uint64_t newest_ns;            /* newest row_t_ns copied since the last push (0 = none) */
    int bar_x;                      /* pattern: bar position drawn in this buffer (-1 none) */
    int flash;                      /* --flash: holds the white frame, not pushed yet */
    uint32_t applied[SDR_ROWS_H_MAX];
} fb_t;

static struct {
    /* options */
    int pattern, front, log_pop, dry, seconds, vops, dst_w, dst_h, nbuf, margin_us, batch_us, sync_dir;
    int gui_hide, ts_mode, desc_valid, bar_speed, bar_w, order, restore_order, panel_us;
    pc_pace_t pace;                 /* C3 push pacing (main thread only) */
    int tearcheck, wrb_n, wrb_k, hoff, voff;    /* round 5: frame codes; plane-7 writeback dumps */
    uint32_t tc_n, wrb_straight, wrb_torn, wrb_nocode, wrb_skip, wrb_fail;
    uint64_t wrb_next, wrb_gap;
    const char *dump_dir;
    int ruler, flash_s;             /* round 5 step 3: --ruler, --flash N */
    uint32_t flash_k, front_passes, fage_us[NPOP], n_fage;      /* flashes done; --front --shm passes, row age */
    uint64_t flash_next;
    pc_front_t fr;
    int flip, flip_whole, flip_pol, probe;      /* round 6: --flip HOLD,DITHER[,whole]; --probe (rows probe process) */
    int fsync, fs_h, fs_need;       /* 2026-12-11 --fsync (plane_core.h pc_fsync_*): field-synchronous buffers */
    pc_fsync_t fs;
    uint32_t fs_push_err, fs_logged;
    uint32_t flip_hold_us, flip_dither_us, flip_k, flip_rng, flip_wr[NPOP], n_flip_wr;
    uint64_t flip_next;
    int flip_static, probe_roi_set, probe_roi_a, probe_roi_b, probe_aim_s;   /* round 8 */
    int flip_band_set, flip_band_a, flip_band_b, flip_y0, flip_y1;   /* round 7: --flip-band A,B (percent of dst_h); rows [y0, y1) */
    uint32_t dry_scan_writes;      /* --dry-run: renders into a buffer held or possibly scanned (C4 check) */
    const char *shm_path, *log_path;
    pc_blend_t blend0[MAX_VOP];     /* plane 4 blending per VOP at start (C5), restored before the release */
    int vop_of[MAX_VOP];
    /* HAL */
    plane_hal_t H;
    void *lib, *ion, *dev;
    hal_dev_t devs[3];
    int nvop;
    void *disp[MAX_VOP];
    int8_t plane[MAX_VOP];
    int plane_held[MAX_VOP];
    fb_t fb[MAX_BUF];
    int nfb;
    /* shm */
    sdr_rows_shm_t *m;
    size_t m_size;
    int m_rw;
    int m_fd, uv_map, uv_ok;        /* 2026-12-12 colour: fd kept to re-check the size; UV extension mapped / usable */
    uint32_t uv_pid, ysz;           /* writer_pid the size was checked for; luma plane bytes (UV plane offset) */
    pc_fields_t ft;                 /* per-row field (shm only carries the newest row's) */
    /* geometry */
    pc_geom_t g;
    uint8_t line[PC_MAX_DST_W];
    /* pops (written by the HAL callback thread) */
    uint32_t pushed, popped, reclaimed, push_err, pop_unknown, stale_reclaim;
    uint64_t last_pop_us, last_pop_aimed;
    uint32_t pop_iv[NPOP], pop_lat[NPOP];
    uint32_t n_iv, n_lat;
    uint32_t pop_word;              /* futex word bumped on every pop */
    /* stats */
    uint32_t age_us[NPOP], n_age;   /* push time - newest row_t_ns in that push */
    uint64_t rows_applied;
    int logfd, hide_fd;
    volatile int stop;
    int cleaned;
} A;

static const char *HIDE_PATH, *HIDDEN_PATH;
static char g_hide_path[256], g_hidden_path[256];

/* ---------------------------------------------------------------- log / time */
static uint64_t now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000u + (uint64_t)t.tv_nsec / 1000u;
}
static uint64_t g_t0;
__attribute__((format(printf, 1, 2))) static void lg(const char *fmt, ...) {
    char b[512];
    uint64_t t = now_us() - g_t0;
    int n = snprintf(b, sizeof b, "[%5llu.%03llu] ", (unsigned long long)(t / 1000000u),
                     (unsigned long long)(t / 1000u % 1000u));
    va_list ap;
    va_start(ap, fmt);
    n += vsnprintf(b + n, sizeof b - (size_t)n - 1, fmt, ap);
    va_end(ap);
    if (n > (int)sizeof b - 2) n = (int)sizeof b - 2;
    b[n++] = '\n';
    (void)!write(2, b, (size_t)n);
    if (A.logfd >= 0) (void)!write(A.logfd, b, (size_t)n);
}
#define HAL(rc, what, ...) lg("hal " what " -> %d", ##__VA_ARGS__, (rc))

static void sleep_us(uint64_t us) {
    struct timespec d = { (time_t)(us / 1000000u), (long)(us % 1000000u) * 1000 };
    nanosleep(&d, 0);
}

/* ---------------------------------------------------------------- GUI hide (natartos overlay handshake) */
static int gui_hide_begin(void) {
    int fd = open(HIDE_PATH, O_RDWR | O_CREAT | O_CLOEXEC, 0666);
    if (fd < 0) { lg("gui-hide: open %s: errno %d", HIDE_PATH, errno); return -1; }
    if (flock(fd, LOCK_EX | LOCK_NB) < 0) { lg("gui-hide: %s is locked by another process", HIDE_PATH); close(fd); return -1; }
    char b[16];
    int n = snprintf(b, sizeof b, "%d\n", (int)getpid());
    if (ftruncate(fd, 0) == 0) (void)!pwrite(fd, b, (size_t)n, 0);
    for (int i = 0; i < 50; i++) {                       /* overlay polls every 20 ms */
        if (access(HIDDEN_PATH, F_OK) == 0) { A.hide_fd = fd; lg("gui-hide: overlay acknowledged (%d ms)", i * 20); return 0; }
        sleep_us(20000);
    }
    lg("gui-hide: no acknowledgement in 1 s (natartos overlay with fb_gui_hide not running?) -> GUI stays above VIDEO0");
    unlink(HIDE_PATH);
    close(fd);
    return -1;
}
static void gui_hide_end(void) {
    int fd = __atomic_exchange_n(&A.hide_fd, -1, __ATOMIC_ACQ_REL);   /* on_fatal may race us for it */
    if (fd < 0) return;
    unlink(HIDE_PATH);
    close(fd);
    int i = 0;
    for (; i < 25 && access(HIDDEN_PATH, F_OK) == 0; i++) sleep_us(20000);
    lg("gui-hide: released (overlay %s)", i < 25 ? "restored the GUI" : "still reports hidden after 0.5 s");
}

/* ---------------------------------------------------------------- display */
static fb_t *fb_of(void *desc) {
    for (int i = 0; i < A.nfb; i++) if (A.fb[i].desc == desc) return &A.fb[i];
    return 0;
}

/* HAL thread: the display is done with fb (popped at the latch of the next frame). The queue is FIFO and drops
 * are not returned (natartos): with one VOP, every held buffer pushed before this one is reclaimed. */
static int on_pop(void *inst, int8_t plane, void *desc, void *user) {
    (void)inst; (void)plane; (void)user;
    uint64_t t = now_us();
    fb_t *f = desc ? fb_of(desc) : 0;
    if (!f) { __atomic_add_fetch(&A.pop_unknown, 1, __ATOMIC_RELAXED); return 0; }
    uint32_t np = __atomic_add_fetch(&A.popped, 1, __ATOMIC_RELAXED);
    uint64_t aimed_next = 0;                            /* C3 backlog check: the frame pushed after f replaced it */
    for (int i = 0; i < A.nfb; i++)
        if (A.fb[i].seq == f->seq + 1u && __atomic_load_n(&A.fb[i].refs, __ATOMIC_ACQUIRE) > 0)
            aimed_next = __atomic_load_n(&A.fb[i].aimed_us, __ATOMIC_ACQUIRE);
    __atomic_store_n(&A.last_pop_aimed, aimed_next, __ATOMIC_RELEASE);
    uint64_t last = __atomic_exchange_n(&A.last_pop_us, t, __ATOMIC_ACQ_REL);
    if (A.log_pop) {
        uint32_t i = __atomic_fetch_add(&A.n_iv, 1, __ATOMIC_RELAXED);
        if (last && i < NPOP) A.pop_iv[i] = (uint32_t)(t - last);
        else if (!last) __atomic_sub_fetch(&A.n_iv, 1, __ATOMIC_RELAXED);
        uint32_t j = __atomic_fetch_add(&A.n_lat, 1, __ATOMIC_RELAXED);
        if (j < NPOP) A.pop_lat[j] = (uint32_t)(t - f->t_push_us);
    }
    uint32_t seq = f->seq;
    __atomic_store_n(&f->t_free_us, t, __ATOMIC_RELEASE);  /* C4: before the refs drop (every VOP's pop, last wins) */
    __atomic_sub_fetch(&f->refs, 1, __ATOMIC_ACQ_REL);
    if (A.nvop == 1)
        for (int i = 0; i < A.nfb; i++) {
            fb_t *o = &A.fb[i];
            if (o != f && __atomic_load_n(&o->refs, __ATOMIC_ACQUIRE) > 0 && (int32_t)(o->seq - seq) < 0) {
                __atomic_store_n(&o->t_free_us, t, __ATOMIC_RELEASE);
                __atomic_store_n(&o->refs, 0, __ATOMIC_RELEASE);
                __atomic_add_fetch(&A.reclaimed, 1, __ATOMIC_RELAXED);
            }
        }
    (void)np;
    __atomic_add_fetch(&A.pop_word, 1, __ATOMIC_RELEASE);
    syscall(NR_futex, &A.pop_word, FUTEX_WAKE, 0x7fffffff, 0, 0, 0);
    return 0;
}

static int hal_open(void) {
    A.lib = dlopen("libduml_hal.so", RTLD_NOW | RTLD_GLOBAL);
    if (!A.lib) { const char *e = dlerror(); lg("dlopen libduml_hal.so: %s", e ? e : "?"); return -1; }
    int miss = plane_hal_resolve(&A.H, A.lib, -1);
    if (miss) { lg("libduml_hal.so: %d required symbols missing (run laneC_hello for the list)", miss); return -1; }
    plane_hal_t *H = &A.H;
    A.devs[0] = (hal_dev_t){ "/dev/ion0", H->attach_ion, H->detach_ion, 0 };
    A.devs[1] = (hal_dev_t){ "/dev/dji_display", H->attach_disp, H->detach_disp, 0 };
    A.devs[2] = (hal_dev_t){ 0, 0, 0, 0 };
    int r = H->initialize(A.devs);
    HAL(r, "duss_hal_initialize(ion0, dji_display)");
    if (r) return -1;
    uint32_t zero = 0;
    r = H->device_open("/dev/ion0", &zero, &A.ion);
    HAL(r, "device_open(/dev/ion0)");
    if (r) { A.ion = 0; return -1; }
    r = H->device_start(A.ion, &zero);
    HAL(r, "device_start(ion0)");
    if (r) return -1;
    r = H->device_open("/dev/dji_display", &zero, &A.dev);
    HAL(r, "device_open(/dev/dji_display)");
    if (r) { A.dev = 0; return -1; }
    return 0;
}

static int fb_alloc_all(int n) {
    int stride = (A.dst_w + 255) & ~255;
    uint32_t ysz = (uint32_t)stride * (uint32_t)A.dst_h, size = (ysz * 3u / 2u + 4096u + 4095u) & ~4095u;
    for (int i = 0; i < n; i++) {
        fb_t *f = &A.fb[i];
        memset(f, 0, sizeof *f);
        f->bar_x = -1;
        f->desc = calloc(1, FRM_DESC_SZ);
        if (!f->desc) return -1;
        if (A.dry) {
            f->va = malloc(size);
            if (!f->va) return -1;
        } else {
            int r = A.H.mem_alloc(A.ion, &f->mem, size, 0x80, 0, 0);
            HAL(r, "mem_alloc(buf %d, %u bytes)", i, size);
            if (r) { f->mem = 0; return -1; }
            A.nfb = i + 1;                                   /* cleanup frees it even if the map below fails */
            r = A.H.mem_map(f->mem, (void **)&f->va);
            HAL(r, "mem_map(buf %d)", i);
            if (r || !f->va) return -1;
        }
        f->size = size;
        PTR(f->desc, FRM_MEM) = f->mem;
        U32(f->desc, FRM_FMT) = PIXFMT_NV12;
        U32(f->desc, FRM_W) = (uint32_t)A.dst_w;
        U32(f->desc, FRM_H) = (uint32_t)A.dst_h;
        U32(f->desc, FRM_STRIDE) = (uint32_t)stride;
        U32(f->desc, FRM_Y_OFF) = 0;
        U32(f->desc, FRM_LUMA_H) = (uint32_t)A.dst_h;
        U32(f->desc, FRM_UV_STRIDE) = (uint32_t)stride;
        U32(f->desc, FRM_UV_OFF) = ysz;
        U32(f->desc, FRM_UV_H) = (uint32_t)(A.dst_h / 2);
        U32(f->desc, FRM_PLANES) = 2;
        if (A.desc_valid) { U32(f->desc, FRM_VALID_A) = ysz; U32(f->desc, FRM_VALID_B) = ysz / 2u; }
        /* one-time fill: black luma, neutral chroma (writes only) */
        memset(f->va, PC_BLACK, ysz);
        memset(f->va + ysz, 128, ysz / 2u);
        A.ysz = ysz;
        A.nfb = i + 1;
    }
    if (pc_geom_init(&A.g, (int)SDR_ROWS_W, 240, A.dst_w, A.dst_h, stride)) { lg("bad geometry"); return -1; }
    if (A.ruler) {                                  /* drawn once: nothing else writes columns >= cw */
        pc_geom_ruler(&A.g, PC_RULER_W);
        for (int i = 0; i < n; i++) pc_ruler_draw(&A.g, A.fb[i].va);
    }
    lg("buffers: %d x NV12 %dx%d stride %d (%u bytes each)%s", n, A.dst_w, A.dst_h, stride, size,
       A.desc_valid ? ", desc valid sizes set" : "");
    return 0;
}

static int disp_open_all(void) {
    int hoff = ((PANEL_W - A.dst_w) / 2) & ~1, voff = ((PANEL_H - A.dst_h) / 2) & ~1;
    for (int vop = 0; vop < MAX_VOP; vop++) {
        if (!(A.vops & (1 << vop))) continue;
        void *disp = 0;
        int8_t plane = PLANE_VIDEO0;
        int r = A.H.display_open(A.dev, &disp, (uint8_t)vop);
        HAL(r, "display_open(vop %d)", vop);
        if (r) continue;
        r = A.H.aquire_plane(disp, ACQUIRE_MODE, &plane);
        HAL(r, "display_aquire_plane(vop %d, mode %d) plane=%d", vop, ACQUIRE_MODE, plane);
        if (r) { lg("vop %d: no plane; display_close not called (C1), exit closes it", vop); continue; }
        if (plane != PLANE_VIDEO0) {                         /* never configure or push to a GUI plane */
            lg("vop %d: HAL gave plane %d, not VIDEO0 (%d): releasing it, skipping this VOP", vop, plane, PLANE_VIDEO0);
            r = A.H.release_plane(disp, plane); HAL(r, "display_release_plane(vop %d, plane %d)", vop, plane);
            continue;                                        /* no display_close after a release (C1) */
        }
        int k = A.nvop;
        A.disp[k] = disp; A.plane[k] = plane; A.plane_held[k] = 1; A.vop_of[k] = vop; A.nvop++;
        disp_blend_t b;
        memset(&b, 0, sizeof b);
        b.enable = 1; b.glb_alpha_en = 1; b.glb_alpha_val = 255; b.alg = 0; b.order = (uint8_t)A.order; b.pos = 0;
        b.hoffset = hoff; b.voffset = voff;
        r = A.H.blending_set(disp, plane, &b);
        HAL(r, "plane_blending_set(vop %d, plane %d, offset +%d+%d, order %d, alpha 255)", vop, plane, hoff, voff, A.order);
        r = A.H.register_frame_cycle_callback(disp, plane, on_pop, 0);
        HAL(r, "register_frame_cycle_callback(vop %d, plane %d)", vop, plane);
    }
    return A.nvop ? 0 : -1;
}

/* push f to every VOP; returns 0 if at least one accepted it */
static int push(fb_t *f) {
    uint64_t t = now_us();
    if (A.ts_mode == 1) U64(f->desc, FRM_PTS) = t;
    else U64(f->desc, FRM_PTS) = 0;
    if (A.sync_dir >= 0 && !A.dry) {
        int r = A.H.mem_sync(f->mem, (uint32_t)A.sync_dir);
        if (r || A.pushed == 0) HAL(r, "mem_sync(dir %d)", A.sync_dir);
    }
    f->seq = A.pushed;
    f->t_push_us = t;
    __atomic_store_n(&f->aimed_us, 0, __ATOMIC_RELEASE);  /* set by the caller after the push (pc_pace_pushed) */
    __atomic_store_n(&f->refs, A.nvop, __ATOMIC_RELEASE);
    int ok = 0;
    for (int i = 0; i < A.nvop; i++) {
        int r = A.dry ? 0 : A.H.push_frame(A.disp[i], A.plane[i], f->desc);
        if (r == 0) { ok++; continue; }
        if (A.push_err++ < 20) HAL(r, "push_frame(vop#%d)", i);
        __atomic_sub_fetch(&f->refs, 1, __ATOMIC_ACQ_REL);
    }
    if (!ok) return -1;
    A.pushed++;
    if (A.pushed == 1) {
        lg("first frame pushed to %d VOP(s); desc fmt=%u %ux%u stride=%u uv_off=%u valid=%u/%u", ok,
           U32(f->desc, FRM_FMT), U32(f->desc, FRM_W), U32(f->desc, FRM_H), U32(f->desc, FRM_STRIDE),
           U32(f->desc, FRM_UV_OFF), U32(f->desc, FRM_VALID_A), U32(f->desc, FRM_VALID_B));
    }
    return 0;
}

/* --dry-run display model: latch every g_dry_P us (--panel-us, default 9992); the oldest queued frame latches, the
 * previous one pops and counts as scanned until the next latch (pessimistic, as the C4 host model) */
static fb_t *g_dry_screen;
static uint64_t g_dry_next;
static uint32_t g_dry_P = 9992;
static void dry_tick(void) {
    uint64_t t = now_us();
    if (t < g_dry_next) return;
    g_dry_next += g_dry_P;                              /* fixed grid, like a panel's vsync */
    if (g_dry_next <= t) g_dry_next = t + g_dry_P;      /* more than a period late: resync */
    fb_t *next = 0;                                     /* FIFO: the oldest queued frame latches */
    for (int i = 0; i < A.nfb; i++)
        if (A.fb[i].refs > 0 && &A.fb[i] != g_dry_screen && (!next || (int32_t)(A.fb[i].seq - next->seq) < 0))
            next = &A.fb[i];
    if (!next) return;
    fb_t *old = g_dry_screen;
    g_dry_screen = next;
    if (old) { old->dry_scan_until = g_dry_next; on_pop(0, 0, old->desc, 0); }
}

/* ---------------------------------------------------------------- shm */
static int shm_open_map(void) {
    int fd = open(A.shm_path, O_RDWR | O_CLOEXEC), rw = 1;
    if (fd < 0) { fd = open(A.shm_path, O_RDONLY | O_CLOEXEC); rw = 0; }
    if (fd < 0) { lg("shm: open %s: errno %d", A.shm_path, errno); return -1; }
    off_t sz = lseek(fd, 0, SEEK_END);
    if (sz < (off_t)sizeof(sdr_rows_shm_t)) { lg("shm: %s is %ld bytes, need %zu", A.shm_path, (long)sz, sizeof(sdr_rows_shm_t)); close(fd); return -1; }
    /* 2026-12-12 colour: a file long enough for the UV extension is mapped whole (used while ext_flags has the bit) */
    size_t msz = sz >= (off_t)SDR_ROWS_FILE_BYTES_UV ? SDR_ROWS_FILE_BYTES_UV : sizeof(sdr_rows_shm_t);
    void *p = mmap(0, msz, PROT_READ | (rw ? PROT_WRITE : 0), MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) { close(fd); lg("shm: mmap: errno %d", errno); return -1; }
    A.m = p; A.m_size = msz; A.m_rw = rw;
    A.uv_map = A.uv_ok = msz == SDR_ROWS_FILE_BYTES_UV;
    if (A.uv_map) { A.m_fd = fd; A.uv_pid = A.m->writer_pid; lg("shm: UV extension mapped (%zu bytes)", msz); }
    else close(fd);
    pc_fields_init(&A.ft);
    lg("shm: %s mapped %s, magic %08x version %u h %u writer_pid %u lines %u fields %u", A.shm_path,
       rw ? "rw" : "ro (no waiter count)", A.m->magic, A.m->version, A.m->h, A.m->writer_pid, A.m->lines_total,
       A.m->fields_total);
    return 0;
}

/* wait until write_seq != *seen or timeout; returns 1 if new rows */
static int shm_wait(uint32_t *seen, uint64_t timeout_us) {
    uint32_t s = __atomic_load_n(&A.m->write_seq, __ATOMIC_ACQUIRE);
    if (s != *seen) { *seen = s; return 1; }
    if (!timeout_us) return 0;
    struct timespec to = { (time_t)(timeout_us / 1000000u), (long)(timeout_us % 1000000u) * 1000 };
    if (A.m_rw) __atomic_add_fetch(&A.m->waiters, 1, __ATOMIC_ACQ_REL);
    syscall(NR_futex, &A.m->write_seq, FUTEX_WAIT, s, &to, 0, 0);
    if (A.m_rw) __atomic_sub_fetch(&A.m->waiters, 1, __ATOMIC_ACQ_REL);
    s = __atomic_load_n(&A.m->write_seq, __ATOMIC_ACQUIRE);
    if (s != *seen) { *seen = s; return 1; }
    return 0;
}

/* 2026-12-12 colour: UV from the shm extension while ext_flags has SDR_ROWS_EXT_UV and the file is long enough (checked
 * again for every new writer_pid: an older daemon shrinks the file before it writes rows); off again = UV planes 128 */
static void shm_uv_update(void) {
    if (A.uv_map && A.m->writer_pid != A.uv_pid) {
        A.uv_pid = A.m->writer_pid;
        A.uv_ok = lseek(A.m_fd, 0, SEEK_END) >= (off_t)SDR_ROWS_FILE_BYTES_UV;
        lg("shm: new writer %u, UV extension %s", A.uv_pid, A.uv_ok ? "usable" : "too short: grey");
    }
    const uint8_t *uv = (A.uv_ok && (A.m->ext_flags & SDR_ROWS_EXT_UV)) ? (const uint8_t *)A.m + SDR_ROWS_FILE_BYTES : 0;
    if (uv == A.g.uv_src) return;
    lg("shm: colour %s", uv ? "on (UV from the shm)" : "off (UV 128)");
    A.g.uv_src = uv;
    A.g.uv_off = A.ysz;
    if (!uv) for (int i = 0; i < A.nfb; i++) memset(A.fb[i].va + A.ysz, 128, A.ysz / 2u);
}

static int shm_ready(void) {
    if (!A.m || A.m->magic != SDR_ROWS_MAGIC) return 0;
    shm_uv_update();
    uint32_t h = A.m->h;
    if (h != (uint32_t)A.g.src_h && h >= 1 && h <= SDR_ROWS_H_MAX) {
        lg("shm: %u rows per field -> rebuilding geometry", h);
        const uint8_t *uvs = A.g.uv_src; size_t uvo = A.g.uv_off;   /* colour: kept across the rebuild */
        pc_geom_init(&A.g, (int)SDR_ROWS_W, (int)h, A.dst_w, A.dst_h, A.g.stride);
        A.g.uv_src = uvs; A.g.uv_off = uvo;
        if (A.ruler) pc_geom_ruler(&A.g, PC_RULER_W);
        for (int i = 0; i < A.nfb; i++) memset(A.fb[i].applied, 0, sizeof A.fb[i].applied);
        pc_fields_init(&A.ft);
        A.fr.primed = 0;
    }
    return 1;
}

/* ---------------------------------------------------------------- --front rows, --flash (round 5 step 3) */
#ifndef CLOCK_REALTIME
#define CLOCK_REALTIME 0
#endif
static uint64_t mono_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
}
/* --front --shm: the rows classified since the last pass onto the one buffer (pc_front_rows: bob, oldest first, luma
 * columns [0, cw)). Age = now - row_t_ns of the newest row copied: decoder store -> in plane memory, per pass. */
static void front_rows(fb_t *f) {
    if (!shm_ready()) return;
    uint64_t newest = 0;
    pc_fields_update(&A.ft, A.m, A.g.src_h);
    int n = pc_front_rows(&A.g, A.m, &A.ft, &A.fr, f->va, A.line, &newest);
    if (!n) return;
    A.rows_applied += (uint64_t)n;
    A.front_passes++;
    uint64_t nn = mono_ns();
    if (newest && nn > newest && A.n_fage < NPOP) A.fage_us[A.n_fage++] = (uint32_t)((nn - newest) / 1000u);
}
/* --fsync (2026-12-11, research/wave-2026-12-11): field n goes into a buffer the panel does not scan, is pushed once its
 * write front reaches fs_need (the rest of the field then arrives before the scan reaches it) and is finished in place.
 * Free = no VOP holds it and it popped at least one panel period ago (C4, as pc_pick). */
static void fsync_step(void) {
    if (!shm_ready()) return;
    int h = A.g.src_h;
    if (h != A.fs_h) {
        uint32_t P = A.pace.P ? A.pace.P : PC_PACE_HOLD_UNKNOWN;
        pc_fsync_cfg_t c = { h, h == 288 ? 64000u : 63556u, (uint32_t)((uint64_t)P * 1083u / 1100u), 1500u, 0u };
        A.fs_h = h; A.fs_need = pc_fsync_need(&c); pc_fsync_init(&A.fs);
        lg("fsync: %d rows per field, push at row %d (panel %u us, active scan %u us, jitter %u us)", h, A.fs_need, P,
           c.scan_us, c.jit_us);
    }
    uint64_t t = now_us(), hold = pc_pace_hold(&A.pace), newest = 0;
    uint32_t fm = 0, *ap[MAX_BUF]; uint8_t *lu[MAX_BUF];
    for (int i = 0; i < A.nfb; i++) {
        uint64_t tf = __atomic_load_n(&A.fb[i].t_free_us, __ATOMIC_ACQUIRE);
        ap[i] = A.fb[i].applied; lu[i] = A.fb[i].va;
        if (__atomic_load_n(&A.fb[i].refs, __ATOMIC_ACQUIRE) == 0 && (!tf || (t >= tf && t - tf >= hold))) fm |= 1u << i;
    }
    uint32_t pu = A.fs.pushes, co = A.fs.complete;
    int b = pc_fsync_pass(&A.fs, A.fs_need, &A.g, A.m, &A.ft, ap, lu, A.nfb, fm, A.line, &newest);
    if (b < 0) return;
    if (push(&A.fb[b])) { A.fs_push_err++; return; }
    if (A.fs_logged < 1200u) {                              /* per pushed field: the writer log of self-test 2b */
        A.fs_logged++;
        lg("fsync push: field %u buf %d seq %u row %d (%s) t %llu us", A.fs.fields, b, A.fb[b].seq, A.ft.last_row,
           A.fs.pushes != pu ? "at need" : A.fs.complete != co ? "complete" : "?", (unsigned long long)(t - g_t0));
    }
}
static void report_fsync(const char *when) {
    lg("fsync[%s]: fields %u, pushed at row >= %d: %u, pushed complete: %u, passes without a free buffer %u, push errors %u, "
       "pops %u", when, A.fs.fields, A.fs_need, A.fs.pushes, A.fs.complete, A.fs.nofree, A.fs_push_err, A.popped);
}

static void report_front(const char *when) {
    static uint32_t age[NPOP];
    uint32_t na = A.n_fage > NPOP ? NPOP : A.n_fage;
    memcpy(age, A.fage_us, na * 4u);
    A.n_fage = 0;
    pc_sort_u32(age, (int)na);
    lg("front[%s]: rows written %llu in %u passes (total), row age at write p50 %.3f p99 %.3f max %.3f ms (n=%u)", when,
       (unsigned long long)A.rows_applied, A.front_passes, pc_pct(age, (int)na, 50) / 1000.0,
       pc_pct(age, (int)na, 99) / 1000.0, na ? age[na - 1] / 1000.0 : 0.0, na);
}

/* fill fb with the current picture: shm rows that changed for this buffer, or the bar at time t */
static void render(fb_t *f, uint64_t t) {
    if (A.dry && !A.front && (__atomic_load_n(&f->refs, __ATOMIC_ACQUIRE) > 0 || t < f->dry_scan_until))
        A.dry_scan_writes++;                                /* would tear on a panel (C4) */
    if (A.flip) { pc_flip_fill(&A.g, f->va, A.flip_pol, A.flip_whole, A.flip_y0, A.flip_y1, 1); return; }   /* never the shm rows */
    if (A.pattern) {
        int x = pc_bar_x(&A.g, t - g_t0, A.bar_speed, A.bar_w);
        if (f->bar_x < 0) pc_pattern_full(&A.g, f->va, A.line);
        uint32_t F = A.front ? ++A.tc_n : A.pushed;         /* push mode: the seq this buffer's next push gets */
        if (A.tearcheck) pc_tc_draw(&A.g, f->va, PC_TC_Y0, F, A.line);             /* first write of the frame */
        if (x != f->bar_x) pc_bar_move(&A.g, f->va, f->bar_x, x, A.bar_w, A.line);
        if (A.tearcheck) pc_tc_draw(&A.g, f->va, pc_tc_ybot(&A.g), F, A.line);     /* last write of the frame */
        f->bar_x = x;
    } else if (A.front) front_rows(f);
    else if (shm_ready()) {
        uint64_t newest = 0;
        pc_fields_update(&A.ft, A.m, A.g.src_h);
        A.rows_applied += (uint64_t)pc_apply_shm(&A.g, A.m, &A.ft, f->applied, f->va, A.line, &newest);
        if (newest > f->newest_ns) f->newest_ns = newest;
    }
}

/* --flash N: every N s white over [0, cw) x all rows for one panel period. GoPro glass-to-glass: the first camera
 * frame that shows it is matched to this log line's CLOCK_MONOTONIC / CLOCK_REALTIME stamp (g2g_fold).
 * Push mode: the next buffer goes out white (shown from its latch to the next one); its next render is a full one. */
static void flash_fill(fb_t *f) {
    pc_flash_fill(&A.g, f->va);
    f->flash = 1; f->bar_x = -1; f->newest_ns = 0;
    memset(f->applied, 0, sizeof f->applied);
}
static void flash_pushed(fb_t *f) {
    struct timespec rt;
    clock_gettime(CLOCK_REALTIME, &rt);
    lg("flash %u: mono %llu us realtime %lld.%06ld, push seq %u (white columns 0-%d rows 0-%d until the next latch)",
       A.flash_k++, (unsigned long long)f->t_push_us, (long long)rt.tv_sec, (long)(rt.tv_nsec / 1000), f->seq,
       A.g.cw - 1, A.dst_h - 1);
    f->flash = 0;
    A.flash_next += (uint64_t)A.flash_s * 1000000u;
}
/* front mode: the buffer is on screen, so white is written top to bottom in place, held one panel period (every
 * row white for one full scan), then the picture is drawn again. A frame line the current rows do not cover (the
 * field boundary) keeps the white until the next field's row reaches it (< 1 field). */
static void front_restore(fb_t *f) {
    if (A.pattern) { f->bar_x = -1; render(f, now_us()); }
    else { A.fr.primed = 0; front_rows(f); }
}
static void front_flash(fb_t *f) {
    uint32_t hold = A.pace.P ? A.pace.P : PC_PACE_HOLD_UNKNOWN;
    struct timespec rt;
    uint64_t t1 = now_us();
    clock_gettime(CLOCK_REALTIME, &rt);
    pc_flash_fill(&A.g, f->va);
    uint64_t t2 = now_us();
    sleep_us(hold);
    uint64_t t3 = now_us();
    front_restore(f);
    uint64_t t4 = now_us();
    lg("flash %u: mono %llu us realtime %lld.%06ld, rows 0-%d written in %llu us, held %llu us, picture back in %llu us",
       A.flash_k++, (unsigned long long)t1, (long long)rt.tv_sec, (long)(rt.tv_nsec / 1000), A.dst_h - 1,
       (unsigned long long)(t2 - t1), (unsigned long long)(t3 - t2), (unsigned long long)(t4 - t3));
    A.flash_next += (uint64_t)A.flash_s * 1000000u;
}

/* --flip (round 6, loop test): the on-screen buffer swaps its halves (or goes black/white) in place, top to bottom.
 * T0 = CLOCK_MONOTONIC before the first byte; written = time to the last byte; late = T0 - scheduled time. The
 * next flip is scheduled from this one's scheduled time: HOLD + U(0, DITHER). Panel phase = T0 - the pace grid's
 * earliest projected pop, mod P (front mode pushes once, so usually there is no pop grid: '-'). */
static void flip_do(fb_t *f) {
    uint64_t sched = A.flip_next;
    A.flip_pol = -A.flip_pol;
    uint64_t t1 = now_us();
    pc_flip_fill(&A.g, f->va, A.flip_pol, A.flip_whole, A.flip_y0, A.flip_y1, 0);     /* the band rows only */
    uint64_t t2 = now_us();
    uint32_t d = (uint32_t)(t2 - t1);
    if (A.n_flip_wr < NPOP) A.flip_wr[A.n_flip_wr++] = d;
    char ph[64];
    if (A.pace.P && A.pace.phase) {
        uint64_t P = A.pace.P, x = t1 >= A.pace.phase ? (t1 - A.pace.phase) % P : (P - (A.pace.phase - t1) % P) % P;
        snprintf(ph, sizeof ph, "%llu us of %u", (unsigned long long)x, A.pace.P);
    } else snprintf(ph, sizeof ph, "- (no pop grid)");
    /* round 8: row y of the band is written at about T0 + (y - y0) x rate (top to bottom, one pass) */
    int nr = A.flip_y1 - A.flip_y0 > 0 ? A.flip_y1 - A.flip_y0 : 1;
    lg("flip %u: mono %llu us pol %+d written %u us, late %lld us, panel phase %s, rows %d-%d at %u ns/row", A.flip_k++,
       (unsigned long long)t1, A.flip_pol, d, (long long)(t1 - sched), ph, A.flip_y0, A.flip_y1 - 1,
       (uint32_t)((uint64_t)d * 1000u / (uint32_t)nr));
    A.flip_next = pc_flip_next(sched, A.flip_hold_us, A.flip_dither_us, &A.flip_rng);
}
static void report_flip(void) {
    static uint32_t w[NPOP];
    uint32_t n = A.n_flip_wr > NPOP ? NPOP : A.n_flip_wr;
    memcpy(w, A.flip_wr, n * 4u);
    pc_sort_u32(w, (int)n);
    lg("flip: %u flips (hold %u ms + U(0, %u ms), %s), write time p50 %u p99 %u max %u us (n=%u)", A.flip_k,
       A.flip_hold_us / 1000u, A.flip_dither_us / 1000u, A.flip_whole ? "whole" : "split", pc_pct(w, (int)n, 50),
       pc_pct(w, (int)n, 99), n ? w[n - 1] : 0u, n);
}

/* --probe [path] (round 6): a separate process (copy the binary as sdr_rows_probe so pidof tells it from the writer)
 * maps the rows read only (no waiter count, so it polls every --batch-us) and logs every transition of the ROI rows
 * (plane_core.h pc_probe_*) on CLOCK_MONOTONIC, the clock of the writer's flip lines. No HAL, no display. */
#ifndef MAP_PRIVATE
#define MAP_PRIVATE 2
#endif
#ifndef MAP_ANONYMOUS
#define MAP_ANONYMOUS 0x20
#endif
static void probe_log_ev(const pc_probe_ev_t *e, uint32_t *k, const char *tag) {   /* tag " aim" before " cal" */
    lg("probe %u: mono %llu us rows %d-%d (seq %u sync %llu) pol %+d level %.1f -> %.1f, row S %.1f%s%s", (*k)++,
       (unsigned long long)(e->t_ns / 1000u), e->row, e->row + PC_PROBE_CONF - 1, e->seq, (unsigned long long)e->sync,
       e->pol, (double)e->from, (double)e->to, (double)e->s, tag, e->cal ? " cal" : "");
}
static int probe_main(void) {
    int fd = open(A.shm_path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) { lg("probe: open %s: errno %d", A.shm_path, errno); return 1; }
    off_t sz = lseek(fd, 0, SEEK_END);
    if (sz < (off_t)sizeof(sdr_rows_shm_t)) { lg("probe: %s is %ld bytes", A.shm_path, (long)sz); close(fd); return 1; }
    void *mp = mmap(0, sizeof(sdr_rows_shm_t), PROT_READ, MAP_SHARED, fd, 0);
    close(fd);
    if (mp == MAP_FAILED) { lg("probe: mmap: errno %d", errno); return 1; }
    const sdr_rows_shm_t *m = mp;
    static pc_probe_t p;
    pc_probe_ev_t ev[64];
    int h = 0;
    uint32_t k = 0;
    uint64_t t_end = g_t0 + (uint64_t)A.seconds * 1000000u, t_aim = ~0ull;
    pc_aim_s_t *ab = NULL;
    int acap = 0;
    if (A.probe_aim_s) {                       /* ~9400 ROI rows/s at 70 % of h; 15000/s of headroom */
        acap = A.probe_aim_s * 15000;
        void *q = mmap(0, (size_t)acap * sizeof(pc_aim_s_t), PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (q == MAP_FAILED) { lg("probe aim: mmap %d rows: errno %d", acap, errno); munmap(mp, sizeof(sdr_rows_shm_t)); return 1; }
        ab = q;
    }
    lg("probe: %s mapped read-only, magic %08x h %u writer_pid %u; %s, %d %% of the swing, %d rows to confirm, poll %d us",
       A.shm_path, m->magic, m->h, m->writer_pid, A.flip_whole ? "whole (row mean)" : "split (left - right)",
       PC_PROBE_PCT, PC_PROBE_CONF, A.batch_us);
    static pc_tpl_save_t ts;                   /* round 8 review: templates of the aim's height (h 0: none yet) */
    pc_hwatch_t hw = { 0, 0 };
    while (!A.stop && now_us() < t_end) {
        uint32_t mh = m->h;
        if (m->magic != SDR_ROWS_MAGIC || mh < 1 || mh > SDR_ROWS_H_MAX) { sleep_us(10000); continue; }
        pc_probe_ev_t he;
        int hs = pc_probe_h(&p, &hw, &ts, m, (int)mh, now_us() * 1000u, A.flip_whole, A.probe_roi_a, A.probe_roi_b, &he);
        if (hs == PC_H_PEND_START)
            lg("probe: h %u seen (h %d now): re-init only if it lasts %u ms, no rows read meanwhile", mh, h,
               (unsigned)(PC_PROBE_H_DEBOUNCE_NS / 1000000u));
        if (hs == PC_H_PEND_START || hs == PC_H_PEND) { sleep_us((uint64_t)A.batch_us); continue; }
        if (hs == PC_H_BLIP) {
            lg("probe: h back to %d after %llu us (blip): template %s, levels kept, the span is a hole", h,
               (unsigned long long)((he.t2_ns - hw.t) / 1000u), p.tpl ? "kept" : "none");
            lg("probe hole: mono %llu us to %llu us (%llu us without ROI rows)", (unsigned long long)(he.t_ns / 1000u),
               (unsigned long long)(he.t2_ns / 1000u), (unsigned long long)((he.t2_ns - he.t_ns) / 1000u));
        }
        if (hs >= PC_H_NEW) {
            h = p.h;
            lg("probe: h %d, ROI rows %d-%d (%d-%d %%)", h, p.r0, p.r1 - 1, A.probe_roi_a, A.probe_roi_b);
            if (hs == PC_H_NEW_KEPT) lg("probe: template kept (h %d = aim h): %d rows used", h, ts.rows_used);
            if (hs == PC_H_NEW_DROPPED)
                lg("probe: template dropped (h %d, aim h %d): halves detector until h %d returns", h, ts.h, ts.h);
            if (ab) { p.ab = ab; p.acap = acap; t_aim = now_us() + (uint64_t)A.probe_aim_s * 1000000u;
                      lg("probe aim: storing ROI rows for %d s (cap %d rows), mono %llu us to %llu us", A.probe_aim_s, acap,
                         (unsigned long long)(t_aim - (uint64_t)A.probe_aim_s * 1000000u), (unsigned long long)t_aim); }
        }
        int n = pc_probe_pass(&p, m, ev, 64);
        if (p.ab && now_us() >= t_aim) {
            static pc_probe_ev_t ea[512];
            pc_aim_rep_t rp;
            int na = pc_aim_finish(&p, &rp, ea, 512);
            lg("probe aim: %d rows stored, ROI %d rows, template rows used %d (swing >= %.0f), swinging > 60 codes %d, "
               "swing p50 %.1f max %.1f codes; %d aim events (replayed)", rp.n, rp.rows_roi, rp.rows_used,
               (double)PC_PROBE_SWING, rp.rows_60, (double)rp.swing_p50, (double)rp.swing_max, na);
            for (int r = p.r0; r < p.r1; r++)
                if (p.tuse[r]) lg("probe aim row %d: swing %.1f", r, (double)p.swing[r]);
            for (int i = 0; i < na; i++) probe_log_ev(&ea[i], &k, " aim");
            munmap(ab, (size_t)acap * sizeof(pc_aim_s_t)); ab = NULL;
            pc_tpl_save(&p, &ts);
            lg("probe: template saved for h %d (%d rows used): kept over height blips < %u ms, restored when h %d returns",
               ts.h, ts.rows_used, (unsigned)(PC_PROBE_H_DEBOUNCE_NS / 1000000u), ts.h);
        }
        for (int i = 0; i < n; i++) {
            if (ev[i].kind == 1)
                lg("probe hole: mono %llu us to %llu us (%llu us without ROI rows)", (unsigned long long)(ev[i].t_ns / 1000u),
                   (unsigned long long)(ev[i].t2_ns / 1000u), (unsigned long long)((ev[i].t2_ns - ev[i].t_ns) / 1000u));
            else probe_log_ev(&ev[i], &k, "");
        }
        sleep_us((uint64_t)A.batch_us);
    }
    lg("probe: %u transitions, %u holes, %u ROI rows read, %u torn", p.events, p.holes, p.rows, p.torn);
    munmap(mp, sizeof(sdr_rows_shm_t));
    return 0;
}

/* ---------------------------------------------------------------- stats */
static void report_pop(const char *when) {
    static uint32_t iv[NPOP], lat[NPOP], age[NPOP];
    uint32_t n = __atomic_load_n(&A.n_iv, __ATOMIC_ACQUIRE), nl = __atomic_load_n(&A.n_lat, __ATOMIC_ACQUIRE);
    if (n > NPOP) n = NPOP;
    if (nl > NPOP) nl = NPOP;
    uint32_t na = A.n_age > NPOP ? NPOP : A.n_age;
    memcpy(iv, A.pop_iv, n * 4u); memcpy(lat, A.pop_lat, nl * 4u); memcpy(age, A.age_us, na * 4u);
    __atomic_store_n(&A.n_iv, 0, __ATOMIC_RELEASE); __atomic_store_n(&A.n_lat, 0, __ATOMIC_RELEASE); A.n_age = 0;
    pc_sort_u32(iv, (int)n); pc_sort_u32(lat, (int)nl); pc_sort_u32(age, (int)na);
    uint64_t sum = 0;
    for (uint32_t i = 0; i < n; i++) sum += iv[i];
    lg("pop[%s]: n=%u period mean %.3f ms p1 %.3f p50 %.3f p99 %.3f max %.3f (jitter p99-p1 %.3f ms) | push->pop p50 %.2f "
       "p95 %.2f ms | row age at push p50 %.2f p95 %.2f ms (n=%u) | pushed %u popped %u reclaimed %u push_err %u | "
       "grid P %u us: k=1 %u k>1 %u off %u, folded period %.3f ms, backlog skips %u",
       when, n, n ? sum / (double)n / 1000.0 : 0.0, pc_pct(iv, (int)n, 1) / 1000.0, pc_pct(iv, (int)n, 50) / 1000.0,
       pc_pct(iv, (int)n, 99) / 1000.0, n ? iv[n - 1] / 1000.0 : 0.0,
       (pc_pct(iv, (int)n, 99) - pc_pct(iv, (int)n, 1)) / 1000.0, pc_pct(lat, (int)nl, 50) / 1000.0,
       pc_pct(lat, (int)nl, 95) / 1000.0, pc_pct(age, (int)na, 50) / 1000.0, pc_pct(age, (int)na, 95) / 1000.0, na,
       A.pushed, A.popped, A.reclaimed, A.push_err, A.pace.P, A.pace.k1, A.pace.kn, A.pace.off,
       A.pace.fold_n ? A.pace.fold_sum / (double)A.pace.fold_n / 1000.0 : 0.0, A.pace.late);
    A.pace.k1 = A.pace.kn = A.pace.off = 0; A.pace.fold_sum = 0; A.pace.fold_n = 0;
}

/* ---------------------------------------------------------------- panel period (C3) */
#ifndef PROC_TIMING_PATH
#define PROC_TIMING_PATH "/proc/display/timing"
#endif
/* --panel-us U > 0: U; --panel-us 0: measure from the pops; default: the active mode of the first VOP in
 * /proc/display/timing, else measure. --dry-run: the model panel runs at --panel-us (default 9992). Returns P or 0. */
static uint32_t panel_period(void) {
    if (A.dry) {
        if (A.panel_us > 0) g_dry_P = (uint32_t)A.panel_us;
        lg("panel: dry-run model latch every %u us; pacing %s", g_dry_P, A.panel_us == 0 ? "measures it from the pops"
                                                                                      : "uses it");
        return A.panel_us == 0 ? 0 : g_dry_P;
    }
    if (A.panel_us > 0) { lg("panel: period %d us (--panel-us)", A.panel_us); return (uint32_t)A.panel_us; }
    if (A.panel_us == 0) { lg("panel: period measured from the pop grid (--panel-us 0)"); return 0; }
    static char txt[8192];
    const char *path = PROC_TIMING_PATH;
    int fd = open(path, O_RDONLY | O_CLOEXEC), n = 0, vop = 0;
    if (fd >= 0) {
        for (int r; n < (int)sizeof txt - 1 && (r = (int)read(fd, txt + n, sizeof txt - 1 - (size_t)n)) > 0;) n += r;
        close(fd);
    }
    while (vop < MAX_VOP - 1 && !(A.vops & (1 << vop))) vop++;
    uint32_t P = 0;
    uint64_t uhz = 0;
    if (pc_parse_timing(txt, (size_t)n, vop, &P, &uhz) == 0) {
        lg("panel: vop %d active mode %llu.%06llu Hz -> period %u us (read from %s)", vop,
           (unsigned long long)(uhz / 1000000u), (unsigned long long)(uhz % 1000000u), P, path);
        return P;
    }
    lg("panel: no active mode for vop %d in %s (%s, %d bytes): period measured from the pop grid", vop, path,
       fd < 0 ? "not readable" : "not found", n);
    return 0;
}

/* ---------------------------------------------------------------- blending state (C5) */
#ifndef PROC_PLANE_PATH
#define PROC_PLANE_PATH "/proc/display/plane"
#endif
/* plane 4's blending per VOP before we touch it; not found: order 0 alpha 0, the state seen on 2026-12-08 */
static void blend_start_read(void) {
    static char txt[16384];
    const char *path = PROC_PLANE_PATH;
    int fd = open(path, O_RDONLY | O_CLOEXEC), n = 0;
    if (fd >= 0) {
        for (int r; n < (int)sizeof txt - 1 && (r = (int)read(fd, txt + n, sizeof txt - 1 - (size_t)n)) > 0;) n += r;
        close(fd);
    }
    for (int vop = 0; vop < MAX_VOP; vop++) {
        if (!(A.vops & (1 << vop))) continue;
        pc_blend_t *s = &A.blend0[vop];
        if (pc_parse_blend(txt, (size_t)n, vop, PLANE_VIDEO0, s) == 0 && !s->disabled)
            lg("blending at start: vop %d plane %d order %d alpha %d alg %d pos %d-%d (read from %s)", vop, PLANE_VIDEO0,
               s->order, s->alpha, s->alg, s->h, s->v, path);
        else {
            memset(s, 0, sizeof *s);
            lg("blending at start: vop %d plane %d %s in %s (%d bytes): restore uses order 0 alpha 0", vop, PLANE_VIDEO0,
               fd < 0 ? "not readable" : "not found or disabled", path, n);
        }
        if (A.restore_order >= 0) {
            lg("blending restore target: order %d (--restore-order, instead of %d)", A.restore_order, s->order);
            s->order = A.restore_order;
        }
    }
}
/* set plane i back to its start state just before its release; release then resets pos and alpha, the order stays */
static void blend_restore(int i) {
    const pc_blend_t *s = &A.blend0[A.vop_of[i]];
    disp_blend_t b;
    memset(&b, 0, sizeof b);
    b.enable = 1; b.glb_alpha_en = s->alpha >= 0; b.glb_alpha_val = s->alpha >= 0 ? (uint32_t)s->alpha : 0;
    b.alg = (uint8_t)s->alg; b.order = (uint8_t)s->order; b.hoffset = s->h; b.voffset = s->v;
    int r = A.H.blending_set(A.disp[i], A.plane[i], &b);
    HAL(r, "plane_blending_set restore(#%d, plane %d, order %d -> %d, alpha 255 -> %d, pos +%d+%d)", i, A.plane[i],
        A.order, s->order, s->alpha, s->h, s->v);
}

/* ---------------------------------------------------------------- tear check by writeback (round 5 step 2) */
#ifndef PROC_TESTCMD_PATH
#define PROC_TESTCMD_PATH "/proc/display/testcmd"
#endif
#define WRB_BYTES ((size_t)PANEL_W * PANEL_H * 4u)
/* Plane 7 (wrb) holds the composed VOP output only while DJI's LcdcWBSource (libOmxLcdcWBSource.so,
 * OMX.dji.video_reader.lcdc: aquire_plane + push_frame of empty buffers + frame-cycle callback) feeds it; the plane
 * belongs to another process ("used by pid 976"), so we cannot start writeback ourselves. Dump only while
 * /proc/display/plane says "actually enabled" (else the dump is a stale buffer, hardware 2026-12-08), through the
 * testcmd the RUNBOOK uses by adb. The dump is BGRx 1920x1080; our plane sits at +hoff+voff. Blocks the loop for the
 * dump (the HAL repeats the last frame meanwhile). */
static void wrb_dump(int k) {
    static char txt[16384];
    int fd = open(PROC_PLANE_PATH, O_RDONLY | O_CLOEXEC), n = 0, vop = A.vop_of[0];
    if (fd >= 0) {
        for (int r; n < (int)sizeof txt - 1 && (r = (int)read(fd, txt + n, sizeof txt - 1 - (size_t)n)) > 0;) n += r;
        close(fd);
    }
    int st = pc_parse_wrb(txt, (size_t)n, vop);
    if (st != 1 || A.dry) {
        A.wrb_skip++;
        lg("wrb dump %d: vop %d plane 7 writeback %s in %s: a dump would be a stale buffer, skipped", k, vop,
           A.dry ? "(dry-run)" : st == 0 ? "actually disabled" : "status not found", PROC_PLANE_PATH);
        return;
    }
    char path[256], cmd[320];
    snprintf(path, sizeof path, "%s/sdr_wrb_%d.bin", A.dump_dir, k);
    unlink(path);
    int cn = snprintf(cmd, sizeof cmd, "dumpframe,vop=%d,plane=7,num=1,path=%s\n", vop, path);
    uint64_t t1 = now_us();
    uint32_t pushed = A.pushed;
    fd = open(PROC_TESTCMD_PATH, O_WRONLY | O_CLOEXEC);
    int wr = fd >= 0 ? (int)write(fd, cmd, (size_t)cn) : -1, er = errno;
    if (fd >= 0) close(fd);
#ifdef PLANE_HOST_TEST
    fk_wrb_dump(path);
#endif
    off_t sz = 0;
    for (int i = 0; i < 250 && sz < (off_t)WRB_BYTES; i++) {     /* up to 0.5 s for the file */
        int df = open(path, O_RDONLY | O_CLOEXEC);
        if (df >= 0) { sz = lseek(df, 0, SEEK_END); close(df); }
        if (sz < (off_t)WRB_BYTES) sleep_us(2000);
    }
    uint64_t t2 = now_us();
    void *p = MAP_FAILED;
    if (wr > 0 && sz >= (off_t)WRB_BYTES) {
        int df = open(path, O_RDONLY | O_CLOEXEC);
        if (df >= 0) { p = mmap(0, WRB_BYTES, PROT_READ, MAP_SHARED, df, 0); close(df); }
    }
    if (p == MAP_FAILED) {
        A.wrb_fail++;
        lg("wrb dump %d: no dump (testcmd write %d errno %d, %s %ld bytes after %llu ms)", k, wr, er, path, (long)sz,
           (unsigned long long)((t2 - t1) / 1000u));
        return;
    }
    pc_view_t v = { (const uint8_t *)p, WRB_BYTES, PANEL_W * 4, 4, A.hoff, A.voff };
    uint32_t ft = 0, fb = 0;
    int rt = pc_tc_read(&v, PC_TC_Y0, &ft), rb = pc_tc_read(&v, pc_tc_ybot(&A.g), &fb);
    pc_seg_t sg[4];
    int ns = pc_bar_segments(&v, A.g.top, A.g.bot, A.g.dst_w, 128, sg, 4), sl = 0;
    munmap(p, WRB_BYTES);
    char segs[256];
    segs[0] = 0;
    for (int i = 0; i < ns && i < 4 && sl < 200; i++)
        sl += snprintf(segs + sl, sizeof segs - (size_t)sl, "%s x %d..%d rows %d-%d", i ? ";" : "", sg[i].xa, sg[i].xb,
                       sg[i].y0, sg[i].y1 - 1);
    const char *verdict = rt || rb ? "NO CODE (our plane not on screen, or a stale buffer)"
                        : ft != fb || ns != 1 ? "TORN" : "STRAIGHT";
    if (rt || rb) A.wrb_nocode++; else if (ft != fb || ns != 1) A.wrb_torn++; else A.wrb_straight++;
    lg("wrb dump %d: at %llu ms (pushed %u), file after %llu ms: frame code top %d:%u bottom %d:%u, bar %d segment(s):%s"
       " -> %s", k, (unsigned long long)((t1 - g_t0) / 1000u), pushed, (unsigned long long)((t2 - t1) / 1000u), rt, ft,
       rb, fb, ns, segs, verdict);
}

/* ---------------------------------------------------------------- cleanup */
static void cleanup(const char *why) {
    if (__atomic_exchange_n(&A.cleaned, 1, __ATOMIC_ACQ_REL)) return;
    lg("cleanup (%s): pushed %u popped %u reclaimed %u stale %u push_err %u unknown_pops %u rows_applied %llu "
       "fields deferred %u resync %u", why, A.pushed, A.popped, A.reclaimed, A.stale_reclaim, A.push_err, A.pop_unknown,
       (unsigned long long)A.rows_applied, A.ft.deferred, A.ft.resync);
    gui_hide_end();             /* first: a hang in the HAL teardown below must not keep the GUI hidden */
    int released = 0;
    for (int i = 0; i < A.nvop; i++) {
        if (!A.plane_held[i]) continue;
        blend_restore(i);                                   /* C5: the order survives release_plane */
        int r = A.H.release_plane(A.disp[i], A.plane[i]);
        HAL(r, "display_release_plane(#%d, plane %d)", i, A.plane[i]);
        A.plane_held[i] = 0;
        released += r == 0;
    }
    /* C1 (hardware 2026-12-08): duss_hal_display_close crashes after the last release_plane (its ops pointer is NULL,
     * libduml_hal +4). The release is the only HAL teardown: no display_close, mem_free, device_stop or device_close;
     * main() _exits and the kernel closes the display, ION and dji_display handles (kill -9 proved it frees plane 4). */
    lg("hal teardown: %d plane(s) released; display_close / mem_free / device_close skipped, exit closes the handles",
       released);
    A.nvop = 0;
}

static void on_stop(int sig) { A.stop = sig; }

/* Crash signals and the hard watchdog (SIGALRM), as natartos on_crash: async-signal-safe calls only and no HAL call
 * (the main thread may be stuck inside the HAL holding its locks, so any teardown here could hang for good; under
 * signal() a second SIGALRM is blocked inside this handler, so no alarm could end that hang). Releases the GUI-hide
 * lease only if this process holds it, then dies: _exit(3) for the watchdog, else the signal's default action. */
static void put_str(char *b, int *n, const char *s) { while (*s && *n < 150) b[(*n)++] = *s++; }
static void on_fatal(int sig) {
    int fd = __atomic_exchange_n(&A.hide_fd, -1, __ATOMIC_ACQ_REL);
    if (fd >= 0) { unlink(HIDE_PATH); close(fd); }
    char b[160], d[12];
    int n = 0, k = 0;
    unsigned v = (unsigned)sig;
    do { d[k++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    put_str(b, &n, "sdr_plane_out: fatal signal ");
    while (k) b[n++] = d[--k];
    put_str(b, &n, sig == SIGALRM ? " (hard watchdog)" : " (crash)");
    put_str(b, &n, fd >= 0 ? ": gui-hide lease released, no HAL teardown, exiting\n" : ": no HAL teardown, exiting\n");
    (void)!write(2, b, (size_t)n);
    if (A.logfd >= 0) (void)!write(A.logfd, b, (size_t)n);
    if (sig == SIGALRM) _exit(3);
    signal(sig, SIG_DFL);
    unsigned long set = 1ul << (sig - 1);
    syscall(NR_rt_sigprocmask, SIG_UNBLOCK, &set, 0, sizeof set);   /* signal() blocks sig in its own handler */
    raise(sig);
    _exit(128 + sig);
}

/* ---------------------------------------------------------------- main */
static void usage(void) {
    dprintf(2,
        "usage: sdr_plane_out (--pattern | --shm [path]) [options]   (--shm default " SDR_ROWS_PATH ")\n"
        "  --front             push one buffer once, then draw into it in place (T7)\n"
        "  --fsync             with --shm: one buffer per field, pushed when the rest of the field arrives before the\n"
        "                      scan (no tear; +5 ms mean row age vs --front; needs --bufs >= 3, default 4)\n"
        "  --log-pop           pop period / jitter, push->pop, row age, every 2 s and at exit\n"
        "  --seconds N         watchdog, default 30 (1..3600)\n"
        "  --vops M            VOP mask, default 1 (VOP0 drives both eyes); 3 = both VOPs\n"
        "  --size WxH          plane image, default 1440x1080, centred (no hardware scaler)\n"
        "  --bufs N            frame buffers, default 4 (2..8); a popped buffer is reused only after one panel period\n"
        "  --margin-us U       push this long before the predicted latch, default 3000\n"
        "  --panel-us U        panel latch period (default: active mode in /proc/display/timing; 0 = measure from\n"
        "                      the pops); --dry-run: the model's latch, default 9992 (100.08 Hz)\n"
        "  --batch-us U        shm: max wait per poll in push mode, default 1000 (front mode waits per row)\n"
        "  --sync DIR          duss_hal_mem_sync(buf, DIR) before each push (default: none)\n"
        "  --no-gui-hide       skip the fb_gui_hide handshake\n"
        "  --ts zero|now       frame timestamp field (+0x30), default zero\n"
        "  --no-desc-valid     leave descriptor +0x50/+0x6c at 0 (as natartos allocates them)\n"
        "  --bar-speed PX      pattern bar speed px/s, default 960; --bar-w PX default 48\n"
        "  --order N           blending order of plane 4 while running, default 2 (above the GUI gfx0; 0 = below)\n"
        "  --restore-order N   order to set before the release instead of the one read at start (recovery)\n"
        "  --log FILE          also append the log to FILE (--flip, --probe: FILE is emptied at start)\n"
        "  --tearcheck         pattern: frame number code at the top-left (first write) and bottom-left (last write)\n"
        "  --wrb-dump N        pattern + tearcheck: N plane-7 writeback dumps (only while DJI's writeback runs), each\n"
        "                      checked: both codes equal and one bar span over all rows = STRAIGHT (0..20)\n"
        "  --dump-dir D        where the dumps go, default /data/local/tmp/odji\n"
        "  --ruler             right 64 columns: fixed scale of 20 white/black bands (54 rows each at 1080 rows); the\n"
        "                      picture is scaled into the columns left of it\n"
        "  --flash N           every N s (1..60) white over the picture for one panel period (GoPro glass-to-glass);\n"
        "                      each logged as 'flash k: mono T us realtime S.uuuuuu, ...'\n"
        "  --flip H,D[,whole]  with --front, instead of --pattern/--shm (loop test): halves of [0, cw) swap (whole:\n"
        "                      black/white) every H ms + U(0, D ms); logged as 'flip k: mono T0 us pol +-1 written D us'\n"
        "  --flip-band A,B     only rows A-B %% of the height flip (default 40,60 split, 0,100 whole); the rest grey\n"
        "  --probe [path]      rows probe, own process, shm read only: 'probe k: mono T1 us rows ...' per transition of\n"
        "                      ROI rows 35-65 %%; --probe-whole for --flip ...,whole; polls every --batch-us\n"
        "  --probe-roi A,B     (round 8) probe ROI rows A-B %% of h (default 35,65; aim runs use 15,85)\n"
        "  --probe-aim S       (round 8) first S s (1..60) store the ROI rows, then learn a column template per row\n"
        "                      (writer --flip 500,0 meanwhile), replay them ('... aim' events), detect with it after\n"
        "  --flip-static       (round 8) with --flip: show the pol +1 fill (aim pattern) and never flip\n"
        "  --dry-run           no HAL, no display: memory buffers + simulated 100 Hz pops\n");
}

/* C2: no core dumps. On the goggles core_pattern is /blackbox/system/coredump/flight%n.core (DJI flight logs, 91 %
 * full) and ulimit -c is unlimited. Soft and hard RLIMIT_CORE 0 through prlimit64 (no new libc import). */
static long g_core_rc = -1;
static void core_off(void) {
    uint64_t z[2] = { 0, 0 };
    g_core_rc = syscall(NR_prlimit64, 0, RLIMIT_CORE, z, 0);
}

int main(int argc, char **argv) {
    core_off();                                             /* first thing (C2) */
    g_t0 = now_us();
    A.logfd = -1; A.hide_fd = -1; A.seconds = 30; A.vops = 1; A.dst_w = 1440; A.dst_h = 1080; A.nbuf = 4;
    A.margin_us = 3000; A.batch_us = 1000; A.sync_dir = -1; A.gui_hide = 1; A.desc_valid = 1; A.bar_speed = 960;
    A.bar_w = 48; A.order = 2; A.restore_order = -1; A.panel_us = -1;
    int mode = 0;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : 0;
        if (!strcmp(a, "--pattern")) { A.pattern = 1; mode++; }
        else if (!strcmp(a, "--shm")) { mode++; A.shm_path = SDR_ROWS_PATH; if (v && v[0] != '-') { A.shm_path = v; i++; } }
        else if (!strcmp(a, "--front")) A.front = 1;
        else if (!strcmp(a, "--log-pop")) A.log_pop = 1;
        else if (!strcmp(a, "--dry-run")) A.dry = 1;
        else if (!strcmp(a, "--no-gui-hide")) A.gui_hide = 0;
        else if (!strcmp(a, "--no-desc-valid")) A.desc_valid = 0;
        else if (v && !strcmp(a, "--seconds")) { A.seconds = atoi(v); i++; }
        else if (v && !strcmp(a, "--vops")) { A.vops = atoi(v); i++; }
        else if (v && !strcmp(a, "--bufs")) { A.nbuf = atoi(v); i++; }
        else if (v && !strcmp(a, "--margin-us")) { A.margin_us = atoi(v); i++; }
        else if (v && !strcmp(a, "--panel-us")) { A.panel_us = atoi(v); i++; }
        else if (v && !strcmp(a, "--batch-us")) { A.batch_us = atoi(v); i++; }
        else if (v && !strcmp(a, "--sync")) { A.sync_dir = atoi(v); i++; }
        else if (v && !strcmp(a, "--bar-speed")) { A.bar_speed = atoi(v); i++; }
        else if (v && !strcmp(a, "--bar-w")) { A.bar_w = atoi(v); i++; }
        else if (v && !strcmp(a, "--log")) { A.log_path = v; i++; }
        else if (!strcmp(a, "--tearcheck")) A.tearcheck = 1;
        else if (v && !strcmp(a, "--wrb-dump")) { A.wrb_n = atoi(v); A.tearcheck = 1; i++; }
        else if (v && !strcmp(a, "--dump-dir")) { A.dump_dir = v; i++; }
        else if (!strcmp(a, "--ruler")) A.ruler = 1;
        else if (!strcmp(a, "--fsync")) A.fsync = 1;
        else if (v && !strcmp(a, "--flash")) { A.flash_s = atoi(v); i++; }
        else if (v && !strcmp(a, "--flip")) {             /* HOLD_MS,DITHER_MS[,whole] */
            char *e; A.flip = 1; mode++; i++;
            A.flip_hold_us = (uint32_t)strtol(v, &e, 10) * 1000u;
            if (*e == ',') A.flip_dither_us = (uint32_t)strtol(e + 1, &e, 10) * 1000u;
            if (*e == ',' && !strcmp(e + 1, "whole")) A.flip_whole = 1;
            else if (*e) A.flip_hold_us = 0;                /* -> usage */
        }
        else if (v && !strcmp(a, "--flip-band")) {        /* A,B percent of the rows (round 7) */
            char *e; A.flip_band_set = 1; A.flip_band_a = (int)strtol(v, &e, 10); A.flip_band_b = *e == ',' ? (int)strtol(e + 1, &e, 10) : -1;
            if (*e) A.flip_band_b = -1;                     /* -> usage */
            i++;
        }
        else if (!strcmp(a, "--probe")) { A.probe = 1; mode++; A.shm_path = SDR_ROWS_PATH; if (v && v[0] != '-') { A.shm_path = v; i++; } }
        else if (!strcmp(a, "--probe-whole")) A.flip_whole = 1;
        else if (!strcmp(a, "--flip-static")) A.flip_static = 1;          /* round 8: aim pattern, no flips */
        else if (v && !strcmp(a, "--probe-aim")) { A.probe_aim_s = atoi(v); i++; if (A.probe_aim_s < 1 || A.probe_aim_s > 60) A.probe_aim_s = -1; }
        else if (v && !strcmp(a, "--probe-roi")) {        /* A,B percent of h (round 8) */
            char *e; A.probe_roi_set = 1; i++; A.probe_roi_a = (int)strtol(v, &e, 10);
            A.probe_roi_b = *e == ',' ? (int)strtol(e + 1, &e, 10) : -1;
            if (*e) A.probe_roi_b = -1;
        }
        else if (v && !strcmp(a, "--order")) { A.order = atoi(v); i++; }
        else if (v && !strcmp(a, "--restore-order")) { A.restore_order = atoi(v); i++; }
        else if (v && !strcmp(a, "--ts")) { A.ts_mode = !strcmp(v, "now"); i++; }
        else if (v && !strcmp(a, "--size")) {
            char *e; A.dst_w = (int)strtol(v, &e, 10); A.dst_h = *e == 'x' ? (int)strtol(e + 1, 0, 10) : 0; i++;
        } else { usage(); return 2; }
    }
    if (mode != 1 || A.seconds < 1 || A.seconds > 3600 || A.vops < 1 || A.vops > 3 || A.nbuf < 2 || A.nbuf > MAX_BUF ||
        A.dst_w < 640 || A.dst_w > PANEL_W || (A.dst_w & 1) || A.dst_h < (int)SDR_ROWS_H_MAX || A.dst_h > PANEL_H ||
        (A.dst_h & 1) || A.bar_w < 2 || A.bar_w >= A.dst_w || A.margin_us < 0 || A.margin_us > 9000 ||
        A.order < 0 || A.order > 2 || A.restore_order < -1 || A.restore_order > 2 ||     /* order 3: HAL -1001 */
        (A.panel_us > 0 && (A.panel_us < 5000 || A.panel_us > 40000 || A.margin_us >= A.panel_us)) || A.panel_us < -1 ||
        (A.tearcheck && !A.pattern) || A.wrb_n < 0 || A.wrb_n > 20 || A.flash_s < 0 || A.flash_s > 60 ||
        (A.ruler && A.bar_w >= A.dst_w - PC_RULER_W) ||
        (A.flip && (!A.front || A.flash_s || A.tearcheck || A.flip_hold_us < 20000u || A.flip_hold_us > 5000000u ||
                    A.flip_dither_us > 1000000u)) ||
        (A.flip_band_set && (!A.flip || A.flip_band_a < 0 || A.flip_band_b > 100 || A.flip_band_b - A.flip_band_a < 5)) ||
        (A.probe && (A.front || A.flash_s || A.batch_us < 100 || A.batch_us > 20000)) ||
        (A.flip_static && !A.flip) ||
        (A.fsync && (!A.shm_path || A.pattern || A.front || A.flip || A.probe || A.flash_s || A.tearcheck || A.nbuf < 3)) || A.probe_aim_s < 0 || (A.probe_aim_s && !A.probe) ||
        (A.probe_roi_set && (!A.probe || A.probe_roi_a < 0 || A.probe_roi_b > 100 || A.probe_roi_b - A.probe_roi_a < 10))) {
        usage();
        return 2;
    }
    if (!A.probe_roi_set) { A.probe_roi_a = 35; A.probe_roi_b = 65; }
    if (A.flip && !A.flip_band_set) { A.flip_band_a = A.flip_whole ? 0 : 40; A.flip_band_b = A.flip_whole ? 100 : 60; }
    /* round 7: the loop-test logs (--flip, --probe) start empty each run (r9c: 282 flips of two runs in one file) */
    if (A.log_path) A.logfd = open(A.log_path, O_WRONLY | O_CREAT | (A.flip || A.probe ? O_TRUNC : O_APPEND) | O_CLOEXEC, 0644);
    const char *td = getenv("EYEPIECE_TMP");
    snprintf(g_hide_path, sizeof g_hide_path, "%s/fb_gui_hide", td && *td ? td : "/data/local/tmp");
    snprintf(g_hidden_path, sizeof g_hidden_path, "%s/fb_gui_hidden", td && *td ? td : "/data/local/tmp");
    HIDE_PATH = g_hide_path; HIDDEN_PATH = g_hidden_path;

    signal(SIGINT, on_stop); signal(SIGTERM, on_stop); signal(SIGHUP, on_stop); signal(SIGPIPE, SIG_IGN);
    signal(SIGSEGV, on_fatal); signal(SIGBUS, on_fatal); signal(SIGILL, on_fatal); signal(SIGFPE, on_fatal);
    signal(SIGABRT, on_fatal); signal(SIGALRM, on_fatal); signal(SIGTRAP, on_fatal); signal(SIGSYS, on_fatal);
    alarm((unsigned)A.seconds + 5);                         /* hard backstop behind the soft deadline */
    if (A.probe) {                                          /* round 6: rows probe, own process, no HAL */
        int prc = probe_main();
        lg("exit %d", prc);
        if (A.logfd >= 0) close(A.logfd);
        _exit(prc);
    }

    lg("sdr_plane_out: mode %s%s%s, %d s, vops 0x%x, %dx%d, %d bufs, margin %d us, pid %d, core dumps %s",
       A.flip ? "flip" : A.pattern ? "pattern" : "shm", A.front ? "+front" : A.fsync ? "+fsync" : "", A.dry ? " DRY-RUN (no HAL)" : "", A.seconds, A.vops,
       A.dst_w, A.dst_h, A.front ? 1 : A.nbuf, A.margin_us, (int)getpid(),
       g_core_rc == 0 ? "off (RLIMIT_CORE 0/0)" : "NOT off (prlimit64 failed)");
    if (A.shm_path && shm_open_map()) { lg("exit: no shm"); return 1; }
    pc_pace_init(&A.pace, panel_period(), (uint32_t)A.margin_us);   /* before any HAL call (C3) */

    int rc = 1;
    if (!A.dry) blend_start_read();                         /* before any HAL call touches plane 4 (C5) */
    if (!A.dry && hal_open()) goto out;
    if (fb_alloc_all(A.front ? 1 : A.nbuf)) goto out;
    if (A.dry) A.nvop = 1;
    else if (disp_open_all()) { lg("no VOP plane acquired"); goto out; }
    if (A.gui_hide && !A.dry) gui_hide_begin();
    A.hoff = ((PANEL_W - A.dst_w) / 2) & ~1; A.voff = ((PANEL_H - A.dst_h) / 2) & ~1;      /* as disp_open_all() */
    if (!A.dump_dir) A.dump_dir = "/data/local/tmp/odji";
    if (A.tearcheck) {
        A.g.bot = pc_tc_ybot(&A.g) - PC_TC_Y0;
        lg("tearcheck: frame code rows %d-%d and %d-%d (%d cells of %d px from x %d), bar rows %d-%d; %d writeback "
           "dump(s) to %s", PC_TC_Y0, PC_TC_Y0 + PC_TC_CELL - 1, pc_tc_ybot(&A.g), pc_tc_ybot(&A.g) + PC_TC_CELL - 1,
           PC_TC_CELLS, PC_TC_CELL, PC_TC_X0, A.g.top, A.g.bot - 1, A.wrb_n, A.dump_dir);
    }
    if (A.ruler)
        lg("ruler: columns %d-%d, %d bands of %d rows (white first); picture in columns 0-%d", A.g.cw, A.dst_w - 1,
           PC_RULER_BANDS, A.dst_h / PC_RULER_BANDS, A.g.cw - 1);
    if (A.flash_s) {
        A.flash_next = g_t0 + (uint64_t)A.flash_s * 1000000u;
        lg("flash: every %d s, %s", A.flash_s, A.front ? "white written in place top to bottom, held one panel period"
                                                      : "one white buffer pushed (on screen until the next latch)");
    }
    if (A.flip) {
        A.flip_pol = 1;                                     /* the first fill (before the one push) is pol +1 */
        A.flip_rng = (uint32_t)now_us() | 1u;
        A.flip_y0 = A.dst_h * A.flip_band_a / 100; A.flip_y1 = A.dst_h * A.flip_band_b / 100;
        lg("flip: hold %u ms + U(0, %u ms), %s, seed %u; [0, %d) x rows %d-%d (band %d-%d %%, %d bytes) rewritten in place "
           "top to bottom per flip; rows outside grey %d (written once)", A.flip_hold_us / 1000u, A.flip_dither_us / 1000u,
           A.flip_whole ? "whole black/white" : "split (left/right halves swap)", A.flip_rng, A.g.cw, A.flip_y0,
           A.flip_y1 - 1, A.flip_band_a, A.flip_band_b, A.g.cw * (A.flip_y1 - A.flip_y0), PC_GREY);
        A.flip_next = pc_flip_next(now_us() + 500000u, A.flip_hold_us, A.flip_dither_us, &A.flip_rng);
        if (A.flip_static) { A.flip_next = ~0ull; lg("flip: --flip-static: aim pattern (the pol +1 fill), no flips"); }
    }
    A.wrb_next = g_t0 + 1000000u;
    A.wrb_gap = A.wrb_n ? (uint64_t)(A.seconds > 2 ? A.seconds - 2 : 1) * 1000000u / (uint64_t)A.wrb_n : 0;
    if (A.wrb_gap < 200000u) A.wrb_gap = 200000u;

    uint64_t t_end = g_t0 + (uint64_t)A.seconds * 1000000u, next_report = now_us() + 2000000u, next_freport = next_report;
    uint32_t seen = A.m ? A.m->write_seq - 1u : 0, last_pop_seen = 0, P_seen = A.pace.P;
    uint64_t retry_at = 0;
    fb_t *target = A.front ? &A.fb[0] : 0;

    if (A.front) {                                          /* T7: one push, then draw in place */
        render(target, now_us());
        if (push(target)) { lg("front: first push failed"); goto out; }
        lg("front: buffer pushed once; drawing in place from now on");
    }
    while (!A.stop) {
        uint64_t t = now_us();
        if (t >= t_end) { lg("watchdog: %d s reached", A.seconds); break; }
        if (A.dry) dry_tick();
        if (A.log_pop && t >= next_report) { report_pop("2s"); next_report = t + 2000000u; }
        if (A.wrb_k < A.wrb_n && t >= A.wrb_next && A.pushed) {
            wrb_dump(A.wrb_k++);
            A.wrb_next = now_us() + A.wrb_gap;
            continue;
        }
        if (A.front && A.flip) {
            uint32_t np = __atomic_load_n(&A.popped, __ATOMIC_ACQUIRE);
            uint64_t lp = __atomic_load_n(&A.last_pop_us, __ATOMIC_ACQUIRE);
            if (np != last_pop_seen && lp) {                /* phase for the flip log, if the VOP ever pops */
                last_pop_seen = np;
                pc_pace_pop(&A.pace, lp, __atomic_load_n(&A.last_pop_aimed, __ATOMIC_ACQUIRE));
            }
            if (t >= A.flip_next) { flip_do(target); continue; }
            uint64_t w = A.flip_next - t;
            sleep_us(w > 2000u ? 2000u : w);
            continue;
        }
        if (A.fsync) {
            if (shm_wait(&seen, (uint64_t)A.batch_us)) fsync_step();
            if (t >= next_freport) { report_fsync("2s"); next_freport = t + 2000000u; }
            continue;
        }
        if (A.front) {
            if (A.flash_s && t >= A.flash_next) { front_flash(target); continue; }
            if (A.m) { if (shm_wait(&seen, (uint64_t)A.batch_us)) render(target, now_us()); }
            else { render(target, t); sleep_us(1000); }
            if (A.m && t >= next_freport) { report_front("2s"); next_freport = t + 2000000u; }
            continue;
        }
        /* C3 push pacing: one push per panel latch, A.margin_us before it (plane_core.h pc_pace_t) */
        uint32_t np = __atomic_load_n(&A.popped, __ATOMIC_ACQUIRE);
        uint64_t lp = __atomic_load_n(&A.last_pop_us, __ATOMIC_ACQUIRE);
        if (np != last_pop_seen && lp) {
            last_pop_seen = np;
            pc_pace_pop(&A.pace, lp, __atomic_load_n(&A.last_pop_aimed, __ATOMIC_ACQUIRE));
        }
        if (A.pace.P != P_seen && !P_seen)
            lg("panel: period %u us measured from %d pop intervals", A.pace.P, PC_PACE_MEAS);
        P_seen = A.pace.P;
        if (!target) {                  /* C4: never into a buffer still held, or popped less than a period ago */
            int refs[MAX_BUF];
            uint64_t tf[MAX_BUF];
            for (int i = 0; i < A.nfb; i++) {
                refs[i] = __atomic_load_n(&A.fb[i].refs, __ATOMIC_ACQUIRE);
                tf[i] = __atomic_load_n(&A.fb[i].t_free_us, __ATOMIC_ACQUIRE);
            }
            int k = pc_pick(refs, tf, A.nfb, t, pc_pace_hold(&A.pace));
            if (k >= 0) target = &A.fb[k];
        }
        if (!target) {                  /* if the oldest held buffer was pushed > 60 ms ago, its pop never came */
            fb_t *o = 0;
            for (int i = 0; i < A.nfb; i++)
                if (__atomic_load_n(&A.fb[i].refs, __ATOMIC_ACQUIRE) > 0 && (!o || (int32_t)(A.fb[i].seq - o->seq) < 0))
                    o = &A.fb[i];
            if (o && t - o->t_push_us > 60000) {
                if (A.stale_reclaim++ < 5) lg("no pop for buffer seq %u after %llu ms: reclaiming it", o->seq,
                                              (unsigned long long)((t - o->t_push_us) / 1000u));
                __atomic_store_n(&o->refs, 0, __ATOMIC_RELEASE);
                target = o;
            }
        }
        uint64_t due = pc_pace_due(&A.pace, t);
        if (target && A.flash_s && !target->flash && t >= A.flash_next) flash_fill(target);
        if (target && !target->flash) render(target, t);
        if (target && t >= due && t >= retry_at) {
            uint64_t newest_ns = target->newest_ns;
            target->newest_ns = 0;
            if (push(target) == 0) {
                if (target->flash) flash_pushed(target);
                if (newest_ns && A.n_age < NPOP) {
                    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
                    uint64_t nn = (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
                    if (nn > newest_ns) A.age_us[A.n_age++] = (uint32_t)((nn - newest_ns) / 1000u);
                }
                __atomic_store_n(&target->aimed_us, pc_pace_pushed(&A.pace, target->t_push_us), __ATOMIC_RELEASE);
                target = 0;
            } else retry_at = t + 2000;
        }
        t = now_us();
        due = pc_pace_due(&A.pace, t);
        if (due < retry_at) due = retry_at;
        uint64_t wait = due > t ? due - t : 0;              /* pattern: sleep to the due push (a pop wakes us) */
        if (A.m && wait > (uint64_t)A.batch_us) wait = (uint64_t)A.batch_us;            /* shm: poll the rows */
        if (A.dry && g_dry_next > t && wait > g_dry_next - t) wait = g_dry_next - t;    /* the model latches here */
        if (wait > 20000) wait = 20000;                     /* watchdog, reports, stale reclaim */
        if (A.m) shm_wait(&seen, wait ? wait : 200);
        else {
            uint32_t pw = __atomic_load_n(&A.pop_word, __ATOMIC_ACQUIRE);
            struct timespec to = { 0, (long)(wait ? wait : 200) * 1000 };
            syscall(NR_futex, &A.pop_word, FUTEX_WAIT, pw, &to, 0, 0);
        }
    }
    if (A.stop) lg("signal %d: stopping", A.stop);
    rc = 0;
out:
    if (A.log_pop) report_pop("final");
    if (A.front && A.m) report_front("final");
    if (A.fsync) report_fsync("final");
    if (A.flash_s) lg("flash: %u flash(es) every %d s", A.flash_k, A.flash_s);
    if (A.flip) report_flip();
    if (A.wrb_n)
        lg("tearcheck: writeback dumps %d of %d: straight %u, torn %u, no code %u, skipped (writeback inactive) %u, "
           "failed %u", A.wrb_k, A.wrb_n, A.wrb_straight, A.wrb_torn, A.wrb_nocode, A.wrb_skip, A.wrb_fail);
    alarm(0);
    signal(SIGALRM, on_fatal);
    alarm(5);                                               /* bound the cleanup itself */
    if (!A.dry) cleanup(rc ? "error exit" : "normal exit");
    else lg("dry-run end: pushed %u popped %u reclaimed %u rows_applied %llu fields deferred %u resync %u, "
            "scanned-buffer writes %u (C4)", A.pushed, A.popped, A.reclaimed, (unsigned long long)A.rows_applied,
            A.ft.deferred, A.ft.resync, A.dry_scan_writes);
    alarm(0);
    if (A.m) munmap(A.m, A.m_size);
    lg("exit %d", rc);
    if (A.logfd >= 0) close(A.logfd);
    _exit(rc);                  /* skip libduml_hal atexit handlers / destructors (natartos eyepiece_bridge.c:688) */
}
