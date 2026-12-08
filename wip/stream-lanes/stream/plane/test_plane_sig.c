/*
 * test_plane_sig.c -- host test of sdr_plane_out's exit paths: signals, soft and hard watchdog, crash path, GUI-hide
 * lease, end of main, plus the --dry-run numbers RUNBOOK step 2 and 7 quote. No device, no HAL.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 *
 * Builds sdr_plane_out.c itself (PLANE_HOST_TEST: Linux libc headers, dlopen/dlsym answered by the fake libduml_hal
 * below) as a static x86_64 musl binary; build.sh builds it, WSL runs it:
 *   wsl -d docker-desktop -e /mnt/host/c/dev/ggl-analog-fix/stream/plane/out/test_plane_sig
 * musl's signal() has bionic's semantics (SA_RESTART, no SA_NODEFER: the signal is blocked inside its own handler).
 * Every scenario runs in a forked child with its own EYEPIECE_TMP; the parent checks exit status, time, log lines and
 * the fb_gui_hide file / lock. FAKE_HAL selects HAL misbehaviour: hang_push, hang_release, crash_push, trap_push,
 * atexit_hang, map_fail, wrong_plane.
 */
#define PLANE_HOST_TEST 1
#define main sdr_main
#include "sdr_plane_out.c"
#undef main
#include <sys/wait.h>
#include <sys/stat.h>

/* ---------------------------------------------------------------- fake libduml_hal */
static int fk_has(const char *what) { const char *e = getenv("FAKE_HAL"); return e && strstr(e, what); }
static void fk_hang(void) { for (;;) pause(); }               /* stuck in the HAL (as if on a HAL lock) */
static void fk_atexit(void) { dprintf(2, "fake atexit handler: hanging\n"); fk_hang(); }
static pop_cb_t fk_cb;
static void *fk_prev;
static int fk_pushes, fk_maps;
static volatile uintptr_t fk_bad_addr = 8;
static int fk_init(hal_dev_t *t) { (void)t; if (fk_has("atexit_hang")) atexit(fk_atexit); return 0; }
static int fk_dev_open(const char *n, void *c, void **h) { (void)c; *h = (void *)n; return 0; }
static int fk_dev_start(void *h, void *c) { (void)h; (void)c; return 0; }
static int fk_dev_stop(void *h) { (void)h; return 0; }
static int fk_dev_close(void *h) { dprintf(2, "fake device_close %s\n", (const char *)h); return 0; }
static int fk_alloc(void *ion, void **mem, uint32_t size, uint32_t al, uint32_t a5, uint32_t a6) {
    (void)ion; (void)al; (void)a5; (void)a6;
    *mem = malloc(size);
    dprintf(2, "fake mem_alloc\n");
    return *mem ? 0 : -1;
}
static int fk_map(void *mem, void **va) { if (fk_has("map_fail") && ++fk_maps == 2) return -5; *va = mem; return 0; }
static int fk_sync(void *mem, uint32_t d) { (void)mem; (void)d; return 0; }
static int fk_free(void *mem) { (void)mem; dprintf(2, "fake mem_free\n"); return 0; }
static int fk_disp_open(void *dev, void **disp, uint8_t vop) { (void)dev; (void)vop; *disp = (void *)&fk_cb; return 0; }
static int fk_disp_close(void *d) { (void)d; return 0; }
static int fk_aquire(void *d, uint8_t mode, int8_t *plane) { (void)d; (void)mode; if (fk_has("wrong_plane")) *plane = 2; return 0; }
static int fk_release(void *d, int8_t plane) {
    (void)d;
    dprintf(2, "fake release_plane %d\n", plane);
    if (fk_has("hang_release")) fk_hang();
    return 0;
}
static int fk_reg(void *d, int8_t p, pop_cb_t cb, void *u) { (void)d; (void)p; (void)u; fk_cb = cb; return 0; }
static int fk_push(void *d, int8_t p, void *fb) {
    (void)d;
    if (++fk_pushes > 20) {
        if (fk_has("hang_push")) fk_hang();
        if (fk_has("crash_push")) *(volatile int *)fk_bad_addr = 1;
        if (fk_has("trap_push")) raise(SIGTRAP);
    }
    if (fk_prev && fk_cb) fk_cb(0, p, fk_prev, 0);             /* the display pops the previous frame */
    fk_prev = fb;
    return 0;
}
static int fk_blend(void *d, int8_t p, void *cfg) { (void)d; (void)p; (void)cfg; return 0; }
static void fk_dummy(void) {}
static void *host_dlopen(const char *name, int flags) { (void)name; (void)flags; return (void *)&fk_pushes; }
static void *host_dlsym(void *lib, const char *n) {
    (void)lib;
    static const struct { const char *n; void *f; } T[] = {
        { "duss_hal_initialize", (void *)fk_init }, { "duss_hal_device_open", (void *)fk_dev_open },
        { "duss_hal_device_start", (void *)fk_dev_start }, { "duss_hal_device_stop", (void *)fk_dev_stop },
        { "duss_hal_device_close", (void *)fk_dev_close }, { "duss_hal_mem_alloc", (void *)fk_alloc },
        { "duss_hal_mem_map", (void *)fk_map }, { "duss_hal_mem_sync", (void *)fk_sync },
        { "duss_hal_mem_free", (void *)fk_free }, { "duss_hal_attach_ion_mem", (void *)fk_dummy },
        { "duss_hal_detach_ion_mem", (void *)fk_dummy }, { "duss_hal_attach_disp", (void *)fk_dummy },
        { "duss_hal_detach_disp", (void *)fk_dummy }, { "duss_hal_display_open", (void *)fk_disp_open },
        { "duss_hal_display_close", (void *)fk_disp_close }, { "duss_hal_display_aquire_plane", (void *)fk_aquire },
        { "duss_hal_display_release_plane", (void *)fk_release },
        { "duss_hal_display_register_frame_cycle_callback", (void *)fk_reg },
        { "duss_hal_display_push_frame", (void *)fk_push }, { "duss_hal_display_plane_blending_set", (void *)fk_blend },
    };
    for (size_t i = 0; i < sizeof T / sizeof T[0]; i++) if (!strcmp(T[i].n, n)) return T[i].f;
    return 0;
}

/* ---------------------------------------------------------------- runner */
static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL "); } else printf("ok   "); printf(__VA_ARGS__); printf("\n"); fflush(stdout); } while (0)

typedef struct { int st, hung, ms; char dir[96], log[65536]; } res_t;
static uint64_t ms_now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (uint64_t)t.tv_sec * 1000u + (uint64_t)t.tv_nsec / 1000000u; }
static int has(const res_t *r, const char *s) { return strstr(r->log, s) != 0; }
static int pos(const res_t *r, const char *s) { const char *p = strstr(r->log, s); return p ? (int)(p - r->log) : -1; }
static int count(const res_t *r, const char *s) { int n = 0; for (const char *p = r->log; (p = strstr(p, s)); p++) n++; return n; }
static char g_path[160];
static const char *in_dir(const res_t *r, const char *f) { snprintf(g_path, sizeof g_path, "%s/%s", r->dir, f); return g_path; }
static int exists(const res_t *r, const char *f) { return access(in_dir(r, f), F_OK) == 0; }
static int lockable(const res_t *r) {      /* nobody holds the GUI-hide lease (or there is no file) */
    int fd = open(in_dir(r, "fb_gui_hide"), O_RDWR);
    if (fd < 0) return 1;
    int ok = flock(fd, LOCK_EX | LOCK_NB) == 0;
    close(fd);
    return ok;
}
static int sig_of(const res_t *r) { return WIFSIGNALED(r->st) ? WTERMSIG(r->st) : 0; }
static int code_of(const res_t *r) { return WIFEXITED(r->st) ? WEXITSTATUS(r->st) : -1; }

/* run sdr_plane_out in a child; ack: overlay acknowledgement file present; foreign: another process holds the lease */
static void run(res_t *r, const char *name, const char *fake, int ack, int foreign, int sig, int sig_ms, int timeout_ms,
                const char *shm_path, const char *const *args) {
    static int k;
    memset(r, 0, sizeof *r);
    snprintf(r->dir, sizeof r->dir, "/tmp/tps_%d_%d", (int)getpid(), k++);
    mkdir(r->dir, 0755);
    if (ack) close(open(in_dir(r, "fb_gui_hidden"), O_CREAT | O_RDWR, 0644));
    int ffd = -1;
    if (foreign) {
        ffd = open(in_dir(r, "fb_gui_hide"), O_CREAT | O_RDWR, 0644);
        (void)!write(ffd, "foreign\n", 8);
        flock(ffd, LOCK_EX);
    }
    char logp[160];
    snprintf(logp, sizeof logp, "%s/log", r->dir);
    uint64_t t0 = ms_now();
    pid_t pid = fork();
    if (pid == 0) {
        int lfd = open(logp, O_CREAT | O_WRONLY | O_TRUNC, 0644);
        dup2(lfd, 1); dup2(lfd, 2);
        setenv("FAKE_HAL", fake, 1);
        setenv("EYEPIECE_TMP", r->dir, 1);
        char *av[16];
        int ac = 0;
        av[ac++] = (char *)"sdr_plane_out";
        for (int i = 0; args[i] && ac < 14; i++) av[ac++] = strcmp(args[i], "@SHM") ? (char *)args[i] : (char *)shm_path;
        av[ac] = 0;
        exit(sdr_main(ac, av));           /* like bionic __libc_init: exit(main()) runs atexit handlers */
    }
    int sent = 0;
    for (;;) {
        pid_t w = waitpid(pid, &r->st, WNOHANG);
        if (w == pid) break;
        uint64_t el = ms_now() - t0;
        if (sig && !sent && el >= (uint64_t)sig_ms) { kill(pid, sig); sent = 1; }
        if (el > (uint64_t)timeout_ms) { kill(pid, SIGKILL); waitpid(pid, &r->st, 0); r->hung = 1; break; }
        usleep(10000);
    }
    r->ms = (int)(ms_now() - t0);
    int fd = open(logp, O_RDONLY);
    if (fd >= 0) { ssize_t n = read(fd, r->log, sizeof r->log - 1); r->log[n > 0 ? n : 0] = 0; close(fd); }
    if (ffd >= 0) { r->st = r->st; }
    printf("---- %s: %s after %d ms, exit %d, signal %d\n", name, r->hung ? "HUNG (killed by the test)" : "ended",
           r->ms, code_of(r), sig_of(r));
    if (ffd >= 0) { /* checked by the caller while the foreign lock is still held */ }
    if (ffd >= 0) close(ffd);
}

/* NTSC rows at the line rate into a shm file, daemon writer order, for secs seconds */
static void writer(const char *path, double secs) {
    int fd = open(path, O_RDWR);
    sdr_rows_shm_t *m = mmap(0, sizeof *m, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    uint64_t t0 = ms_now() * 1000u, line = 0;
    uint32_t q = m->write_seq;
    for (;;) {
        struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
        uint64_t us = (uint64_t)t.tv_sec * 1000000u + (uint64_t)t.tv_nsec / 1000u - t0;
        if (us > (uint64_t)(secs * 1e6)) break;
        uint64_t want = us * 15734u / 1000000u;
        for (; line < want; line++) {
            int fl = (int)(line % 525u), field = fl >= 263, rin = field ? fl - 263 : fl;
            if (rin >= 240) continue;
            memset(m->rows[rin], (int)(line & 255u), SDR_ROWS_W);
            m->row_t_ns[rin] = (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec;
            __atomic_store_n(&m->row_seq[rin], ++q, __ATOMIC_RELEASE);
            m->field = (uint32_t)field;
            m->lines_total++;
            __atomic_store_n(&m->write_seq, q, __ATOMIC_RELEASE);
            __atomic_thread_fence(__ATOMIC_SEQ_CST);
            if (__atomic_load_n(&m->waiters, __ATOMIC_RELAXED)) syscall(SYS_futex, &m->write_seq, FUTEX_WAKE, 0x7fffffff, 0, 0, 0);
        }
        usleep(1000);
    }
    _exit(0);
}
static unsigned long long rows_applied(const res_t *r) { const char *p = strstr(r->log, "rows_applied "); return p ? strtoull(p + 13, 0, 10) : 0; }

int main(void) {
    static res_t R;
    res_t *r = &R;
    setvbuf(stdout, 0, _IONBF, 0);

    /* 1. normal end at --seconds: GUI-hide lease ended before the HAL teardown, no device_close on dji_display */
    { const char *a[] = { "--pattern", "--seconds", "2", 0 };
      run(r, "normal (--seconds 2)", "ok", 1, 0, 0, 0, 10000, 0, a);
      int g = pos(r, "gui-hide: released"), p = pos(r, "display_release_plane(#0, plane 4) -> 0");
      CHECK(!r->hung && code_of(r) == 0 && r->ms < 4000 && has(r, "watchdog: 2 s reached") && has(r, "exit 0") &&
            g >= 0 && p > g && !has(r, "device_close(dji_display)") && !exists(r, "fb_gui_hide") &&
            count(r, "fake mem_alloc") == count(r, "fake mem_free"),
            "normal: exit 0 in %d ms, gui-hide released at log byte %d before release_plane at %d, device_close(dji_display) "
            "%d times, mem_alloc %d / mem_free %d", r->ms, g, p, count(r, "device_close(dji_display)") + count(r, "fake device_close /dev/dji_display"),
            count(r, "fake mem_alloc"), count(r, "fake mem_free")); }

    /* 2-4. SIGTERM / SIGINT / SIGHUP: handler, full cleanup, exit 0 */
    static const int sigs[3] = { SIGTERM, SIGINT, SIGHUP };
    for (int i = 0; i < 3; i++) {
        const char *a[] = { "--pattern", "--seconds", "30", 0 };
        char nm[32], want[32];
        snprintf(nm, sizeof nm, "signal %d", sigs[i]);
        snprintf(want, sizeof want, "signal %d: stopping", sigs[i]);
        run(r, nm, "ok", 1, 0, sigs[i], 700, 10000, 0, a);
        CHECK(!r->hung && code_of(r) == 0 && r->ms < 2500 && has(r, want) && has(r, "display_release_plane(#0, plane 4) -> 0") &&
              has(r, "exit 0") && !exists(r, "fb_gui_hide"), "kill -%d: exit %d in %d ms, '%s', plane released, lease file gone",
              sigs[i], code_of(r), r->ms, want);
    }

    /* 5. SIGKILL: no handler; the kernel drops the flock */
    { const char *a[] = { "--pattern", "--seconds", "30", 0 };
      run(r, "kill -9", "ok", 1, 0, SIGKILL, 700, 10000, 0, a);
      CHECK(sig_of(r) == SIGKILL && lockable(r), "kill -9: died by signal %d in %d ms, lease lockable again %d", sig_of(r), r->ms, lockable(r)); }

    /* 6. main thread stuck in the HAL (push hangs, release would hang too): the hard watchdog must still end it */
    { const char *a[] = { "--pattern", "--seconds", "1", 0 };
      run(r, "HAL hang in push_frame", "hang_push,hang_release", 1, 0, 0, 0, 15000, 0, a);
      CHECK(!r->hung && code_of(r) == 3 && r->ms >= 5500 && r->ms < 8000 && has(r, "fatal signal 14 (hard watchdog)") &&
            !has(r, "fake release_plane") && !exists(r, "fb_gui_hide") && lockable(r),
            "hard watchdog with the HAL hung: exit %d after %d ms (alarm at 6 s), release_plane calls %d, lease file %s",
            code_of(r), r->ms, count(r, "fake release_plane"), exists(r, "fb_gui_hide") ? "LEFT" : "gone"); }

    /* 7. cleanup hangs in release_plane at the normal end: lease already ended, alarm(5) ends the process */
    { const char *a[] = { "--pattern", "--seconds", "1", 0 };
      run(r, "HAL hang in release_plane at exit", "hang_release", 1, 0, 0, 0, 15000, 0, a);
      int g = pos(r, "gui-hide: released"), f = pos(r, "fake release_plane");
      CHECK(!r->hung && code_of(r) == 3 && r->ms < 8500 && g >= 0 && f > g && has(r, "fatal signal 14") && !exists(r, "fb_gui_hide"),
            "cleanup hang: exit %d after %d ms, gui-hide released (log byte %d) before the hanging release_plane (%d)",
            code_of(r), r->ms, g, f); }

    /* 8. crash inside the HAL: natartos crash path, no HAL teardown, dies by the signal */
    { const char *a[] = { "--pattern", "--seconds", "30", 0 };
      run(r, "SIGSEGV in push_frame", "crash_push", 1, 0, 0, 0, 10000, 0, a);
      CHECK(sig_of(r) == SIGSEGV && r->ms < 3000 && has(r, "fatal signal 11 (crash): gui-hide lease released") &&
            !has(r, "fake release_plane") && !has(r, "cleanup (") && !exists(r, "fb_gui_hide"),
            "crash: died by signal %d in %d ms, HAL teardown calls %d, lease file %s", sig_of(r), r->ms,
            count(r, "fake release_plane") + count(r, "fake mem_free"), exists(r, "fb_gui_hide") ? "LEFT" : "gone"); }

    /* 9. crash while another process holds the lease: its fb_gui_hide must survive */
    { const char *a[] = { "--pattern", "--seconds", "30", 0 };
      run(r, "SIGSEGV, lease held by another process", "crash_push", 0, 1, 0, 0, 10000, 0, a);
      CHECK(sig_of(r) == SIGSEGV && has(r, "locked by another process") && has(r, "fatal signal 11 (crash): no HAL teardown") &&
            exists(r, "fb_gui_hide"), "foreign lease: died by signal %d, other process's fb_gui_hide %s", sig_of(r),
            exists(r, "fb_gui_hide") ? "kept" : "DELETED"); }

    /* 10. SIGTRAP (aarch64 brk / __builtin_trap) */
    { const char *a[] = { "--pattern", "--seconds", "30", 0 };
      run(r, "SIGTRAP in push_frame", "trap_push", 1, 0, 0, 0, 10000, 0, a);
      CHECK(sig_of(r) == SIGTRAP && has(r, "fatal signal 5 (crash)") && !exists(r, "fb_gui_hide"),
            "SIGTRAP: died by signal %d, handler line %d, lease file %s", sig_of(r), has(r, "fatal signal 5"),
            exists(r, "fb_gui_hide") ? "LEFT" : "gone"); }

    /* 11. a DJI-library atexit handler that hangs must not run */
    { const char *a[] = { "--pattern", "--seconds", "1", 0 };
      run(r, "hanging atexit handler", "atexit_hang", 1, 0, 0, 0, 8000, 0, a);
      CHECK(!r->hung && code_of(r) == 0 && r->ms < 4000 && !has(r, "fake atexit handler"),
            "end of main: exit %d in %d ms, atexit handler ran %d", code_of(r), r->ms, has(r, "fake atexit handler")); }

    /* 12. mem_map fails for buffer 1: its ION allocation is still freed */
    { const char *a[] = { "--pattern", "--seconds", "5", 0 };
      run(r, "mem_map fails", "map_fail", 1, 0, 0, 0, 10000, 0, a);
      CHECK(code_of(r) == 1 && count(r, "fake mem_alloc") == 2 && count(r, "fake mem_free") == 2,
            "map failure: exit %d, mem_alloc %d, mem_free %d", code_of(r), count(r, "fake mem_alloc"), count(r, "fake mem_free")); }

    /* 13. aquire_plane hands back another plane: never configured, released at once */
    { const char *a[] = { "--pattern", "--seconds", "5", 0 };
      run(r, "aquire_plane returns plane 2", "wrong_plane", 1, 0, 0, 0, 10000, 0, a);
      CHECK(code_of(r) == 1 && !has(r, "plane_blending_set") && !has(r, "push_frame") && has(r, "fake release_plane 2") &&
            has(r, "no VOP plane acquired"), "wrong plane: exit %d, blending_set calls %d, released plane 2 %d",
            code_of(r), count(r, "plane_blending_set"), has(r, "fake release_plane 2")); }

    /* 14. --shm without a path opens the contract path SDR_ROWS_PATH */
    { const char *a[] = { "--shm", "--dry-run", "--seconds", "1", 0 };
      run(r, "--shm default path", "ok", 0, 0, 0, 0, 5000, 0, a);
      CHECK(has(r, "shm: open " SDR_ROWS_PATH ":") || has(r, "shm: " SDR_ROWS_PATH " "),
            "--shm default path is SDR_ROWS_PATH = %s", SDR_ROWS_PATH); }

    /* 15. RUNBOOK step 2 numbers: --pattern --dry-run --seconds 3 --log-pop */
    { const char *a[] = { "--pattern", "--dry-run", "--seconds", "3", "--log-pop", 0 };
      run(r, "dry run 3 s", "ok", 0, 0, 0, 0, 10000, 0, a);
      const char *p2 = strstr(r->log, "pop[2s]: n="), *pf = strstr(r->log, "pop[final]: n="), *pe = strstr(r->log, "dry-run end:");
      int n2 = p2 ? atoi(p2 + 11) : -1, nf = pf ? atoi(pf + 14) : -1;
      const char *pm = p2 ? strstr(p2, "period mean ") : 0;
      double mean = pm ? atof(pm + 12) : -1;
      char end[120] = "";
      if (pe) { int i = 0; while (pe[i] && pe[i] != '\n' && i < 119) { end[i] = pe[i]; i++; } end[i] = 0; }
      CHECK(code_of(r) == 0 && n2 >= 150 && n2 <= 200 && nf >= 80 && nf <= 110 && mean > 9.5 && mean < 10.5,
            "dry run: pop[2s] n=%d period mean %.3f ms, pop[final] n=%d, '%s'", n2, mean, nf, end); }

    /* 16. RUNBOOK step 7 rates: synthetic NTSC writer (14386 rows/s) + --shm reader, push mode and --front */
    for (int front = 0; front < 2; front++) {
        char shm[64];
        snprintf(shm, sizeof shm, "/tmp/tps_%d_rows.shm", (int)getpid());
        int fd = open(shm, O_CREAT | O_RDWR | O_TRUNC, 0644);
        (void)!ftruncate(fd, sizeof(sdr_rows_shm_t));
        sdr_rows_shm_t *m = mmap(0, sizeof *m, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        close(fd);
        m->version = SDR_ROWS_VERSION; m->w = SDR_ROWS_W; m->h = 240; m->magic = SDR_ROWS_MAGIC;
        munmap(m, sizeof *m);
        pid_t wp = fork();
        if (wp == 0) writer(shm, 3.6);
        const char *a0[] = { "--shm", "@SHM", "--dry-run", "--seconds", "3", "--log-pop", 0 };
        const char *a1[] = { "--shm", "@SHM", "--dry-run", "--front", "--seconds", "3", 0 };
        run(r, front ? "shm reader, --front" : "shm reader, push mode (3 buffers)", "ok", 0, 0, 0, 0, 10000, shm, front ? a1 : a0);
        int ws;
        waitpid(wp, &ws, 0);
        unlink(shm);
        unsigned long long n = rows_applied(r);
        const char *pa = strstr(r->log, "row age at push p50 ");
        double age = pa ? atof(pa + 20) : -1;
        CHECK(code_of(r) == 0 && (front ? (n > 3 * 12000 && n < 3 * 16000) : (n > 3 * 20000 && n < 3 * 46000)) &&
              has(r, "fields deferred 0 resync 0"),
              "%s: rows_applied %llu in 3 s = %.1f k/s (writer 14.4 k rows/s)%s%.2f ms", front ? "front" : "push", n, n / 3000.0,
              front ? "" : ", row age at push p50 ", front ? 0.0 : age); }

    printf("test_plane_sig: %s (%d failed)\n", fails ? "FAIL" : "PASS", fails);
    return fails ? 1 : 0;
}
