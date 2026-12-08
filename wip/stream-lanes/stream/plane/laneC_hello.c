/*
 * laneC_hello.c -- toolchain proof for bionic executables built with zig and stub libs (no NDK).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 *
 * Runs on the goggles from /data/local/tmp/odji/. CPU and file I/O only: it prints, checks the libc calls
 * sdr_plane_out needs (signal, clock, mmap, shared futex on a file of sdr_rows_shm_t size), then dlopen()s
 * libduml_hal.so and dlsym()s the display/HAL entry points. It NEVER calls any HAL or display function.
 * Exit code 0 = every check passed.
 */
#include "bionic_min.h"
#include "plane_hal.h"
#include "../sdr_rows_shm.h"

static const char *const LIBC_USED[] = {
    "__libc_init", "exit", "_exit", "getenv", "strtol", "strtoul", "atoi", "strcmp", "strncmp", "strlen",
    "strerror", "memcpy", "memset", "memcmp", "snprintf", "vsnprintf", "dprintf", "write", "read", "pwrite", "open",
    "close", "unlink", "access", "ftruncate", "lseek", "flock", "mmap", "munmap", "clock_gettime", "nanosleep",
    "usleep", "getpid", "gettid", "signal", "raise", "alarm", "syscall", "__errno", "calloc", "malloc", "free",
    "qsort", "__system_property_get", "dlopen", "dlsym", "dlerror", "dlclose",
};

static volatile int g_sig;
static void on_usr1(int s) { g_sig = s; }

static uint64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec;
}
static int cmp_int(const void *a, const void *b) { return *(const int *)a - *(const int *)b; }

static int fails;
#define CHECK(c, ...) do { int ok_ = !!(c); if (!ok_) fails++; dprintf(1, "%s ", ok_ ? "[ok]  " : "[FAIL]"); \
                           dprintf(1, __VA_ARGS__); dprintf(1, "\n"); } while (0)

int main(int argc, char **argv, char **envp) {
    dprintf(1, "laneC_hello: bionic exe built by zig without NDK; argc=%d argv0=%s pid=%d tid=%d\n",
            argc, argc > 0 ? argv[0] : "?", (int)getpid(), gettid());
    int nenv = 0;
    while (envp && envp[nenv]) nenv++;
    CHECK(argc >= 1 && envp && nenv > 0, "argv/envp from __libc_init (envc=%d)", nenv);
    CHECK(getenv("PATH") != 0, "getenv(PATH)");

    char sdk[96] = "", rel[96] = "";
    __system_property_get("ro.build.version.sdk", sdk);
    __system_property_get("ro.build.version.release", rel);
    dprintf(1, "  android sdk=%s release=%s\n", sdk, rel);

    int nlibc = (int)(sizeof(LIBC_USED) / sizeof(LIBC_USED[0])), lmiss = 0;
    for (int i = 0; i < nlibc; i++)
        if (!dlsym(RTLD_DEFAULT, LIBC_USED[i])) { lmiss++; dprintf(1, "  libc/libdl missing: %s\n", LIBC_USED[i]); }
    CHECK(lmiss == 0, "all %d libc/libdl symbols used by lane C resolve in the global scope", nlibc);

    char buf[128];
    snprintf(buf, sizeof buf, "%d %llu %.3f %s", -7, 18446744073709551615ull, 3.25, "s");
    CHECK(strcmp(buf, "-7 18446744073709551615 3.250 s") == 0, "snprintf -> '%s'", buf);

    int v[5] = { 5, 1, 4, 2, 3 };
    qsort(v, 5, sizeof(int), cmp_int);
    CHECK(v[0] == 1 && v[4] == 5, "qsort");

    uint64_t t0 = now_ns();
    struct timespec d = { 0, 10 * 1000 * 1000 };
    nanosleep(&d, 0);
    uint64_t dt = now_ns() - t0;
    CHECK(dt >= 10000000ull && dt < 60000000ull, "clock_gettime/nanosleep 10 ms -> %.3f ms", dt / 1e6);

    sighandler_t old = signal(SIGUSR1, on_usr1);
    raise(SIGUSR1);
    CHECK(old != SIG_ERR && g_sig == SIGUSR1, "signal()+raise(SIGUSR1) handler ran");
    signal(SIGUSR1, SIG_DFL);

    /* shared-memory reader path: file of sdr_rows_shm_t size, MAP_SHARED, shared futex */
    const char *path = "/data/local/tmp/odji/laneC_hello.shm";
    int fd = open(path, O_RDWR | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    CHECK(fd >= 0, "open %s (errno %d)", path, fd < 0 ? errno : 0);
    if (fd >= 0) {
        size_t sz = sizeof(sdr_rows_shm_t);
        int r = ftruncate(fd, (off_t)sz);
        sdr_rows_shm_t *m = r == 0 ? mmap(0, sz, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0) : MAP_FAILED;
        CHECK(m != MAP_FAILED, "ftruncate+mmap %zu bytes", sz);
        if (m != MAP_FAILED) {
            m->magic = SDR_ROWS_MAGIC;
            m->write_seq = 5;
            long w = syscall(NR_futex, &m->write_seq, FUTEX_WAKE, 0x7fffffff, 0, 0, 0);
            CHECK(w == 0, "futex WAKE (shared) -> %ld woken", w);
            struct timespec to = { 0, 1000000 };
            long a = syscall(NR_futex, &m->write_seq, FUTEX_WAIT, 4u, &to, 0, 0);
            int ea = errno;
            CHECK(a == -1 && ea == EAGAIN, "futex WAIT on stale value -> EAGAIN (r=%ld errno=%d)", a, ea);
            uint64_t f0 = now_ns();
            long b = syscall(NR_futex, &m->write_seq, FUTEX_WAIT, 5u, &to, 0, 0);
            int eb = errno;
            CHECK(b == -1 && eb == ETIMEDOUT, "futex WAIT 1 ms timeout -> ETIMEDOUT in %.3f ms (errno=%d)",
                  (now_ns() - f0) / 1e6, eb);
            munmap(m, sz);
        }
        close(fd);
        unlink(path);
    }

    /* informational for the lead (not counted): who we are and whether the HAL device nodes are R/W for us.
     * access() only checks permissions; nothing is opened. */
    char ctx[128] = "";
    int cfd = open("/proc/self/attr/current", O_RDONLY | O_CLOEXEC);
    if (cfd >= 0) { ssize_t k = read(cfd, ctx, sizeof ctx - 1); ctx[k > 0 ? k : 0] = 0; close(cfd); }
    for (char *c = ctx; *c; c++) if (*c == '\n') *c = 0;
    dprintf(1, "  info: uid=%ld selinux=%s\n", syscall(NR_getuid), ctx[0] ? ctx : "?");
    static const char *const NODES[] = { "/dev/dji_display", "/dev/ion0", "/data/local/tmp" };
    for (int i = 0; i < 3; i++)
        dprintf(1, "  info: access(%s, R|W) = %s\n", NODES[i], access(NODES[i], R_OK | W_OK) == 0 ? "yes" : "no");

    /* libduml_hal.so: dlopen + dlsym only. Nothing below calls into it. */
    void *h = dlopen("libduml_hal.so", RTLD_NOW | RTLD_GLOBAL);
    if (!h) { const char *e = dlerror(); dprintf(1, "  dlerror: %s\n", e ? e : "?"); }
    CHECK(h != 0, "dlopen(libduml_hal.so)");
    if (h) {
        plane_hal_t H;
        memset(&H, 0, sizeof H);
        int miss = plane_hal_resolve(&H, h, 1);
        CHECK(miss == 0, "dlsym: %d HAL/display symbols, %d required missing (none called)", PLANE_HAL_NSYMS, miss);
    }
    dprintf(1, "laneC_hello: %s (%d failed)\n", fails ? "FAIL" : "PASS", fails);
    return fails ? 1 : 0;
}
