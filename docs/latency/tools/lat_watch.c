/*
 * lat_watch.c - side-car stamper for the display hand-off (static aarch64, musl).
 *
 * Stamps, with CNTVCT_EL0 (same clock as lat_stamp.h in the daemon):
 *   - every IN_MOVED_TO of sdr-canvas.bin   (daemon's atomic rename = picture published)
 *   - every IN_OPEN / IN_CLOSE_NOWRITE of it (mod_sdr_view.so polled and read it; the mod binary
 *     calls usleep(50000) per loop, sv_worker_main @0x275c, so expect 0..50 ms here)
 * Read-only on the system: it only watches a directory in /data/local/tmp/odji.
 * Optional: --vsync-log N  writes 1 to /sys/module/dji_lcdc/parameters/vsync_log for N seconds,
 * then restores the original value (volatile module parameter; a reboot clears it anyway).
 *
 * Build: python -m ziglang cc -target aarch64-linux-musl -static -O2 -o lat_watch lat_watch.c
 * Run:   ./lat_watch /data/local/tmp/odji 600 > /data/local/tmp/odji/lat_watch.csv
 * Output CSV: cnt,event   (cnt = CNTVCT ticks; hz printed in the first line)
 */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/inotify.h>
#include <unistd.h>
#include <poll.h>

static inline uint64_t cnt(void)
{
    uint64_t v;
    __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(v) :: "memory");
    return v;
}

static inline uint64_t hz(void)
{
    uint64_t v;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(v));
    return v;
}

static const char *VS = "/sys/module/dji_lcdc/parameters/vsync_log";

static int read_param(char *out, size_t n)
{
    int fd = open(VS, O_RDONLY);
    if (fd < 0) return -1;
    ssize_t r = read(fd, out, n - 1);
    close(fd);
    if (r <= 0) return -1;
    out[r] = 0;
    return 0;
}

static void write_param(const char *v)
{
    int fd = open(VS, O_WRONLY);
    if (fd < 0) return;
    (void)!write(fd, v, strlen(v));
    close(fd);
}

int main(int argc, char **argv)
{
    const char *dir = argc > 1 ? argv[1] : "/data/local/tmp/odji";
    int secs = argc > 2 ? atoi(argv[2]) : 60;
    int vs_secs = 0;
    for (int i = 3; i + 1 < argc; i++)
        if (!strcmp(argv[i], "--vsync-log")) vs_secs = atoi(argv[i + 1]);

    int in = inotify_init1(IN_NONBLOCK);
    if (in < 0 || inotify_add_watch(in, dir, IN_OPEN | IN_CLOSE_NOWRITE | IN_MOVED_TO | IN_ACCESS) < 0) {
        perror("inotify");
        return 1;
    }
    char orig[32] = "0";
    int vs_on = 0;
    if (vs_secs > 0 && read_param(orig, sizeof(orig)) == 0) {
        write_param("1");
        vs_on = 1;
    }
    printf("# hz=%llu\ncnt,event\n", (unsigned long long)hz());
    uint64_t t_end = cnt() + (uint64_t)secs * hz();
    uint64_t t_vs_end = cnt() + (uint64_t)vs_secs * hz();
    char buf[4096] __attribute__((aligned(8)));
    struct pollfd p = { in, POLLIN, 0 };
    while (cnt() < t_end) {
        if (vs_on && cnt() >= t_vs_end) { write_param(orig); vs_on = 0; }
        if (poll(&p, 1, 100) <= 0) continue;
        uint64_t t = cnt();                     /* stamp at wake-up, before parsing */
        ssize_t n = read(in, buf, sizeof(buf));
        for (char *q = buf; n > 0 && q < buf + n;) {
            struct inotify_event *e = (struct inotify_event *)q;
            if (e->len && !strcmp(e->name, "sdr-canvas.bin")) {
                const char *k = (e->mask & IN_MOVED_TO) ? "published" :
                                (e->mask & IN_OPEN) ? "open" :
                                (e->mask & IN_ACCESS) ? "read" : "close";
                printf("%llu,%s\n", (unsigned long long)t, k);
            }
            q += sizeof(*e) + e->len;
        }
        fflush(stdout);
    }
    if (vs_on) write_param(orig);
    return 0;
}
