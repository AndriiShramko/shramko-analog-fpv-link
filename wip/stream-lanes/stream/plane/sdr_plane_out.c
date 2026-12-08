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
 *   --log-pop          pop-callback period and jitter, push->pop, every 2 s and at exit
 *   --seconds N        watchdog (default 30): always exits, releases the plane, ends the GUI hide
 *   --dry-run          no HAL at all: plain memory buffers and a simulated 100 Hz display (logic check)
 * Every HAL return code is logged. Full cleanup (GUI-hide lease first, then the plane) on the soft watchdog and on
 * SIGINT/SIGTERM/SIGHUP, bounded by alarm(5). Crash signals and the hard watchdog (alarm(seconds+5), or the alarm(5)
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
    uint64_t newest_ns;             /* newest row_t_ns copied since the last push (0 = none) */
    int bar_x;                      /* pattern: bar position drawn in this buffer (-1 none) */
    uint32_t applied[SDR_ROWS_H_MAX];
} fb_t;

static struct {
    /* options */
    int pattern, front, log_pop, dry, seconds, vops, dst_w, dst_h, nbuf, margin_us, batch_us, sync_dir;
    int gui_hide, ts_mode, desc_valid, bar_speed, bar_w;
    const char *shm_path, *log_path;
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
    pc_fields_t ft;                 /* per-row field (shm only carries the newest row's) */
    /* geometry */
    pc_geom_t g;
    uint8_t line[PC_MAX_DST_W];
    /* pops (written by the HAL callback thread) */
    uint32_t pushed, popped, reclaimed, push_err, pop_unknown, stale_reclaim;
    uint64_t last_pop_us;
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
    uint64_t last = __atomic_exchange_n(&A.last_pop_us, t, __ATOMIC_ACQ_REL);
    if (A.log_pop) {
        uint32_t i = __atomic_fetch_add(&A.n_iv, 1, __ATOMIC_RELAXED);
        if (last && i < NPOP) A.pop_iv[i] = (uint32_t)(t - last);
        else if (!last) __atomic_sub_fetch(&A.n_iv, 1, __ATOMIC_RELAXED);
        uint32_t j = __atomic_fetch_add(&A.n_lat, 1, __ATOMIC_RELAXED);
        if (j < NPOP) A.pop_lat[j] = (uint32_t)(t - f->t_push_us);
    }
    uint32_t seq = f->seq;
    __atomic_sub_fetch(&f->refs, 1, __ATOMIC_ACQ_REL);
    if (A.nvop == 1)
        for (int i = 0; i < A.nfb; i++) {
            fb_t *o = &A.fb[i];
            if (o != f && __atomic_load_n(&o->refs, __ATOMIC_ACQUIRE) > 0 && (int32_t)(o->seq - seq) < 0) {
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
        A.nfb = i + 1;
    }
    if (pc_geom_init(&A.g, (int)SDR_ROWS_W, 240, A.dst_w, A.dst_h, stride)) { lg("bad geometry"); return -1; }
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
        if (r) { r = A.H.display_close(disp); HAL(r, "display_close(vop %d)", vop); continue; }
        if (plane != PLANE_VIDEO0) {                         /* never configure or push to a GUI plane */
            lg("vop %d: HAL gave plane %d, not VIDEO0 (%d): releasing it, skipping this VOP", vop, plane, PLANE_VIDEO0);
            r = A.H.release_plane(disp, plane); HAL(r, "display_release_plane(vop %d, plane %d)", vop, plane);
            r = A.H.display_close(disp); HAL(r, "display_close(vop %d)", vop);
            continue;
        }
        int k = A.nvop;
        A.disp[k] = disp; A.plane[k] = plane; A.plane_held[k] = 1; A.nvop++;
        disp_blend_t b;
        memset(&b, 0, sizeof b);
        b.enable = 1; b.glb_alpha_en = 1; b.glb_alpha_val = 255; b.alg = 0; b.order = 0; b.pos = 0;
        b.hoffset = hoff; b.voffset = voff;
        r = A.H.blending_set(disp, plane, &b);
        HAL(r, "plane_blending_set(vop %d, plane %d, offset +%d+%d)", vop, plane, hoff, voff);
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

/* --dry-run display model: 100 Hz latch; the newest queued frame latches, the previous one pops */
static fb_t *g_dry_screen;
static uint64_t g_dry_next;
static void dry_tick(void) {
    uint64_t t = now_us();
    if (t < g_dry_next) return;
    g_dry_next += 10000;                                /* fixed 100 Hz grid, like a panel's vsync */
    if (g_dry_next <= t) g_dry_next = t + 10000;        /* more than a period late: resync */
    fb_t *next = 0;                                     /* FIFO: the oldest queued frame latches */
    for (int i = 0; i < A.nfb; i++)
        if (A.fb[i].refs > 0 && &A.fb[i] != g_dry_screen && (!next || (int32_t)(A.fb[i].seq - next->seq) < 0))
            next = &A.fb[i];
    if (!next) return;
    fb_t *old = g_dry_screen;
    g_dry_screen = next;
    if (old) on_pop(0, 0, old->desc, 0);
}

/* ---------------------------------------------------------------- shm */
static int shm_open_map(void) {
    int fd = open(A.shm_path, O_RDWR | O_CLOEXEC), rw = 1;
    if (fd < 0) { fd = open(A.shm_path, O_RDONLY | O_CLOEXEC); rw = 0; }
    if (fd < 0) { lg("shm: open %s: errno %d", A.shm_path, errno); return -1; }
    off_t sz = lseek(fd, 0, SEEK_END);
    if (sz < (off_t)sizeof(sdr_rows_shm_t)) { lg("shm: %s is %ld bytes, need %zu", A.shm_path, (long)sz, sizeof(sdr_rows_shm_t)); close(fd); return -1; }
    void *p = mmap(0, sizeof(sdr_rows_shm_t), PROT_READ | (rw ? PROT_WRITE : 0), MAP_SHARED, fd, 0);
    close(fd);
    if (p == MAP_FAILED) { lg("shm: mmap: errno %d", errno); return -1; }
    A.m = p; A.m_size = sizeof(sdr_rows_shm_t); A.m_rw = rw;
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

static int shm_ready(void) {
    if (!A.m || A.m->magic != SDR_ROWS_MAGIC) return 0;
    uint32_t h = A.m->h;
    if (h != (uint32_t)A.g.src_h && h >= 1 && h <= SDR_ROWS_H_MAX) {
        lg("shm: %u rows per field -> rebuilding geometry", h);
        pc_geom_init(&A.g, (int)SDR_ROWS_W, (int)h, A.dst_w, A.dst_h, A.g.stride);
        for (int i = 0; i < A.nfb; i++) memset(A.fb[i].applied, 0, sizeof A.fb[i].applied);
        pc_fields_init(&A.ft);
    }
    return 1;
}

/* fill fb with the current picture: shm rows that changed for this buffer, or the bar at time t */
static void render(fb_t *f, uint64_t t) {
    if (A.pattern) {
        int x = pc_bar_x(&A.g, t - g_t0, A.bar_speed, A.bar_w);
        if (f->bar_x < 0) pc_pattern_full(&A.g, f->va, A.line);
        if (x != f->bar_x) pc_bar_move(&A.g, f->va, f->bar_x, x, A.bar_w, A.line);
        f->bar_x = x;
    } else if (shm_ready()) {
        uint64_t newest = 0;
        pc_fields_update(&A.ft, A.m, A.g.src_h);
        A.rows_applied += (uint64_t)pc_apply_shm(&A.g, A.m, &A.ft, f->applied, f->va, A.line, &newest);
        if (newest > f->newest_ns) f->newest_ns = newest;
    }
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
       "p95 %.2f ms | row age at push p50 %.2f p95 %.2f ms (n=%u) | pushed %u popped %u reclaimed %u push_err %u",
       when, n, n ? sum / (double)n / 1000.0 : 0.0, pc_pct(iv, (int)n, 1) / 1000.0, pc_pct(iv, (int)n, 50) / 1000.0,
       pc_pct(iv, (int)n, 99) / 1000.0, n ? iv[n - 1] / 1000.0 : 0.0,
       (pc_pct(iv, (int)n, 99) - pc_pct(iv, (int)n, 1)) / 1000.0, pc_pct(lat, (int)nl, 50) / 1000.0,
       pc_pct(lat, (int)nl, 95) / 1000.0, pc_pct(age, (int)na, 50) / 1000.0, pc_pct(age, (int)na, 95) / 1000.0, na,
       A.pushed, A.popped, A.reclaimed, A.push_err);
}

/* ---------------------------------------------------------------- cleanup */
static void cleanup(const char *why) {
    if (__atomic_exchange_n(&A.cleaned, 1, __ATOMIC_ACQ_REL)) return;
    lg("cleanup (%s): pushed %u popped %u reclaimed %u stale %u push_err %u unknown_pops %u rows_applied %llu "
       "fields deferred %u resync %u", why, A.pushed, A.popped, A.reclaimed, A.stale_reclaim, A.push_err, A.pop_unknown,
       (unsigned long long)A.rows_applied, A.ft.deferred, A.ft.resync);
    gui_hide_end();             /* first: a hang in the HAL teardown below must not keep the GUI hidden */
    for (int i = 0; i < A.nvop; i++) {
        if (A.plane_held[i]) {
            int r = A.H.release_plane(A.disp[i], A.plane[i]);
            HAL(r, "display_release_plane(#%d, plane %d)", i, A.plane[i]);
            A.plane_held[i] = 0;
        }
        int r = A.H.display_close(A.disp[i]);
        HAL(r, "display_close(#%d)", i);
    }
    A.nvop = 0;
    A.dev = 0;                  /* no device_close on dji_display: natartos never calls it; process exit closes it */
    for (int i = 0; i < A.nfb; i++) {
        if (A.fb[i].mem) { int r = A.H.mem_free(A.fb[i].mem); if (r) HAL(r, "mem_free(buf %d)", i); A.fb[i].mem = 0; }
    }
    if (A.ion) {
        int r = A.H.device_stop(A.ion); HAL(r, "device_stop(ion0)");
        r = A.H.device_close(A.ion); HAL(r, "device_close(ion0)");
        A.ion = 0;
    }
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
        "  --log-pop           pop period / jitter, push->pop, row age, every 2 s and at exit\n"
        "  --seconds N         watchdog, default 30 (1..3600)\n"
        "  --vops M            VOP mask, default 1 (VOP0 drives both eyes); 3 = both VOPs\n"
        "  --size WxH          plane image, default 1440x1080, centred (no hardware scaler)\n"
        "  --bufs N            frame buffers, default 3 (2..8)\n"
        "  --margin-us U       push this long before the predicted latch, default 3000\n"
        "  --batch-us U        shm: max wait per poll in push mode, default 1000 (front mode waits per row)\n"
        "  --sync DIR          duss_hal_mem_sync(buf, DIR) before each push (default: none)\n"
        "  --no-gui-hide       skip the fb_gui_hide handshake\n"
        "  --ts zero|now       frame timestamp field (+0x30), default zero\n"
        "  --no-desc-valid     leave descriptor +0x50/+0x6c at 0 (as natartos allocates them)\n"
        "  --bar-speed PX      pattern bar speed px/s, default 960; --bar-w PX default 48\n"
        "  --log FILE          also append the log to FILE\n"
        "  --dry-run           no HAL, no display: memory buffers + simulated 100 Hz pops\n");
}

int main(int argc, char **argv) {
    g_t0 = now_us();
    A.logfd = -1; A.hide_fd = -1; A.seconds = 30; A.vops = 1; A.dst_w = 1440; A.dst_h = 1080; A.nbuf = 3;
    A.margin_us = 3000; A.batch_us = 1000; A.sync_dir = -1; A.gui_hide = 1; A.desc_valid = 1; A.bar_speed = 960;
    A.bar_w = 48;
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
        else if (v && !strcmp(a, "--batch-us")) { A.batch_us = atoi(v); i++; }
        else if (v && !strcmp(a, "--sync")) { A.sync_dir = atoi(v); i++; }
        else if (v && !strcmp(a, "--bar-speed")) { A.bar_speed = atoi(v); i++; }
        else if (v && !strcmp(a, "--bar-w")) { A.bar_w = atoi(v); i++; }
        else if (v && !strcmp(a, "--log")) { A.log_path = v; i++; }
        else if (v && !strcmp(a, "--ts")) { A.ts_mode = !strcmp(v, "now"); i++; }
        else if (v && !strcmp(a, "--size")) {
            char *e; A.dst_w = (int)strtol(v, &e, 10); A.dst_h = *e == 'x' ? (int)strtol(e + 1, 0, 10) : 0; i++;
        } else { usage(); return 2; }
    }
    if (mode != 1 || A.seconds < 1 || A.seconds > 3600 || A.vops < 1 || A.vops > 3 || A.nbuf < 2 || A.nbuf > MAX_BUF ||
        A.dst_w < 640 || A.dst_w > PANEL_W || (A.dst_w & 1) || A.dst_h < (int)SDR_ROWS_H_MAX || A.dst_h > PANEL_H ||
        (A.dst_h & 1) || A.bar_w < 2 || A.bar_w >= A.dst_w || A.margin_us < 0 || A.margin_us > 9000) {
        usage();
        return 2;
    }
    if (A.log_path) A.logfd = open(A.log_path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
    const char *td = getenv("EYEPIECE_TMP");
    snprintf(g_hide_path, sizeof g_hide_path, "%s/fb_gui_hide", td && *td ? td : "/data/local/tmp");
    snprintf(g_hidden_path, sizeof g_hidden_path, "%s/fb_gui_hidden", td && *td ? td : "/data/local/tmp");
    HIDE_PATH = g_hide_path; HIDDEN_PATH = g_hidden_path;

    signal(SIGINT, on_stop); signal(SIGTERM, on_stop); signal(SIGHUP, on_stop); signal(SIGPIPE, SIG_IGN);
    signal(SIGSEGV, on_fatal); signal(SIGBUS, on_fatal); signal(SIGILL, on_fatal); signal(SIGFPE, on_fatal);
    signal(SIGABRT, on_fatal); signal(SIGALRM, on_fatal); signal(SIGTRAP, on_fatal); signal(SIGSYS, on_fatal);
    alarm((unsigned)A.seconds + 5);                         /* hard backstop behind the soft deadline */

    lg("sdr_plane_out: mode %s%s%s, %d s, vops 0x%x, %dx%d, %d bufs, margin %d us, pid %d", A.pattern ? "pattern" : "shm",
       A.front ? "+front" : "", A.dry ? " DRY-RUN (no HAL)" : "", A.seconds, A.vops, A.dst_w, A.dst_h,
       A.front ? 1 : A.nbuf, A.margin_us, (int)getpid());
    if (A.shm_path && shm_open_map()) { lg("exit: no shm"); return 1; }

    int rc = 1;
    if (!A.dry && hal_open()) goto out;
    if (fb_alloc_all(A.front ? 1 : A.nbuf)) goto out;
    if (A.dry) A.nvop = 1;
    else if (disp_open_all()) { lg("no VOP plane acquired"); goto out; }
    if (A.gui_hide && !A.dry) gui_hide_begin();

    uint64_t t_end = g_t0 + (uint64_t)A.seconds * 1000000u, next_report = now_us() + 2000000u;
    uint32_t seen = A.m ? A.m->write_seq - 1u : 0, last_pop_seen = 0;
    uint64_t next_push = 0, period = 10000, prev_lp = 0;
    fb_t *target = &A.fb[0];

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
        if (A.front) {
            if (A.m) { if (shm_wait(&seen, 2000)) render(target, now_us()); }
            else { render(target, t); sleep_us(1000); }
            continue;
        }
        /* push pacing: one push per refresh, A.margin_us before the predicted latch */
        uint32_t np = __atomic_load_n(&A.popped, __ATOMIC_ACQUIRE);
        uint64_t lp = __atomic_load_n(&A.last_pop_us, __ATOMIC_ACQUIRE);
        if (np != last_pop_seen && lp) {
            if (np == last_pop_seen + 1 && prev_lp && lp > prev_lp) {     /* period EMA from single-step pops */
                uint64_t iv = lp - prev_lp;
                if (iv > 5000 && iv < 25000) period = (period * 7 + iv) / 8;
            }
            last_pop_seen = np;
            prev_lp = lp;
            uint64_t cand = lp + period - (uint64_t)A.margin_us;
            if (cand > next_push) next_push = cand;
        }
        if (!target) for (int i = 0; i < A.nfb && !target; i++) if (__atomic_load_n(&A.fb[i].refs, __ATOMIC_ACQUIRE) == 0) target = &A.fb[i];
        if (!target) {                  /* all held: if the oldest was pushed > 60 ms ago, its pop never came */
            fb_t *o = 0;
            for (int i = 0; i < A.nfb; i++) if (!o || (int32_t)(A.fb[i].seq - o->seq) < 0) o = &A.fb[i];
            if (o && t - o->t_push_us > 60000) {
                if (A.stale_reclaim++ < 5) lg("no pop for buffer seq %u after %llu ms: reclaiming it", o->seq,
                                              (unsigned long long)((t - o->t_push_us) / 1000u));
                __atomic_store_n(&o->refs, 0, __ATOMIC_RELEASE);
                target = o;
            }
        }
        if (target) render(target, t);
        if (target && t >= next_push) {
            uint64_t newest_ns = target->newest_ns;
            target->newest_ns = 0;
            if (push(target) == 0) {
                if (newest_ns && A.n_age < NPOP) {
                    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
                    uint64_t nn = (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
                    if (nn > newest_ns) A.age_us[A.n_age++] = (uint32_t)((nn - newest_ns) / 1000u);
                }
                /* no pop seen yet (or callback not firing): fall back to a fixed cadence */
                next_push = t + period;
                target = 0;
            } else next_push = t + 2000;
        }
        uint64_t wait = next_push > t ? next_push - t : 0;
        if (wait > (uint64_t)A.batch_us) wait = (uint64_t)A.batch_us;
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
    alarm(0);
    signal(SIGALRM, on_fatal);
    alarm(5);                                               /* bound the cleanup itself */
    if (!A.dry) cleanup(rc ? "error exit" : "normal exit");
    else lg("dry-run end: pushed %u popped %u reclaimed %u rows_applied %llu fields deferred %u resync %u", A.pushed,
            A.popped, A.reclaimed, (unsigned long long)A.rows_applied, A.ft.deferred, A.ft.resync);
    alarm(0);
    if (A.m) munmap(A.m, A.m_size);
    lg("exit %d", rc);
    if (A.logfd >= 0) close(A.logfd);
    _exit(rc);                  /* skip libduml_hal atexit handlers / destructors (natartos eyepiece_bridge.c:688) */
}
