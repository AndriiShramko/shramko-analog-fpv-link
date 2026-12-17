/*
 * s2_usb3_ctl.c — Freestanding static aarch64 Linux usbfs USB 3.0 SuperSpeed client
 * for Sparrow2 s2_ap_hook (DJI Goggles N3, 2ca3:1020 interface 10: ep 0x0b / ep 0x8b).
 *
 * Zero libc dependencies (matches tools/die_usb/build.sh for E3T zv300 kernel).
 *
 * Usage:
 *   s2_usb3_ctl ping
 *   s2_usb3_ctl r32 <hex_addr> [dec_count]
 *   s2_usb3_ctl w32 <hex_addr> <hex_val>
 *   s2_usb3_ctl read <hex_addr> <hex_len> <outfile>
 *   s2_usb3_ctl iq <outfile> [hex_len] [hex_cfg] [hex_mux0] [hex_mux1]
 *   s2_usb3_ctl iqarm [hex_cfg] [hex_len] [hex_mux0] [hex_mux1]
 *   s2_usb3_ctl stream [hex_total] [decim] [ant|mask|word<<8] [shift] [outfile|-]
 *   s2_usb3_ctl streamraw [hex_total] [ant_hex] [bw_dec] [tap_dec] [outfile|-]
 *   s2_usb3_ctl demods8 [hex_total] [ant_mask] [word] [outfile|-]
 *   s2_usb3_ctl ant [nf_hex] [n3|g3]
 *   s2_usb3_ctl restore
 *   s2_usb3_ctl benchtx [hex_bytes] [hex_addr]          (CMD_BENCH_TX; was `bench` before 2026-12-08)
 *   s2_usb3_ctl bench [flags_hex] [ant_hex] [bw_dec]    (CMD_AP_BENCH, G1; flags AP_BF_*, 0x10 = MPU dump; bw 0|3|4)
 *   s2_usb3_ctl phstream <chunks> <ant_mask> <flags> <out.ph|-> [ring=old|g2|c] [bw=0|3|4, 0 keep] [mhz=N] [secs=10]
 *                        [urbs=8] [urbkib=32] [inline: chunks 1..2000] (CMD_IQ_STREAM_PH, stream/stream_ph.h)
 *                        mhz=N is the M7 clock for the cycle -> us lines, NOT the RF channel (nothing is tuned; use
 *                        `tune <nf_hex>`). flags 0x80000 = ARM2 (round 9: settle gap, 3 x 200-tick start wait, tracker
 *                        probe + 20-tick re-arm, "arm2:" line); also a re-arm after a bench: `phstream 1 0x0c 0x84000 - inline`
 *                        flags 0x800000 = X2 (round 11: 2x-tolerant tracker, decimate 30.72 MS/s intervals by 2, "x2:" line)
 *   s2_usb3_ctl probe <addr_hex> <len_hex> <ms>         (CMD_AP_PROBE, read-only hash twice ms apart)
 *   s2_usb3_ctl armdiag [ant_hex] [hold_ticks] [probe_ticks] [flags_hex]   (CMD_AP_ARMDIAG: GOOD / BAD / NOSTART)
 *   s2_usb3_ctl fast <base_hex> [ms]                     (CMD_AP_FAST, zero-wait region; 0 = HOOK_RAM)
 */

typedef unsigned char      u8;
typedef unsigned short     u16;
typedef unsigned int       u32;
typedef unsigned long      u64;
typedef signed long        s64;
typedef unsigned long      size_t;

#define NULL ((void *)0)

/* lane B (2026-12-08): CMD_IQ_STREAM_PH / CMD_AP_BENCH / CMD_AP_PROBE, see stream/stream_ph.h and stream/ap_bench.h */
#include "stream/stream_ph.h"
#include "stream/ap_bench.h"
#include "stream/ap_ph_parse.h"
#include "stream/ap_fast.h"

/* Linux aarch64 syscall numbers */
#define SYS_ioctl         29
#define SYS_openat        56
#define SYS_close         57
#define SYS_getdents64    61
#define SYS_read          63
#define SYS_write         64
#define SYS_exit_group    94
#define SYS_clock_gettime 113

#define AT_FDCWD          (-100)
#define O_RDONLY          0
#define O_WRONLY          1
#define O_RDWR            2
#define O_CREAT           0100
#define O_TRUNC           01000
#define O_DIRECTORY       040000
#define CLOCK_MONOTONIC   1

/* Linux usbdevice_fs.h ioctls */
#define USBDEVFS_BULK             0xc0185502UL
#define USBDEVFS_SUBMITURB        0x8038550aUL
#define USBDEVFS_DISCARDURB       0x0000550bUL
#define USBDEVFS_REAPURB          0x4008550cUL
#define USBDEVFS_CLAIMINTERFACE   0x8004550fUL
#define USBDEVFS_RELEASEINTERFACE 0x80045510UL
#define USBDEVFS_URB_TYPE_BULK    3u

struct usbdevfs_bulktransfer {
    u32 ep;
    u32 len;
    u32 timeout;
    u32 _pad;
    void *data;
};

struct usbdevfs_urb {
    u8   type;
    u8   endpoint;
    int  status;
    u32  flags;
    void *buffer;
    int  buffer_length;
    int  actual_length;
    int  start_frame;
    int  number_of_packets;
    int  error_count;
    u32  signr;
    void *usercontext;
};

struct timespec {
    s64 tv_sec;
    s64 tv_nsec;
};

struct linux_dirent64 {
    u64 d_ino;
    s64 d_off;
    u16 d_reclen;
    u8  d_type;
    char d_name[];
};

#define VID_DJI         0x2ca3u
#define PID_SPARROW2    0x1020u
#define IFACE_BULK10    10u
#define EP_OUT          0x0bu
#define EP_IN           0x8bu

#define ODJI_MAGIC      0x494a444fu
#define CMD_PING        1u
#define CMD_R32         2u
#define CMD_W32         3u
#define CMD_READ_MEM    4u
#define CMD_IQ_CAPTURE  5u
#define CMD_BENCH_TX    6u
#define CMD_IQ_ARM_ONLY 7u
#define CMD_W32_BATCH    8u
#define CMD_TUNE_5G      9u
#define CMD_SET_BW       10u
#define CMD_SCAN_CH      11u
#define CMD_IQ_STREAM_I8     12u
#define CMD_IQ_STREAM_RAW    13u
#define CMD_RESTORE_DIGITAL  14u
#define CMD_IQ_DEMOD_S8      15u

struct __attribute__((packed)) odji_req {
    u32 magic, cmd, a0, a1, a2, a3;
};

struct __attribute__((packed)) odji_rsp {
    u32 magic, cmd, status, len;
};

static inline s64 sc6(u64 nr, u64 a0, u64 a1, u64 a2, u64 a3, u64 a4, u64 a5)
{
    register u64 x8 __asm__("x8") = nr;
    register u64 x0 __asm__("x0") = a0;
    register u64 x1 __asm__("x1") = a1;
    register u64 x2 __asm__("x2") = a2;
    register u64 x3 __asm__("x3") = a3;
    register u64 x4 __asm__("x4") = a4;
    register u64 x5 __asm__("x5") = a5;
    __asm__ volatile("svc #0"
                     : "+r"(x0)
                     : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5)
                     : "memory");
    return (s64)x0;
}

static s64 sys_open(const char *p, int flags, int mode)
{ return sc6(SYS_openat, (u64)AT_FDCWD, (u64)p, (u64)flags, (u64)mode, 0, 0); }
static s64 sys_close(int fd) { return sc6(SYS_close, (u64)fd, 0, 0, 0, 0, 0); }
static s64 sys_read(int fd, void *b, size_t n) { return sc6(SYS_read, (u64)fd, (u64)b, n, 0, 0, 0); }
static s64 sys_write(int fd, const void *b, size_t n) { return sc6(SYS_write, (u64)fd, (u64)b, n, 0, 0, 0); }
static s64 sys_ioctl(int fd, u64 req, void *arg) { return sc6(SYS_ioctl, (u64)fd, req, (u64)arg, 0, 0, 0); }
static s64 sys_getdents64(int fd, void *b, size_t n) { return sc6(SYS_getdents64, (u64)fd, (u64)b, n, 0, 0, 0); }
__attribute__((unused)) static void sys_exit(int code) { sc6(SYS_exit_group, (u64)code, 0, 0, 0, 0, 0); for(;;); }

static u64 now_us(void)
{
    struct timespec ts = {0, 0};
    sc6(SYS_clock_gettime, CLOCK_MONOTONIC, (u64)&ts, 0, 0, 0, 0);
    return (u64)ts.tv_sec * 1000000ULL + (u64)ts.tv_nsec / 1000ULL;
}

static size_t slen(const char *s) { size_t n = 0; while (s[n]) n++; return n; }
static int streq(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return (*a == 0 && *b == 0);
}
static int has_char(const char *s, char c) { while (*s) { if (*s++ == c) return 1; } return 0; }
static void scpy(char *d, const char *s) { while ((*d++ = *s++) != 0); }
static void scat(char *d, const char *s) { while (*d) d++; scpy(d, s); }

static void out_str(const char *s) { sys_write(1, s, slen(s)); }
static void err_str(const char *s) { sys_write(2, s, slen(s)); }

static void out_u64(u64 v)
{
    char b[24]; int i = 0;
    if (v == 0) { sys_write(1, "0", 1); return; }
    while (v) { b[i++] = (char)('0' + (v % 10)); v /= 10; }
    while (i--) sys_write(1, &b[i], 1);
}

static void out_s64(s64 v)
{
    if (v < 0) { sys_write(1, "-", 1); v = -v; }
    out_u64((u64)v);
}

static void out_hex32(u32 v)
{
    static const char H[] = "0123456789abcdef";
    char b[8];
    for (int i = 7; i >= 0; i--) { b[i] = H[v & 0xf]; v >>= 4; }
    sys_write(1, b, 8);
}

static u32 parse_hex(const char *s)
{
    u32 v = 0;
    if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) s += 2;
    while (*s) {
        char c = *s++;
        u32 d;
        if (c >= '0' && c <= '9') d = (u32)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (u32)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') d = (u32)(c - 'A' + 10);
        else break;
        v = (v << 4) | d;
    }
    return v;
}

static u32 parse_dec(const char *s)
{
    u32 v = 0;
    if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) return parse_hex(s);
    while (*s >= '0' && *s <= '9') v = v * 10u + (u32)(*s++ - '0');
    return v;
}

static u32 isqrt32_cli(u32 x)
{
    u32 r = 0u, bit = 1u << 30;
    while (bit > x) bit >>= 2;
    while (bit != 0u) {
        if (x >= r + bit) { x -= r + bit; r = (r >> 1) + bit; }
        else r >>= 1;
        bit >>= 2;
    }
    return r;
}

/* RMS x10 of one lane in a 2x2 int16 capture (8 bytes per sample pair). */
static u32 chain_rms_x10_cli(const u8 *raw, u32 nbytes, u32 word)
{
    u32 npairs = nbytes / 8u;
    if (npairs < 64u) return 0u;
    u32 n = npairs > 8192u ? 8192u : npairs;
    const short *s = (const short *)raw;
    s64 si = 0, sq = 0;
    for (u32 k = 0; k < n; k++) {
        si += s[4u * k + word * 2u + 0u];
        sq += s[4u * k + word * 2u + 1u];
    }
    s64 mi = si / (s64)n, mq = sq / (s64)n;
    u64 e = 0;
    for (u32 k = 0; k < n; k++) {
        s64 di = (s64)s[4u * k + word * 2u + 0u] - mi;
        s64 dq = (s64)s[4u * k + word * 2u + 1u] - mq;
        e += (u64)(di * di + dq * dq);
    }
    return isqrt32_cli((u32)((e * 100ULL) / n));
}

static int read_sys_str(const char *path, char *buf, size_t max)
{
    s64 fd = sys_open(path, O_RDONLY, 0);
    if (fd < 0) return -1;
    s64 n = sys_read((int)fd, buf, max - 1);
    sys_close((int)fd);
    if (n <= 0) return -1;
    buf[n] = 0;
    return 0;
}

static void fmt_3dec(char *dst, u32 v)
{
    dst[0] = (char)('0' + (v / 100u) % 10u);
    dst[1] = (char)('0' + (v / 10u) % 10u);
    dst[2] = (char)('0' + v % 10u);
    dst[3] = 0;
}

static int open_sparrow2_bulk10(void)
{
    s64 dfd = sys_open("/sys/bus/usb/devices", O_RDONLY | O_DIRECTORY, 0);
    if (dfd < 0) { err_str("ERROR: open /sys/bus/usb/devices\n"); return -1; }

    static u8 dbuf[8192];
    char devpath[64]; devpath[0] = 0;

    for (;;) {
        s64 n = sys_getdents64((int)dfd, dbuf, sizeof(dbuf));
        if (n <= 0) break;
        s64 pos = 0;
        while (pos < n) {
            struct linux_dirent64 *de = (struct linux_dirent64 *)(dbuf + pos);
            pos += de->d_reclen;
            const char *name = de->d_name;
            if (name[0] == '.' || has_char(name, ':')) continue;
            char p[160], tmp[32];

            scpy(p, "/sys/bus/usb/devices/"); scat(p, name); scat(p, "/idVendor");
            if (read_sys_str(p, tmp, sizeof(tmp)) != 0 || parse_hex(tmp) != VID_DJI) continue;

            scpy(p, "/sys/bus/usb/devices/"); scat(p, name); scat(p, "/idProduct");
            if (read_sys_str(p, tmp, sizeof(tmp)) != 0 || parse_hex(tmp) != PID_SPARROW2) continue;

            scpy(p, "/sys/bus/usb/devices/"); scat(p, name); scat(p, "/busnum");
            if (read_sys_str(p, tmp, sizeof(tmp)) != 0) continue;
            u32 bus = parse_dec(tmp);

            scpy(p, "/sys/bus/usb/devices/"); scat(p, name); scat(p, "/devnum");
            if (read_sys_str(p, tmp, sizeof(tmp)) != 0) continue;
            u32 dev = parse_dec(tmp);

            char b3[4], d3[4];
            fmt_3dec(b3, bus); fmt_3dec(d3, dev);
            scpy(devpath, "/dev/bus/usb/"); scat(devpath, b3); scat(devpath, "/"); scat(devpath, d3);
            break;
        }
        if (devpath[0]) break;
    }
    sys_close((int)dfd);

    if (!devpath[0]) { err_str("ERROR: 2ca3:1020 not found\n"); return -1; }
    s64 fd = sys_open(devpath, O_RDWR, 0);
    if (fd < 0) { err_str("ERROR: open usbfs failed\n"); return -1; }
    u32 iface = IFACE_BULK10;
    if (sys_ioctl((int)fd, USBDEVFS_CLAIMINTERFACE, &iface) < 0) {
        err_str("ERROR: CLAIMINTERFACE(10) failed\n");
        sys_close((int)fd);
        return -1;
    }
    return (int)fd;
}

static s64 bulk_xfer(int fd, u32 ep, void *buf, u32 len, u32 timeout_ms)
{
    struct usbdevfs_bulktransfer bt;
    bt.ep = ep; bt.len = len; bt.timeout = timeout_ms; bt._pad = 0; bt.data = buf;
    return sys_ioctl(fd, USBDEVFS_BULK, &bt);
}

static int bulk_read_exact(int fd, u8 *dst, u32 total, u32 timeout_ms)
{
    u32 got = 0;
    while (got < total) {
        u32 rem = total - got;
        u32 chunk = rem > 65536u ? 65536u : rem;
        s64 n = bulk_xfer(fd, EP_IN, dst + got, chunk, timeout_ms);
        if (n < 0) {
            err_str("ERROR: bulk IN rc="); out_s64(n); err_str("\n");
            return -1;
        }
        if (n == 0) continue;
        got += (u32)n;
    }
    return 0;
}

static int send_cmd_hdr(int fd, u32 cmd, u32 a0, u32 a1, u32 a2, u32 a3,
                        struct odji_rsp *rsp, u32 timeout_ms)
{
    struct odji_req req = { ODJI_MAGIC, cmd, a0, a1, a2, a3 };
    s64 n = bulk_xfer(fd, EP_OUT, &req, sizeof(req), 2000);
    if (n != (s64)sizeof(req)) {
        err_str("ERROR: bulk OUT rc="); out_s64(n); err_str("\n");
        return -1;
    }
    if (bulk_read_exact(fd, (u8 *)rsp, sizeof(*rsp), timeout_ms) != 0) return -1;
    if (rsp->magic != ODJI_MAGIC || rsp->cmd != cmd) {
        err_str("ERROR: bad rsp magic="); out_hex32(rsp->magic); err_str("\n");
        return -1;
    }
    return 0;
}

static int write_file_all(const char *path, const u8 *buf, u32 len)
{
    s64 fd = sys_open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) { err_str("ERROR: create outfile\n"); return -1; }
    u32 off = 0;
    while (off < len) {
        s64 n = sys_write((int)fd, buf + off, len - off);
        if (n <= 0) { sys_close((int)fd); return -1; }
        off += (u32)n;
    }
    sys_close((int)fd);
    return 0;
}

/* Static 2 MiB BSS transfer buffer (safe with -Wl,-z,max-page-size=4096) */
static u8 g_xfer_buf[2u * 1024u * 1024u];
#define RAW_ASYNC_URBS  8u
#define RAW_URB_CHUNK   65536u
static u8 g_async_buf[RAW_ASYNC_URBS][RAW_URB_CHUNK];

static void print_rate(u64 bytes, u64 dt_us)
{
    if (dt_us == 0) dt_us = 1;
    u64 ms_10 = (dt_us + 50ULL) / 100ULL;
    /* MB/s * 100 = bytes * 100 / (1048576 * dt_us / 1e6) = bytes * 1e8 / (1048576 * dt_us) */
    u64 mbs_100 = (bytes * 100000000ULL) / (1048576ULL * dt_us);
    out_u64(ms_10 / 10ULL); out_str("."); out_u64(ms_10 % 10ULL); out_str(" ms (");
    out_u64(mbs_100 / 100ULL); out_str(".");
    u64 frac = mbs_100 % 100ULL;
    if (frac < 10) out_str("0");
    out_u64(frac);
    out_str(" MB/s)");
}

/* ---------------- lane B helpers: async URB pump, sorting, fixed-point printing ---------------- */
#define SYS_nanosleep             101
#define USBDEVFS_REAPURBNDELAY    0x4008550dUL

static void sleep_us(u32 us)
{
    struct timespec ts = { 0, (s64)us * 1000 };
    sc6(SYS_nanosleep, (u64)&ts, 0, 0, 0, 0, 0);
}

typedef struct {
    int fd;
    u32 n, sz, queued;
    struct usbdevfs_urb urbs[RAW_ASYNC_URBS];
} upump_t;

static int up_submit(upump_t *p, struct usbdevfs_urb *u)
{
    u->status = 0; u->actual_length = 0; u->buffer_length = (int)p->sz;
    if (sys_ioctl(p->fd, USBDEVFS_SUBMITURB, u) < 0) return -1;
    p->queued++;
    return 0;
}

static int up_start(upump_t *p, int fd, u32 n, u32 sz)
{
    if (n < 1u) n = 1u;
    if (n > RAW_ASYNC_URBS) n = RAW_ASYNC_URBS;
    if (sz < 1024u) sz = 1024u;
    if (sz > RAW_URB_CHUNK) sz = RAW_URB_CHUNK;
    p->fd = fd; p->n = n; p->sz = sz; p->queued = 0;
    for (u32 i = 0; i < n; i++) {
        for (u32 b = 0; b < (u32)sizeof(p->urbs[i]); b++) ((volatile u8 *)&p->urbs[i])[b] = 0;
        p->urbs[i].type = USBDEVFS_URB_TYPE_BULK;
        p->urbs[i].endpoint = EP_IN;
        p->urbs[i].buffer = g_async_buf[i];
        p->urbs[i].usercontext = (void *)(u64)i;
        if (up_submit(p, &p->urbs[i]) != 0) return -1;
    }
    return 0;
}

/* Next completed URB, or NULL after timeout_ms. Status < 0 is returned to the caller as is. */
static struct usbdevfs_urb *up_wait(upump_t *p, u32 timeout_ms)
{
    u64 t0 = now_us();
    for (;;) {
        struct usbdevfs_urb *r = NULL;
        s64 rc = sys_ioctl(p->fd, USBDEVFS_REAPURBNDELAY, &r);
        if (rc >= 0 && r) { p->queued--; return r; }
        if (now_us() - t0 > (u64)timeout_ms * 1000ULL) return NULL;
        sleep_us(100);
    }
}

static void up_stop(upump_t *p)
{
    for (u32 i = 0; i < p->n; i++) sys_ioctl(p->fd, USBDEVFS_DISCARDURB, &p->urbs[i]);
    u64 t0 = now_us();
    while (p->queued > 0 && now_us() - t0 < 1000000ULL) {
        struct usbdevfs_urb *r = NULL;
        if (sys_ioctl(p->fd, USBDEVFS_REAPURBNDELAY, &r) >= 0 && r) p->queued--;
        else sleep_us(200);
    }
}

static int send_req_only(int fd, u32 cmd, u32 a0, u32 a1, u32 a2, u32 a3)
{
    struct odji_req req = { ODJI_MAGIC, cmd, a0, a1, a2, a3 };
    return bulk_xfer(fd, EP_OUT, &req, sizeof(req), 2000) == (s64)sizeof(req) ? 0 : -1;
}

static void sort_u32(u32 *a, u32 n)
{
    for (u32 gap = n / 2u; gap > 0u; gap /= 2u)
        for (u32 i = gap; i < n; i++) {
            u32 v = a[i], j = i;
            while (j >= gap && a[j - gap] > v) { a[j] = a[j - gap]; j -= gap; }
            a[j] = v;
        }
}

static u32 pct_u32(const u32 *sorted, u32 n, u32 pct)
{
    if (n == 0u) return 0u;
    u32 i = (u32)(((u64)(n - 1u) * pct + 50u) / 100u);
    return sorted[i];
}

/* value / 1000 with three decimals */
static void out_milli(u64 v)
{
    out_u64(v / 1000ULL); out_str(".");
    u64 f = v % 1000ULL;
    if (f < 100) out_str("0");
    if (f < 10) out_str("0");
    out_u64(f);
}

static void out_kv_hex(const char *k, u32 v) { out_str(k); out_str("=0x"); out_hex32(v); out_str(" "); }
static void out_kv_dec(const char *k, u64 v) { out_str(k); out_str("="); out_u64(v); out_str(" "); }

static int8_t g_cli_lut[FMK_LUT_SIZE];
static uint8_t g_cli_a8f[ABS8_FOLD_SIZE];   /* round 6: folded ABS8 table for the testvec check */
static uint32_t g_cli_tv[2u * APK_TV_STEPS];
static app_t g_app;
#define PH_M7_CAP (1u << 17)
static u32 g_m7[PH_M7_CAP], g_m7n[PH_M7_CAP], g_m7s[PH_M7_CAP];
#define PH_LAG_CAP (1u << 17)
static int64_t g_lag[PH_LAG_CAP];   /* round 12 step 3: per-record lag (us) for the "lag:" line */
static ap_bench_t g_cli_bench;
static ap_probe_t g_cli_probe;

/* bench: G1 numbers. cycles -> microseconds needs the clock: from the write pointer (15.36 or 7.68 MS/s). */
static int op_bench(int fd, u32 bfl, u32 ant, u32 bw)
{
    upump_t up;
    if (up_start(&up, fd, RAW_ASYNC_URBS, RAW_URB_CHUNK) != 0) { err_str("ERROR: SUBMITURB\n"); return 1; }
    if (send_req_only(fd, CMD_AP_BENCH, bfl, ant, bw, 0) != 0) { err_str("ERROR: bulk OUT\n"); up_stop(&up); return 1; }
    u32 got = 0, need = 0xffffffffu;
    while (got < need) {
        struct usbdevfs_urb *u = up_wait(&up, 10000);
        if (!u) { err_str("ERROR: bench reply timeout\n"); up_stop(&up); return 1; }
        if (u->status < 0) { err_str("ERROR: URB status\n"); up_stop(&up); return 1; }
        u32 a = (u32)u->actual_length;
        if (got + a > sizeof(g_xfer_buf)) a = (u32)sizeof(g_xfer_buf) - got;
        for (u32 i = 0; i < a; i++) g_xfer_buf[got + i] = ((const u8 *)u->buffer)[i];
        got += a;
        if (need == 0xffffffffu && got >= 16u) {
            const struct odji_rsp *r = (const struct odji_rsp *)g_xfer_buf;
            if (r->magic != ODJI_MAGIC || r->cmd != CMD_AP_BENCH) { err_str("ERROR: bad bench rsp\n"); up_stop(&up); return 1; }
            need = 16u + r->len;
            if (need > sizeof(g_xfer_buf)) { err_str("ERROR: bench len\n"); up_stop(&up); return 1; }
        }
        if (got < need && up_submit(&up, u) != 0) { err_str("ERROR: resubmit\n"); up_stop(&up); return 1; }
    }
    up_stop(&up);
    {
        u32 st = ((const struct odji_rsp *)g_xfer_buf)->status;
        if (st) { out_str("AP_BENCH rejected status=0x"); out_hex32(st); out_str(" (bw must be 0, 3 or 4)\n"); return 1; }
    }
    if (need - 16u < sizeof(ap_bench_t)) { err_str("ERROR: short bench\n"); return 1; }
    const u8 *src = g_xfer_buf + need - sizeof(ap_bench_t);
    for (u32 i = 0; i < (u32)sizeof(ap_bench_t); i++) ((u8 *)&g_cli_bench)[i] = src[i];
    const ap_bench_t *b = &g_cli_bench;
    if (b->magic != AP_BENCH_MAGIC || b->size != sizeof(ap_bench_t)) { err_str("ERROR: ap_bench_t magic/size\n"); return 1; }
    u64 rate = (b->bw_code == 3u) ? 7680000ULL : 15360000ULL;
    u64 hz = (b->wp_cal_steps) ? ((u64)b->wp_cal_cyc * rate) / b->wp_cal_steps : 0ULL;
    out_str("AP_BENCH v"); out_u64(b->version); out_str(" "); out_kv_hex("status", b->status); out_kv_hex("flags", b->flags);
    out_kv_dec("cyc_src", b->cyc_src); out_str("\n");
    out_str("timers: "); out_kv_hex("DEMCR", b->demcr_found); out_kv_hex("DWT_CTRL", b->dwt_ctrl_found);
    out_kv_hex("DWT_LSR", b->dwt_lsr_found); out_kv_hex("SYST_CSR", b->syst_csr); out_kv_hex("SYST_RVR", b->syst_rvr);
    out_kv_hex("SYST_CALIB", b->syst_calib); out_kv_dec("tick_n", b->tick_n); out_kv_dec("tick_cyc", b->tick_cyc);
    if (b->tick_n) { out_str("cyc_per_tick="); out_u64(b->tick_cyc / b->tick_n); }
    out_str("\n");
    out_str("dump: "); out_kv_hex("base", b->dump_base); out_kv_hex("ring", b->ring_base); out_kv_hex("len", b->ring_len);
    out_kv_hex("ant", b->ant_mask); out_kv_dec("bw", b->bw_code); out_kv_hex("l1c_bw_word", b->l1c_bw_word); out_str("\n");
    out_str("clock: wp_cal_steps="); out_u64(b->wp_cal_steps); out_str(" wp_cal_cyc="); out_u64(b->wp_cal_cyc);
    out_str(" -> M7 MHz (if "); out_u64(rate / 1000ULL); out_str(" kS/s) = "); out_milli(hz / 1000ULL); out_str("\n");
    out_str("wp granularity: reads="); out_u64(b->wp_reads); out_str(" loop_cyc="); out_u64(b->wp_read_cyc);
    if (b->wp_reads) { out_str(" cyc_per_read="); out_u64(b->wp_read_cyc / b->wp_reads); }
    out_str(" changes="); out_u64(b->wp_changes); out_str("\n  delta_bytes:");
    for (u32 i = 0; i < b->wp_changes && i < AP_BENCH_WP_N; i++) { out_str(" "); out_u64(b->wp_delta[i]); }
    out_str("\n  cyc_between:");
    for (u32 i = 0; i < b->wp_changes && i < AP_BENCH_WP_N; i++) { out_str(" "); out_u64(b->wp_dcyc[i]); }
    out_str("\n");
    static const char *rdn[6] = { "ring LDR ", "ring LDRD", "ring LDM8", "ram  LDR ", "ram  LDRD", "ram  LDM8" };
    const u32 rdv[6] = { b->rd_ring_ldr, b->rd_ring_ldrd, b->rd_ring_ldm8, b->rd_ram_ldr, b->rd_ram_ldrd, b->rd_ram_ldm8 };
    for (u32 i = 0; i < 6u; i++) {
        out_str("read "); out_str(rdn[i]); out_str(": "); out_u64(b->rd_bytes); out_str(" B in "); out_u64(rdv[i]);
        out_str(" cyc, B/cyc="); out_milli(rdv[i] ? ((u64)b->rd_bytes * 1000ULL) / rdv[i] : 0ULL);
        if (hz && rdv[i]) { out_str(", MB/s="); out_milli(((u64)b->rd_bytes * (hz / 1000ULL)) / rdv[i] / 1000ULL); }
        out_str("\n");
    }
    out_str("kernel: lut_build_cyc="); out_u64(b->lut_build_cyc); out_str(" steps="); out_u64(b->kern_steps);
    out_str(" ram_cyc="); out_u64(b->kern_ram_cyc); out_str(" ring_cyc="); out_u64(b->kern_ring_cyc);
    out_str(" ring_pair_cyc="); out_u64(b->kern_ring_pair_cyc);
    if (b->kern_steps) {
        out_str(" cyc/sample ram/ring/pair="); out_milli((u64)b->kern_ram_cyc * 1000ULL / b->kern_steps);
        out_str("/"); out_milli((u64)b->kern_ring_cyc * 1000ULL / b->kern_steps);
        out_str("/"); out_milli((u64)b->kern_ring_pair_cyc * 1000ULL / b->kern_steps);
        if (hz) {
            out_str(" budget_cyc/sample="); out_milli(hz * 1000ULL / rate);
        }
    }
    out_str("\n");
    /* version 3 (speed round): build layout, kernel matrix, record loop = kernel + DEV_WRITE */
    {
        static const char *rg[16] = { "ram", "dtcm", "itcm", "ring", "?", "?", "?", "?",
                                      "?", "?", "?", "?", "?", "?", "?", "other" };
        out_str("build: "); out_kv_hex("bits", b->build); out_kv_hex("dtcm_base", b->dtcm_base);
        out_kv_dec("dtcm_bytes", b->dtcm_bytes);
        out_str((b->build & AP_BLD_DTCM) ? "(table+staging in the CMD_AP_FAST region, records in ram)" : "(table+staging in hook ram)");
        if (b->status & AP_BS_FAST_BAD) out_str(" FAST REGION FAILED ITS CHECK: dropped, bench ran from hook ram");
        out_str("\n");
        for (u32 i = 0; i < b->kx_n && i < AP_BENCH_KX_N; i++) {
            u32 id = b->kx_id[i];
            out_str("kern["); out_u64(i); out_str("] table=");
            out_str((id & AP_KX_ABS8) ? ((id & AP_KX_D2) ? "abs8d2@" : "abs8@") : (id & AP_KX_LUT16) ? "lut16k@" : "fold4k@");
            out_str(rg[(id >> 4) & 15u]); out_str(" stage@"); out_str(rg[(id >> 8) & 15u]);
            out_str(" rec@"); out_str(rg[(id >> 12) & 15u]); out_str(" in@"); out_str(rg[(id >> 16) & 15u]);
            out_str((id & AP_KX_Q2) ? " q=both" : " q=one");
            if (id & AP_KX_OB) out_str(" +ob");
            out_str(" cyc="); out_u64(b->kx_cyc[i]);
            if (b->kern_steps) { out_str(" cyc/sample="); out_milli((u64)b->kx_cyc[i] * 1000ULL / b->kern_steps); }
            if (hz) { out_str(" budget="); out_milli(hz * 1000ULL / rate); }
            out_str("\n");
        }
        const u64 cpt = b->tick_n ? (u64)b->tick_cyc / b->tick_n : 0ULL;
        if (b->wp_cal_steps && b->wp_cal_cyc && cpt) {   /* round 6: budget from the measured step rate (1 tick = 1 ms) */
            u64 sps = (u64)b->wp_cal_steps * cpt * 1000ULL / b->wp_cal_cyc;
            out_str("budget: step_rate_kS/s(ticks)="); out_u64(sps / 1000ULL);
            out_str(" cyc/step="); out_milli((u64)b->wp_cal_cyc * 1000ULL / b->wp_cal_steps);
            out_str(" cyc/record(15360 steps)="); out_u64((u64)b->wp_cal_cyc * PH_CHUNK_SAMPLES / b->wp_cal_steps);
            out_str(" records/s_needed="); out_milli(sps * 1000ULL / PH_CHUNK_SAMPLES); out_str("\n");
        }
        if (b->version >= 4u) {
            out_str("abs8: a8_build_cyc="); out_u64(b->a8_build_cyc);
            out_str(b->a8_build_cyc ? "" : " (no TCM fast region: no ABS8, no ob; run `fast 57000` first)");
            out_str("\ncopy ob->ram: bytes="); out_u64(b->cp_bytes); out_str(" burst_cyc="); out_u64(b->cp_burst_cyc);
            out_str(" word_cyc="); out_u64(b->cp_word_cyc); out_str(" byte_cyc="); out_u64(b->cp_byte_cyc);
            if (b->cp_bytes) {
                out_str(" cyc/B burst/word/byte="); out_milli((u64)b->cp_burst_cyc * 1000ULL / b->cp_bytes);
                out_str("/"); out_milli((u64)b->cp_word_cyc * 1000ULL / b->cp_bytes);
                out_str("/"); out_milli((u64)b->cp_byte_cyc * 1000ULL / b->cp_bytes);
            }
            out_str("\nspinner: ok="); out_u64(b->spin_ok); out_str(" idle_cnt="); out_u64(b->spin_idle_cnt);
            out_str(" idle_cyc="); out_u64(b->spin_idle_cyc); out_str(" busy_cnt="); out_u64(b->spin_busy_cnt);
            out_str(" busy_cyc="); out_u64(b->spin_busy_cyc);
            out_str((b->spin_ok && b->spin_busy_cnt * 20u < b->spin_idle_cnt) ? " (below the command task: valid)"
                                                                               : " (NOT below the command task: sweep spin is not a CPU-free measure)");
            out_str("\n");
            for (u32 i = 0; i < AP_BENCH_SW_N; i++) {
                out_str("DEV_WRITE sweep "); out_u64(b->sw_size[i] / 1024u); out_str(" KiB x"); out_u64(b->sw_reps);
                out_str(": cyc/write="); out_u64(b->sw_reps ? b->sw_cyc[i] / b->sw_reps : 0u);
                out_str(" max="); out_u64(b->sw_max[i]); out_str(" fail="); out_u64(b->sw_fail[i]);
                if (hz && b->sw_cyc[i]) { out_str(" MB/s="); out_milli((u64)b->sw_size[i] * b->sw_reps * (hz / 1000ULL) / b->sw_cyc[i]); }
                out_str(" spin="); out_u64(b->sw_spin[i]);
                if (b->spin_idle_cnt && b->sw_cyc[i]) {
                    out_str(" cpu_free_pct=");
                    out_milli((u64)b->sw_spin[i] * b->spin_idle_cyc * 100000ULL / ((u64)b->spin_idle_cnt * b->sw_cyc[i]));
                }
                out_str("\n");
            }
        }
        if (b->rec_n && b->version >= 4u) {
            u64 n = b->rec_n, rtot = 0;
            for (u32 L = 0; L < b->rl_n && L < AP_BENCH_RL_N; L++) rtot += n * b->rl_len[L];
            const int have = (u64)(need - 16u) >= (u64)sizeof(ap_bench_t) + rtot;
            const u8 *rp = g_xfer_buf + need - sizeof(ap_bench_t) - (have ? (u32)rtot : 0u);
            if (have) { fmk_lut_build(g_cli_lut, APK_FULL_SCALE); abs8_fold_build(g_cli_a8f); apk_tv_gen(g_cli_tv, APK_TV_STEPS); }
            for (u32 L = 0; L < b->rl_n && L < AP_BENCH_RL_N; L++) {
                u32 id = b->rl_id[L];
                if (!b->rl_len[L]) { out_str("record loop["); out_u64(L); out_str("] not built (hook without AP_HOOK_FM)\n"); continue; }
                out_str("record loop["); out_u64(L); out_str("] ");
                out_str((id & AP_KX_ABS8) ? ((id & AP_KX_D2) ? "abs8d2" : "abs8") : (id & AP_KX_LUT16) ? "lut16k" : "fold4k");
                out_str((id & AP_KX_OB) ? "+ob" : " direct"); out_str(": n="); out_u64(n); out_str(" len="); out_u64(b->rl_len[L]);
                out_str(" cyc/record total="); out_u64(b->rl_total[L] / n); out_str(" kernel="); out_u64(b->rl_kern[L] / n);
                out_str(" dev_write="); out_u64(b->rl_write[L] / n); out_str(" write_share_pct=");
                out_milli(b->rl_total[L] ? (u64)b->rl_write[L] * 100000ULL / b->rl_total[L] : 0ULL);
                out_str(" fail="); out_u64(b->rl_fail[L]);
                if (b->wp_cal_steps) { out_str(" budget_cyc/record="); out_u64((u64)b->wp_cal_cyc * PH_CHUNK_SAMPLES / b->wp_cal_steps); }
                if (hz && b->rl_total[L]) {
                    out_str(" records/s="); out_milli(hz * n * 1000ULL / b->rl_total[L]);
                    if (b->rl_write[L]) { out_str(" dev_write_MB/s="); out_milli((u64)b->rl_len[L] * n * (hz / 1000ULL) / b->rl_write[L]); }
                }
                out_str("\n");
                if (!have) continue;
                app_t *P = &g_app;
                for (u32 i = 0; i < (u32)sizeof(*P); i++) ((volatile u8 *)P)[i] = 0;
                P->tv = g_cli_tv; P->lut = g_cli_lut; P->a8f = g_cli_a8f; P->tv_single = 1u; P->tv_word = 0u;
                u32 rb = (u32)(n * b->rl_len[L]);
                for (u32 o = 0; o < rb; o += 8192u) app_feed(P, rp + o, (rb - o < 8192u) ? rb - o : 8192u);
                rp += rb;
                out_str("record loop["); out_u64(L); out_str("] testvec: records="); out_u64(P->records);
                out_str(" checked="); out_u64(P->tv_checked); out_str(" mismatches="); out_u64(P->tv_mismatch);
                out_str(" seq_gaps="); out_u64(P->seq_gaps); out_str(" idx_gaps="); out_u64(P->idx_gaps);
                out_str((P->records == n && P->tv_checked && P->tv_mismatch == 0u) ? " PASS\n" : " FAIL\n");
            }
        }
    }
    if (b->version >= 5u) {   /* round 7, margin plan step 2 */
        out_str("v5 yield0: n="); out_u64(b->y0_n); out_str(" cyc/call="); out_u64(b->y0_n ? b->y0_cyc / b->y0_n : 0u);
        out_str(" max_cyc="); out_u64(b->y0_max); out_str(" tick_delta="); out_u64(b->y0_ticks);
        out_str(b->y0_ticks * 2u < b->y0_n ? " (no tick lost: YIELD0 usable)\n" : " (clamps to a tick: YIELD0 = 1-tick sleep)\n");
        u64 sh[2] = { 0, 0 };
        for (u32 i = 0; i < 2u; i++) {
            out_str("v5 preempt prio=0x"); out_hex32(b->pm_prio[i]); out_str((b->pm_ok >> i) & 1u ? " ok" : " NOT RUN");
            out_str(" windows="); out_u64(b->pm_wins); out_str("x"); out_u64(b->pm_win_ticks); out_str("ticks metered_cyc=");
            out_u64(b->pm_cyc[i]); out_str(" preempted_cyc="); out_u64(b->pm_pre_cyc[i]); out_str(" share_pct=");
            sh[i] = b->pm_cyc[i] ? (u64)b->pm_pre_cyc[i] * 100000ULL / b->pm_cyc[i] : 0u; out_milli(sh[i]);
            out_str(" n="); out_u64(b->pm_pre_n[i]); out_str(" longest_cyc="); out_u64(b->pm_pre_max[i]);
            if (hz) { out_str(" longest_us="); out_u64((u64)b->pm_pre_max[i] * 1000000ULL / hz); }
            out_str("\n");
        }
        if ((b->pm_ok & 3u) == 3u) {
            out_str("v5 stock need between 0x02 and 0x19 (starved by a 0x1a stream) share_pct=");
            out_milli(sh[1] > sh[0] ? sh[1] - sh[0] : 0u); out_str(" (SAFE 50 only if < half of 1/(SAFE+1))\n");
        }
        for (u32 i = 0; i < AP_E1_N; i++) {
            const u64 n = b->e1_n ? b->e1_n : 1u;
            out_str("v5 E1 DEV_WRITE "); out_u64(b->e1_size[i]); out_str(" B after_burn="); out_u64(b->e1_burn[i]);
            out_str(" n="); out_u64(b->e1_n); out_str(" mean_cyc="); out_u64(b->e1_sum[i] / n); out_str(" max_cyc=");
            out_u64(b->e1_max[i]); out_str(" calls/write="); out_milli((u64)b->e1_calls[i] * 1000ULL / n);
            out_str(" fail="); out_u64(b->e1_fail[i]); out_str("\n");
        }
        for (u32 i = 0; i < AP_B1_N; i++) {
            out_str("v5 B1 LDM"); out_u64(b->b1_regs[i]); out_str(" from 0x731d8000: n="); out_u64(b->b1_n);
            out_str(" cyc="); out_u64(b->b1_cyc[i]); out_str(" cyc/insn=");
            out_milli(b->b1_n ? (u64)b->b1_cyc[i] * 1000ULL / b->b1_n : 0u); out_str(" cyc/32B=");
            out_milli(b->b1_n && b->b1_regs[i] ? (u64)b->b1_cyc[i] * 8000ULL / ((u64)b->b1_n * b->b1_regs[i]) : 0u);
            out_str("\n");
        }
    }
    for (u32 i = 0; i < AP_BENCH_DW_N; i++) {
        out_str("DEV_WRITE "); out_u64(b->dw_size[i] / 1024u); out_str(" KiB: min_cyc="); out_u64(b->dw_min[i]);
        out_str(" max_cyc="); out_u64(b->dw_max[i]); out_str(" fail="); out_u64(b->dw_fail[i]);
        if (hz) {
            out_str(" min_us="); out_milli((u64)b->dw_min[i] * 1000000ULL / (hz / 1000ULL));
            out_str(" max_us="); out_milli((u64)b->dw_max[i] * 1000000ULL / (hz / 1000ULL));
        }
        out_str("\n");
    }
    out_str("scb: "); out_kv_hex("CPUID", b->cpuid); out_kv_hex("CCR", b->ccr); out_kv_hex("ACTLR", b->actlr);
    out_kv_hex("CLIDR", b->clidr); out_kv_hex("CTR", b->ctr); out_kv_hex("CCSIDR", b->ccsidr); out_kv_hex("CSSELR", b->csselr);
    out_str("\n     "); out_kv_hex("ITCMCR", b->itcmcr); out_kv_hex("DTCMCR", b->dtcmcr); out_kv_hex("AHBPCR", b->ahbpcr);
    out_kv_hex("CACR", b->cacr); out_kv_hex("AHBSCR", b->ahbscr); out_str("\n");
    out_str("mpu: "); out_kv_hex("TYPE", b->mpu_type); out_kv_hex("CTRL", b->mpu_ctrl); out_kv_hex("RNR_found", b->mpu_rnr_found);
    out_str((b->flags & AP_BF_MPU_DUMP) ? "\n" : "(regions not read: add flag 0x10)\n");
    out_str("bw_found: "); for (u32 i = 0; i < 4u; i++) { out_str(" 0x"); out_hex32(b->bw_found[i]); } out_str("\n");
    for (u32 i = 0; i < ((b->flags & AP_BF_MPU_DUMP) ? 16u : 0u); i++) {
        out_str("  R"); out_u64(i); out_str(" RBAR=0x"); out_hex32(b->mpu_rbar[i]); out_str(" RASR=0x"); out_hex32(b->mpu_rasr[i]);
        out_str("\n");
    }
    return 0;
}

/* phstream <chunks> <ant_mask> <flags> <out.ph|-> [ring=old|g2|c] [bw=N] [mhz=N] [secs=N] [urbs=N] [urbkib=N] [inline] */
static int op_phstream(int fd, int argc, char **argv)
{
    if (argc < 6) { err_str("usage: phstream <chunks> <ant_mask> <flags> <out.ph|-> [ring=old|g2|c] [bw=0|3|4 (0 keep)] [mhz=N] [secs=10] [urbs=8] [urbkib=32] [inline (chunks 1..2000)]\n"); return 2; }
    u32 chunks = parse_dec(argv[2]), ant = parse_hex(argv[3]), flags = parse_hex(argv[4]);
    const char *outpath = argv[5];
    u32 bw = 0u, mhz = 0u, secs = 10u, nurb = 8u, urbkib = 32u;   /* round 2: default keeps the scan BW (no write) */
    for (int i = 6; i < argc; i++) {
        const char *a = argv[i];
        if (streq(a, "ring=g2")) flags |= AP_PH_FLAG_RING_G2;
        else if (streq(a, "ring=c")) flags = (flags & ~AP_PH_FLAG_RING_G2) | AP_PH_FLAG_RING_C;   /* round 13 */
        else if (streq(a, "ring=old")) flags &= ~(AP_PH_FLAG_RING_G2 | AP_PH_FLAG_RING_C);
        else if (streq(a, "inline")) flags |= AP_PH_FLAG_INLINE;
        else if (a[0] == 'b' && a[1] == 'w' && a[2] == '=') bw = parse_dec(a + 3);
        else if (a[0] == 'm' && a[1] == 'h' && a[2] == 'z' && a[3] == '=') mhz = parse_dec(a + 4);
        else if (a[0] == 's' && a[1] == 'e' && a[2] == 'c' && a[3] == 's' && a[4] == '=') secs = parse_dec(a + 5);
        else if (a[0] == 'u' && a[1] == 'r' && a[2] == 'b' && a[3] == 's' && a[4] == '=') nurb = parse_dec(a + 5);
        else if (a[0] == 'u' && a[1] == 'r' && a[2] == 'b' && a[3] == 'k' && a[4] == 'i' && a[5] == 'b' && a[6] == '=') urbkib = parse_dec(a + 7);
        else { err_str("unknown option: "); err_str(a); err_str("\n"); return 2; }
    }
    if (ant == 0u) ant = 0x04u;
    if ((flags & AP_PH_FLAG_RING_C) && (flags & AP_PH_FLAG_X2)) {   /* round 13 review: the hook ignores X2 on the C ring */
        flags &= ~AP_PH_FLAG_X2;
        err_str("phstream: ring=c drops X2 (0x800000): a 2x lap of the C ring is 5.2 ticks\n");
    }
    if (AP_PH_Y0_REFUSED(flags)) {   /* round 8 step 2: r6 ABS8 + YIELD0 reset the M7 */
        err_str("phstream refused: YIELD0 (0x10000) is proven only with ABS8-D2 (0x4000); add 0x40000 (Y0_FORCE) to run it anyway\n");
        return 2;
    }
    u32 pair = ((ant & 0x0fu) & ((ant & 0x0fu) - 1u)) ? 1u : 0u;   /* same rule as the hook */
    s64 ofd = -1;
    if (!(outpath[0] == '-' && outpath[1] == 0)) {
        ofd = sys_open(outpath, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (ofd < 0) { err_str("ERROR: create out.ph\n"); return 1; }
    }
    app_t *P = &g_app;
    for (u32 i = 0; i < (u32)sizeof(*P); i += 4096u) ((volatile u8 *)P)[i] = 0; /* bss is zero; touch pages */
    if (flags & PH_FLAG_TESTVEC) {
        fmk_lut_build(g_cli_lut, APK_FULL_SCALE);
        apk_tv_gen(g_cli_tv, APK_TV_STEPS);
        P->tv = g_cli_tv; P->lut = g_cli_lut;
        abs8_fold_build(g_cli_a8f); P->a8f = g_cli_a8f;   /* round 6: ABS8 / ABS8-D2 testvec records */
        P->tv_single = pair ? 0u : 1u;
        P->tv_word = (flags & AP_PH_FLAG_WORD1) ? 1u : 0u;
    }
    P->m7 = g_m7; P->m7n = g_m7n; P->m7_cap = PH_M7_CAP;
    P->lag = g_lag; P->lag_cap = PH_LAG_CAP; P->lag_khz = (bw == 3u && !(flags & AP_PH_FLAG_X2)) ? 7680u : 15360u;
    upump_t up;
    if (up_start(&up, fd, nurb, urbkib * 1024u) != 0) { err_str("ERROR: SUBMITURB\n"); if (ofd >= 0) sys_close((int)ofd); return 1; }
    if (send_req_only(fd, CMD_IQ_STREAM_PH, chunks, ant, bw, flags) != 0) { err_str("ERROR: bulk OUT\n"); up_stop(&up); return 1; }
    u64 t0 = now_us(), t_last = t0, bytes = 0;
    int rc = 0;
    for (;;) {
        if (chunks && P->records >= chunks) break;
        if (P->end_found) break;                                  /* trailer: the hook ended or rejected the stream */
        if (now_us() - t0 > (u64)secs * 1000000ULL) break;
        struct usbdevfs_urb *u = up_wait(&up, 200);
        if (!u) {
            if (now_us() - t_last > 3000000ULL) { err_str("ERROR: no data for 3 s\n"); rc = 1; break; }
            continue;
        }
        if (u->status < 0) { err_str("ERROR: URB status="); out_s64(u->status); err_str("\n"); rc = 1; break; }
        u32 a = (u32)u->actual_length;
        if (a) {
            t_last = now_us();
            if (ofd >= 0) sys_write((int)ofd, u->buffer, a);
            P->now_us = t_last;                                   /* round 12 step 3: receive time of these records */
            app_feed(P, (const u8 *)u->buffer, a);
            bytes += a;
        }
        if (up_submit(&up, u) != 0) { err_str("ERROR: resubmit\n"); rc = 1; break; }
    }
    u64 dt = now_us() - t0;
    u64 rec_at_stop = P->records;
    /* stop: any command ends the stream; PING's reply marks the end of the drained bytes */
    P->rsp_cmd = CMD_PING;
    u32 drained = 0;
    if (send_req_only(fd, CMD_PING, 0, 0, 0, 0) == 0) {
        u64 ts = now_us();
        while (!P->rsp_found && now_us() - ts < 3000000ULL) {
            struct usbdevfs_urb *u = up_wait(&up, 200);
            if (!u) continue;
            if (u->status >= 0 && u->actual_length > 0) { P->now_us = now_us(); app_feed(P, (const u8 *)u->buffer, (u32)u->actual_length); drained += (u32)u->actual_length; }
            if (up_submit(&up, u) != 0) break;
        }
    }
    up_stop(&up);
    if (ofd >= 0) sys_close((int)ofd);
    out_str("PHSTREAM ant=0x"); out_hex32(ant); out_str(" flags=0x"); out_hex32(flags); out_str(" bw="); out_u64(bw);
    out_str(" ring="); out_str((flags & AP_PH_FLAG_RING_G2) ? "g2" : (flags & AP_PH_FLAG_RING_C) ? "c" : "old"); out_str("\n");
    out_str("records="); out_u64(rec_at_stop); out_str(" (+"); out_u64(P->records - rec_at_stop); out_str(" drained)");
    out_str(" payload="); out_u64(P->payload); out_str(" seq_gaps="); out_u64(P->seq_gaps);
    out_str(" idx_gaps="); out_u64(P->idx_gaps); out_str(" lost_steps="); out_u64(P->lost_steps);
    out_str(" skipped_bytes="); out_u64(P->skipped); out_str("\n");
    out_str("flags: gap="); out_u64(P->f_gap); out_str(" overrun="); out_u64(P->f_over); out_str(" lane_switch=");
    out_u64(P->f_switch); out_str(" lanes A/B/MRC="); out_u64(P->lanes[0]); out_str("/"); out_u64(P->lanes[1]);
    out_str("/"); out_u64(P->lanes[2]); out_str("\n");
    out_str("rate: "); out_u64(bytes); out_str(" B in "); print_rate(bytes, dt);
    if (P->last_idx > P->first_idx && dt) {
        out_str(" stream_steps="); out_u64(P->last_idx - P->first_idx);
    }
    out_str(" ping_reply="); out_u64(P->rsp_found); out_str(" drained_bytes="); out_u64(drained); out_str("\n");
    {   /* round 12 step 3: per-record lag (no trailer word free); air time only with TM (a3 0x8) */
        u32 L[4];
        app_lag_stats(g_lag, P->lag_n, L);
        out_str("lag: records="); out_u64(P->lag_n); out_str(" p50_us="); out_u64(L[0]); out_str(" p90_us="); out_u64(L[1]);
        out_str(" p99_us="); out_u64(L[2]); out_str(" max_us="); out_u64(L[3]);
        out_str((flags & AP_PH_FLAG_TM) ? " (USB receive time - record end index, minus the run's minimum; TM: index = air time)\n"
                                         : " (USB receive time - record end index, minus the run's minimum; no TM: writer stalls read as lag)\n");
    }
    out_str("lane B flags: foreign="); out_u64(P->f_foreign); out_str(" inline="); out_u64(P->f_inline); out_str("\n");
    if (P->end_found) {
        const ap_ph_end_t *E = &P->end;
        out_str("end: "); out_kv_hex("status", P->end_status); out_kv_dec("reason", E->reason);
        out_str("mode="); out_str(E->mode ? "inline " : "worker "); out_kv_dec("records", E->records);
        out_kv_dec("gaps", E->gaps); out_kv_dec("overruns", E->overruns); out_kv_dec("foreign", E->foreign);
        out_kv_dec("switches", E->switches); out_kv_dec("sleeps", E->sleeps); out_kv_dec("yields", E->yields);
        out_kv_dec("max_run_recs", E->max_run_recs); out_kv_dec("max_run_ticks", E->max_run_ticks);
        out_kv_dec("send_retries", E->send_retries); out_kv_dec("lap_est", E->lap_est); out_kv_dec("cps256", E->cps256);
        out_kv_dec("rate_khz", E->rate_khz); out_kv_dec("cmds_dropped", E->cmds_dropped); out_kv_dec("bw_written", E->bw_written);
        out_kv_dec("meas_steps", E->meas_steps); out_kv_dec("meas_cyc", E->meas_cyc);
        if (E->meas_steps) { out_str("cyc/step="); out_milli((u64)E->meas_cyc * 1000ULL / E->meas_steps); out_str(" (40.6 = 15.36 MS/s, 20.3 = 30.72 MS/s at 624 MHz) "); }
        out_str("bw_found:"); for (u32 i = 0; i < 4u; i++) { out_str(" 0x"); out_hex32(E->bw_found[i]); } out_str("\n");
        if (E->size >= 200u) {   /* round 7 (margin step 1): the time coverage headline and the loop's time split */
            const u64 W = E->wall_cyc ? E->wall_cyc : 1ULL, R = E->records ? E->records : 1ULL;
            const u64 parts = E->kern_cyc_sum + E->write_cyc_sum + E->sleep_cyc_forced + E->sleep_cyc_wait;
            /* round 8 step 1: headline = payload / (wall x step rate); the ring-index ratio is printed as a check */
            const u64 wt = (E->size >= 224u && E->wall_ticks) ? E->wall_ticks : E->wall_cyc / 624000ULL;
            const u64 cv = ap_cover_x1e5(E->payload_steps, wt, E->rate_khz);
            const u64 ci = E->stream_steps ? E->payload_steps * 100000ULL / E->stream_steps : 0ULL;
            out_str("COVERAGE covered_pct="); out_milli(cv);
            out_str(" (payload_steps/(wall_ticks x rate_khz) = real time coverage) wall_ticks="); out_u64(wt);
            out_str(E->size >= 224u ? "" : "(wall_cyc/624000)"); out_str(" payload_steps="); out_u64(E->payload_steps);
            out_str(" index_pct="); out_milli(ci); out_str((ci > cv ? ci - cv : cv - ci) * 100u > cv ? " INDEX_MISMATCH" : " index_ok");
            out_str(" stream_steps="); out_u64(E->stream_steps); out_str(" | secondary records/(records+gaps)_pct=");
            out_milli((u64)E->records * 100000ULL / ((u64)E->records + E->gaps ? (u64)E->records + E->gaps : 1ULL));
            out_str(" yield0="); out_str(E->safe_ticks ? "on" : "off"); out_kv_dec(" safe_ticks", E->safe_ticks);
            out_str("\n");
            out_str("time: wall_cyc="); out_u64(E->wall_cyc); out_str(" kern_pct="); out_milli(E->kern_cyc_sum * 100000ULL / W);
            out_str(" write_pct="); out_milli(E->write_cyc_sum * 100000ULL / W);
            out_str(" sleep_forced_pct="); out_milli(E->sleep_cyc_forced * 100000ULL / W);
            out_str(" sleep_wait_pct="); out_milli(E->sleep_cyc_wait * 100000ULL / W);
            out_str(" other_pct="); out_milli(E->wall_cyc > parts ? (E->wall_cyc - parts) * 100000ULL / W : 0ULL);
            out_str(" accounted_pct="); out_milli(parts * 100000ULL / W);
            out_str(" kern/rec="); out_u64(E->kern_cyc_sum / R); out_str(" write/rec="); out_u64(E->write_cyc_sum / R);
            out_str(" write_max="); out_u64(E->write_cyc_max); out_str(" write_calls="); out_u64(E->write_calls);
            out_str(" yield0s="); out_u64(E->yield0s); out_str(" sleep_max_cyc="); out_u64(E->sleep_cyc_max); out_str("\n");
            if (E->size >= 224u) {   /* round 8: guards of steps 1-3 */
                out_str("guards: tick_cyc="); out_u64(E->tick_cyc); out_str(" trk_rejects="); out_u64(E->trk_rejects);
                out_str(" forced_min_cyc="); out_u64(E->forced_min_cyc);
                out_str(E->safe_ticks && E->tick_cyc && E->yields && E->forced_min_cyc < E->tick_cyc - (E->tick_cyc >> 6)
                        ? " (SHORT: < 63/64 tick)" : "");
                out_str(" backlog_max_seen="); out_u64(E->backlog_max_seen); out_str(" piece_writes="); out_u64(E->piece_writes);
                out_str(" write_calls/rec="); out_milli(E->records ? (u64)E->write_calls * 1000ULL / E->records : 0ULL);
                out_str("\n");
                if (E->a3 & AP_PH_FLAG_X2)   /* round 11: no room for its counters in the 224 / 280 B trailer */
                    out_str("x2: on (2x windows / decimated samples not in the trailer; read covered, trk_rejects ~0 and "
                            "gaps: one GAP per 1x<->2x flip)\n");
            }
        } else {
            out_str("COVERAGE: trailer of "); out_u64(E->size); out_str(" B (hook before round 7): no time coverage\n");
        }
        if (E->size >= 280u) {   /* round 9: AP_PH_FLAG_ARM2 (0x80000) arm state; reads only on the goggles */
            out_str("arm2: attempts="); out_u64(E->arm_attempts);
            out_str(" start_ticks="); if (E->arm_start_ticks == 0xffffffffu) out_str("never"); else out_u64(E->arm_start_ticks);
            out_str(" hold_cyc="); out_u64(E->arm_hold_cyc);
            out_str(E->tick_cyc && E->arm_hold_cyc < E->tick_cyc ? " (SHORT: < 1 tick)" : "");
            out_str(" base=0x"); out_hex32(E->arm_dump_base);
            out_str(" ctl_found=0x"); out_hex32(E->arm_ctl_found); out_str(" ctl_last=0x"); out_hex32(E->arm_ctl_last);
            out_str(" cnt_last=0x"); out_hex32(E->arm_cnt_last); out_str(" wp_last=0x"); out_hex32(E->arm_wp_last);
            out_str(" nf_found=0x"); out_hex32(E->arm_nf_found); out_str(" nf_last=0x"); out_hex32(E->arm_nf_last);
            out_str(" probe_rej="); out_u64(E->arm_probe_rej[0]); out_str("/"); out_u64(E->arm_probe_rej[1]);
            out_str("/"); out_u64(E->arm_probe_rej[2]); out_str(" probe_reads="); out_u64(E->arm_probe_reads);
            out_str((E->arm_attempts && E->arm_probe_rej[E->arm_attempts - 1u < 3u ? E->arm_attempts - 1u : 2u])
                    ? " BAD_STATE (last probe saw rejects: bring up again)\n" : "\n");
        }
        if (P->end_status) {
            out_str("REJECTED: 0xe0000004 bw not 0/3/4, 0xe0000007 inline needs chunks 1..2000, 0xe0000008 no worker task, "
                    "0xe000000e ABS8 needs `fast 57000`, 0xe000000f FM needs a hook built with AP_HOOK_FM\n");
            rc = 1;
        }
    } else {
        out_str("end: no trailer seen\n");
    }
    u32 n = P->m7_n;
    if (n) {
        for (u32 i = 0; i < n; i++) g_m7s[i] = g_m7[i];
        sort_u32(g_m7s, n);
        out_str("m7_cycles p50="); out_u64(pct_u32(g_m7s, n, 50)); out_str(" p99="); out_u64(pct_u32(g_m7s, n, 99));
        out_str(" max="); out_u64(g_m7s[n - 1u]);
        for (u32 i = 0; i < n; i++) g_m7s[i] = g_m7n[i] ? (u32)(((u64)g_m7[i] * 1000ULL) / g_m7n[i]) : 0u;
        sort_u32(g_m7s, n);
        out_str(" cyc/sample p50="); out_milli(pct_u32(g_m7s, n, 50)); out_str(" p99="); out_milli(pct_u32(g_m7s, n, 99));
        if (mhz) {
            u64 rate_k = (P->end_found && P->end.rate_khz) ? (u64)P->end.rate_khz : ((bw == 3u) ? 7680ULL : 15360ULL);
            for (u32 i = 0; i < n; i++) g_m7s[i] = g_m7n[i] ? (u32)(((u64)g_m7[i] * rate_k * 1000ULL) / ((u64)mhz * g_m7n[i])) : 0u;
            sort_u32(g_m7s, n);
            out_str(" budget_share% p50="); out_milli(pct_u32(g_m7s, n, 50) / 10u); out_str(" p99=");
            out_milli(pct_u32(g_m7s, n, 99) / 10u);
        }
        out_str("\n");
    }
    if (P->tv) {
        out_str("testvec: checked="); out_u64(P->tv_checked); out_str(" mismatches="); out_u64(P->tv_mismatch);
        out_str(" records_flagged="); out_u64(P->f_testvec); out_str("\n");
        if (P->tv_mismatch || !P->tv_checked) rc = 1;
    }
    if (chunks && rec_at_stop < chunks) rc = 1;
    return rc;
}

static int op_probe(int fd, u32 addr, u32 len, u32 ms)
{
    struct odji_rsp rsp;
    if (send_cmd_hdr(fd, CMD_AP_PROBE, addr, len, ms, 0, &rsp, ms + 5000u) != 0) return 1;
    if (rsp.len != sizeof(ap_probe_t) || bulk_read_exact(fd, (u8 *)&g_cli_probe, rsp.len, 5000) != 0) {
        err_str("ERROR: probe reply\n");
        return 1;
    }
    const ap_probe_t *p = &g_cli_probe;
    out_str("PROBE "); out_kv_hex("addr", p->addr); out_kv_hex("len", p->len); out_kv_dec("ms", p->ms);
    out_kv_hex("status", rsp.status); out_str("\n");
    if (rsp.status) return 1;
    out_kv_dec("ticks_between", p->t1_tick - p->t0_tick); out_kv_dec("pass_cyc", p->pass_cyc);
    out_kv_hex("hash0", p->hash0); out_kv_hex("hash1", p->hash1);
    out_str("changed_blocks="); out_u64(p->changed_blocks); out_str("/"); out_u64(p->nblk);
    out_str(" blk_bytes=0x"); out_hex32(p->blk_bytes); out_str("\n");
    for (u32 i = 0; i < p->nblk; i++) {
        if (p->blk_hash0[i] == p->blk_hash1[i]) continue;
        out_str("  changed 0x"); out_hex32(p->addr + i * p->blk_bytes); out_str("\n");
    }
    out_str(p->changed_blocks ? "PROBE RESULT: region CHANGED\n" : "PROBE RESULT: region unchanged\n");
    return 0;
}

/* round 10: CMD_AP_ARMDIAG -- the arm lottery (GOOD / BAD / NOSTART) in ~0.5 s, see stream/ap_bench.h */
static ap_armdiag_t g_cli_armdiag;
static void out_i32(const char *k, int32_t v)
{
    out_str(k); out_str("=");
    if (v < 0) { out_str("-"); out_u64((u64)(-(int64_t)v)); } else out_u64((u64)v);
    out_str(" ");
}
static void out_slots(const char *k, const u32 *s)
{
    out_str(k); out_str("=");
    for (u32 i = 0; i < 4u; i++) { out_str("0x"); out_hex32(s[i]); out_str(i < 3u ? "," : " "); }
}
static int op_armdiag(int fd, u32 ant, u32 hold, u32 ticks, u32 fl)
{
    struct odji_rsp rsp;
    const u32 tmo = hold + AP_AD_WAIT + (ticks ? ticks : AP_AD_TICKS_DEF) + 5000u;
    if (send_cmd_hdr(fd, CMD_AP_ARMDIAG, ant, hold, ticks, fl, &rsp, tmo) != 0) return 1;
    if (rsp.len != sizeof(ap_armdiag_t) || bulk_read_exact(fd, (u8 *)&g_cli_armdiag, rsp.len, 5000) != 0) {
        err_str("ERROR: armdiag reply (hook without CMD_AP_ARMDIAG?)\n");
        return 1;
    }
    const ap_armdiag_t *g = &g_cli_armdiag;
    const ap_diag_cnt_t *d = &g->d;
    out_str("ARMDIAG "); out_kv_hex("ant", g->ant_mask); out_kv_dec("hold_ticks", g->hold_ticks);
    out_kv_dec("probe_ticks", g->probe_ticks); out_kv_hex("flags", g->flags); out_kv_hex("status", rsp.status); out_str("\n");
    if (rsp.status || g->magic != AP_ARMDIAG_MAGIC) return 1;
    out_str("found: "); out_kv_hex("base", g->base); out_kv_hex("ctl", g->ctl_found); out_kv_hex("cnt", g->cnt_found);
    out_kv_hex("wp", g->wp_found); out_kv_hex("nf", g->nf_found); out_slots("slots", g->slot_found); out_str("\n");
    out_str("arm: "); out_kv_dec("bw_written", g->bw_written); out_kv_dec("hold_cyc", g->hold_cyc);
    out_str("start_ticks="); if (g->start_ticks == 0xffffffffu) out_str("never "); else { out_u64(g->start_ticks); out_str(" "); }
    out_str("\n");
    const u64 mss_x1000 = d->sum_cyc ? (u64)d->sum_steps * d->tick_cyc / d->sum_cyc : 0u;   /* steps per tick = kS/ms */
    out_str("rate: "); out_kv_dec("intervals", d->n); out_kv_dec("x1", d->x1); out_kv_dec("x2", d->x2);
    out_kv_dec("stall", d->stall); out_kv_dec("other", d->other); out_kv_dec("outs", d->outs); out_kv_dec("longs", d->longs);
    out_kv_dec("flips", d->flips); out_kv_dec("r_min_x1000", d->n ? d->r_min : 0u); out_kv_dec("r_max_x1000", d->r_max);
    out_str("mean_kS/s="); out_u64(mss_x1000); out_str(" (15360 = 15.36 MS/s, 30720 = 2x)\n");
    out_str("nf: ");
    for (u32 k = 0; k < 2u; k++) {
        if (!(d->nf_x1[k] | d->nf_x2[k])) continue;
        out_str("0x"); out_hex32(d->nf_val[k]); out_str("(x1 "); out_u64(d->nf_x1[k]); out_str(", x2 "); out_u64(d->nf_x2[k]);
        out_str(") ");
    }
    out_kv_dec("more", d->nf_more); out_str("\n");
    out_str("content x1: "); out_i32("n", g->corr_x1[0]); out_i32("r1", g->corr_x1[1]); out_i32("r2", g->corr_x1[2]);
    out_i32("even_odd", g->corr_x1[3]); out_str("| x2: "); out_i32("n", g->corr_x2[0]); out_i32("r1", g->corr_x2[1]);
    out_i32("r2", g->corr_x2[2]); out_i32("even_odd", g->corr_x2[3]); out_str("(x1000)\n");
    out_str("last: "); out_kv_hex("ctl", g->ctl_last); out_kv_hex("cnt", g->cnt_last); out_kv_hex("wp", g->wp_last);
    out_kv_hex("nf", g->nf_last); out_slots("slots", g->slot_last); out_str("\n");
    static const char *const vn[4] = { "GOOD", "BAD", "NOSTART", "ODD" };
    out_str("ARMDIAG RESULT: "); out_str(g->verdict < 4u ? vn[g->verdict] : "?");
    out_str(g->verdict == AP_AD_BAD ? " (pointer at 2x part of the time: bring up again or try a corrective)\n" : "\n");
    return 0;
}

/* round 4: CMD_AP_FAST -- choose the hook's zero-wait region (stream/ap_fast.h); base 0 = back to HOOK_RAM */
static ap_fast_t g_cli_fast;
static int op_fast(int fd, u32 base, u32 ms)
{
    struct odji_rsp rsp;
    if (send_cmd_hdr(fd, CMD_AP_FAST, base, ms, 0, 0, &rsp, ms + 5000u) != 0) return 1;
    if (rsp.len != sizeof(ap_fast_t) || bulk_read_exact(fd, (u8 *)&g_cli_fast, rsp.len, 5000) != 0) {
        err_str("ERROR: fast reply\n");
        return 1;
    }
    const ap_fast_t *f = &g_cli_fast;
    out_str("FAST "); out_kv_hex("base", f->base); out_kv_hex("bytes", f->bytes); out_kv_dec("ms", f->ms);
    out_kv_hex("status", rsp.status); out_kv_hex("active", f->active); out_str("\n");
    out_kv_dec("words", f->words); out_kv_dec("nonzero", f->nonzero); out_kv_dec("rw_bad", f->rw_bad);
    out_kv_dec("sub_bad", f->sub_bad); out_kv_dec("check_cyc", f->check_cyc);
    if (f->first_bad != 0xffffffffu) {
        out_kv_hex("first_bad_addr", f->base + 4u * f->first_bad); out_kv_hex("read", f->first_val);
        out_kv_hex("expected", f->first_exp);
    }
    out_str("\n");
    out_str(rsp.status == 0u ? "FAST RESULT: region usable, stream and bench use it\n"
            : rsp.status == AP_FAST_ST_USED ? "FAST RESULT: region not zero (in use), nothing written\n"
            : rsp.status == AP_FAST_ST_RW ? "FAST RESULT: write-readback FAILED (no memory / alias / stuck), not used\n"
            : "FAST RESULT: bad request\n");
    return rsp.status ? 1 : 0;
}

int c_main(int argc, char **argv)
{
    if (argc < 2) {
        err_str("Usage: s2_usb3_ctl <ping|r32|w32|read|iq|iqarm|tune|bw|scan|stream|streamraw|demods8|ant|restore|bench> ...\n"
                "  ant [nf_hex] [n3|g3]                 probe RXDFE chains (RMS)\n"
                "  demods8 [total_hex] [ant_mask] [word] [out|-]  AP FM-S8 phase stream\n");
        return 2;
    }

    int fd = open_sparrow2_bulk10();
    if (fd < 0) return 1;

    int rc = 0;
    const char *op = argv[1];

    if (streq(op, "ping")) {
        struct odji_rsp rsp;
        u32 info[8];
        if (send_cmd_hdr(fd, CMD_PING, 0, 0, 0, 0, &rsp, 3000) != 0 ||
            rsp.len > sizeof(info) ||
            bulk_read_exact(fd, (u8 *)info, rsp.len, 3000) != 0) { rc = 1; goto out; }
        out_str("PONG tick="); out_u64(info[0]);
        out_str(" dump_id=0x"); out_hex32(info[1]);
        out_str(" dump_cfg=0x"); out_hex32(info[2]);
        out_str(" dump_dst=0x"); out_hex32(info[3]);
        out_str(" rxdfetop=0x"); out_hex32(info[4]);
        out_str(" rfc_id=0x"); out_hex32(info[5]);
        out_str(" txpool="); out_u64(info[6]); out_str("x"); out_u64(info[7]);
        out_str("\n");
    } else if (streq(op, "r32") && argc >= 3) {
        u32 addr = parse_hex(argv[2]);
        u32 cnt  = (argc >= 4) ? parse_dec(argv[3]) : 1u;
        if (cnt > 512u) cnt = 512u;
        struct odji_rsp rsp;
        u32 buf[512];
        if (send_cmd_hdr(fd, CMD_R32, addr, cnt, 0, 0, &rsp, 3000) != 0 ||
            bulk_read_exact(fd, (u8 *)buf, rsp.len, 3000) != 0) { rc = 1; goto out; }
        for (u32 i = 0; i < rsp.len / 4u; i += 4u) {
            out_str("0x"); out_hex32(addr + i * 4u); out_str(":");
            for (u32 j = 0; j < 4u && (i + j) < rsp.len / 4u; j++) {
                out_str(" "); out_hex32(buf[i + j]);
            }
            out_str("\n");
        }
    } else if (streq(op, "w32") && argc >= 4) {
        u32 addr = parse_hex(argv[2]);
        u32 val  = parse_hex(argv[3]);
        struct odji_rsp rsp;
        u32 rb = 0;
        if (send_cmd_hdr(fd, CMD_W32, addr, val, 0, 0, &rsp, 3000) != 0 ||
            bulk_read_exact(fd, (u8 *)&rb, 4, 3000) != 0) { rc = 1; goto out; }
        out_str("W32 0x"); out_hex32(addr); out_str(" = 0x"); out_hex32(val);
        out_str(" -> rb=0x"); out_hex32(rb); out_str("\n");
    } else if (streq(op, "read") && argc >= 5) {
        u32 addr = parse_hex(argv[2]);
        u32 len  = parse_hex(argv[3]);
        if (len > sizeof(g_xfer_buf)) len = sizeof(g_xfer_buf);
        /* round 5: refuse reads outside the physical TCM / plain-RAM windows (stream/ap_fast.h) unless "force" */
        u32 force = (argc >= 6 && streq(argv[5], "force")) ? AP_READ_FORCE : 0u;
        if (apk_read_ok(addr, len, force) != 0u) {
            err_str("READ refused: outside ITCM 0x10000..0x9ffff, DTCM 0x20000000..0x2009ffff, 0x61000000..0x611fffff,"
                    " 0x73000000..0x733fffff (add 'force' as the 5th argument)\n");
            rc = 1; goto out;
        }
        u64 t0 = now_us();
        struct odji_rsp rsp;
        if (send_cmd_hdr(fd, CMD_READ_MEM, addr, len, force, 0, &rsp, 5000) != 0) { rc = 1; goto out; }
        if (rsp.status != 0u) { err_str("READ refused by the hook: status=0x"); out_hex32(rsp.status); err_str("\n"); rc = 1; goto out; }
        if (bulk_read_exact(fd, g_xfer_buf, rsp.len, 10000) != 0) { rc = 1; goto out; }
        u64 dt = now_us() - t0;
        if (write_file_all(argv[4], g_xfer_buf, rsp.len) != 0) { rc = 1; goto out; }
        out_str("READ 0x"); out_hex32(addr); out_str(" len="); out_u64(rsp.len);
        out_str(" -> "); out_str(argv[4]); out_str(" in "); print_rate(rsp.len, dt); out_str("\n");
    } else if (streq(op, "iq") && argc >= 3) {
        u32 len  = (argc >= 4) ? parse_hex(argv[3]) : 0x0012c000u;
        u32 cfg  = (argc >= 5) ? parse_hex(argv[4]) : 0x00103100u;
        u32 ant  = (argc >= 6) ? parse_hex(argv[5]) : 0x0000000cu;
        u32 sfc  = (argc >= 7) ? parse_hex(argv[6]) : 0x0000ffffu;
        if (len > sizeof(g_xfer_buf)) len = sizeof(g_xfer_buf);
        u64 t0 = now_us();
        struct odji_rsp rsp;
        if (send_cmd_hdr(fd, CMD_IQ_CAPTURE, cfg, len, ant, sfc, &rsp, 5000) != 0 ||
            bulk_read_exact(fd, g_xfer_buf, rsp.len, 10000) != 0) { rc = 1; goto out; }
        u64 dt = now_us() - t0;
        if (write_file_all(argv[2], g_xfer_buf, rsp.len) != 0) { rc = 1; goto out; }
        out_str("IQ_CAPTURE st=0x"); out_hex32(rsp.status);
        out_str(" cfg=0x"); out_hex32(cfg);
        out_str(" len="); out_u64(rsp.len);
        out_str(" -> "); out_str(argv[2]); out_str(" in "); print_rate(rsp.len, dt); out_str("\n");
        out_str("First 8 words:");
        u32 *w = (u32 *)g_xfer_buf;
        for (u32 i = 0; i < 8 && (i * 4u + 4u) <= rsp.len; i++) {
            out_str(" "); out_hex32(w[i]);
        }
        out_str("\n");
    } else if (streq(op, "iqarm")) {
        u32 cfg  = (argc >= 3) ? parse_hex(argv[2]) : 0x00130101u;
        u32 len  = (argc >= 4) ? parse_hex(argv[3]) : 0x00010000u;
        u32 mux0 = (argc >= 5) ? parse_hex(argv[4]) : 0x00000cffu;
        u32 mux1 = (argc >= 6) ? parse_hex(argv[5]) : 0x03f30c00u;
        struct odji_rsp rsp;
        u32 res[8];
        if (send_cmd_hdr(fd, CMD_IQ_ARM_ONLY, cfg, len, mux0, mux1, &rsp, 5000) != 0 ||
            bulk_read_exact(fd, (u8 *)res, rsp.len, 3000) != 0) { rc = 1; goto out; }
        out_str("IQ_ARM st=0x"); out_hex32(res[0]);
        out_str(" len=0x"); out_hex32(res[1]);
        out_str(" st2=0x"); out_hex32(res[2]);
        out_str(" cfg=0x"); out_hex32(res[3]);
        out_str(" w0..3="); out_hex32(res[4]); out_str(" "); out_hex32(res[5]);
        out_str(" "); out_hex32(res[6]); out_str(" "); out_hex32(res[7]); out_str("\n");
    } else if (streq(op, "tune") && argc >= 3) {
        u32 nf = parse_hex(argv[2]);
        struct odji_rsp rsp;
        u32 res[2] = {0, 0};
        if (send_cmd_hdr(fd, CMD_TUNE_5G, nf, 0, 0, 0, &rsp, 3000) != 0 ||
            rsp.len > sizeof(res) ||
            bulk_read_exact(fd, (u8 *)res, rsp.len, 3000) != 0) { rc = 1; goto out; }
        out_str("TUNE nf=0x"); out_hex32(nf);
        out_str(" status=0x"); out_hex32(rsp.status);
        out_str(" cur_nf=0x"); out_hex32(res[0]);
        out_str(" lock_ms="); out_u64(res[1]); out_str("\n");
        if (rsp.status != 0) rc = 1;
    } else if (streq(op, "bw") && argc >= 3) {
        u32 bw = parse_dec(argv[2]);
        struct odji_rsp rsp;
        u32 rb = 0;
        if (send_cmd_hdr(fd, CMD_SET_BW, bw, 0, 0, 0, &rsp, 3000) != 0 ||
            bulk_read_exact(fd, (u8 *)&rb, 4, 3000) != 0) { rc = 1; goto out; }
        out_str("BW code="); out_u64(bw);
        out_str(" status=0x"); out_hex32(rsp.status);
        out_str(" reg=0x"); out_hex32(rb); out_str("\n");
        if (rsp.status != 0) rc = 1;
    } else if (streq(op, "scan") && argc >= 3) {
        u32 nf = parse_hex(argv[2]);
        u32 cap_len = (argc >= 4) ? parse_hex(argv[3]) : 0x0003c000u;
        struct odji_rsp rsp;
        u32 res[8] = {0};
        u64 t0 = now_us();
        if (send_cmd_hdr(fd, CMD_SCAN_CH, nf, cap_len, 0, 0, &rsp, 4000) != 0 ||
            rsp.len > sizeof(res) ||
            bulk_read_exact(fd, (u8 *)res, rsp.len, 3000) != 0) { rc = 1; goto out; }
        u64 dt = now_us() - t0;
        out_str("SCAN nf=0x"); out_hex32(res[0]);
        out_str(" lock_ms="); out_u64(res[1]);
        out_str(" nsamp="); out_u64(res[2]);
        out_str(" rms2="); out_u64(res[4] / 100u); out_str(".");
        if ((res[4] % 100u) < 10u) out_str("0");
        out_u64(res[4] % 100u);
        out_str(" pk2="); out_u64(res[5]);
        out_str(" rms3="); out_u64(res[6] / 100u); out_str(".");
        if ((res[6] % 100u) < 10u) out_str("0");
        out_u64(res[6] % 100u);
        out_str(" pk3="); out_u64(res[7]);
        out_str(" dt_ms="); out_u64(dt / 1000u); out_str("\n");
        if (rsp.status != 0) rc = 1;
    } else if (streq(op, "stream")) {
        /* stream [total_hex] [decim] [ant_0or1] [shift] [outfile_or_dash] */
        u32 total = (argc >= 3) ? parse_hex(argv[2]) : 0x00400000u;
        u32 decim = (argc >= 4) ? parse_dec(argv[3]) : 2u;
        u32 ant   = (argc >= 5) ? parse_dec(argv[4]) : 0u;
        u32 shift = (argc >= 6) ? parse_dec(argv[5]) : 0u;
        const char *outpath = (argc >= 7) ? argv[6] : NULL;
        s64 ofd = -1;
        if (outpath && !(outpath[0] == '-' && outpath[1] == 0)) {
            ofd = sys_open(outpath, O_WRONLY | O_CREAT | O_TRUNC, 0644);
            if (ofd < 0) { err_str("ERROR: create stream outfile\n"); rc = 1; goto out; }
        }
        u64 t0 = now_us();
        struct odji_rsp rsp;
        if (send_cmd_hdr(fd, CMD_IQ_STREAM_I8, ant, decim, total, shift, &rsp, 5000) != 0) {
            if (ofd >= 0) sys_close((int)ofd);
            rc = 1; goto out;
        }
        u32 got = 0;
        while (got < rsp.len) {
            u32 rem = rsp.len - got;
            u32 chunk = rem > 32768u ? 32768u : rem;
            s64 n = bulk_xfer(fd, EP_IN, g_xfer_buf, chunk, 5000);
            if (n < 0) { err_str("ERROR: stream bulk IN rc="); out_s64(n); err_str("\n"); rc = 1; break; }
            if (n == 0) continue;
            if (ofd >= 0) sys_write((int)ofd, g_xfer_buf, (size_t)n);
            got += (u32)n;
        }
        if (ofd >= 0) sys_close((int)ofd);
        u64 dt = now_us() - t0;
        out_str("STREAM_I8 ant="); out_u64(ant);
        out_str(" decim="); out_u64(decim);
        out_str(" bytes="); out_u64(got);
        out_str(" in "); print_rate(got, dt); out_str("\n");
    } else if (streq(op, "streamraw")) {
        /* streamraw [total_hex] [ant_hex] [bw_dec] [tap_dec] [outfile_or_dash] [async] */
        u32 total = (argc >= 3) ? parse_hex(argv[2]) : 0x00800000u;
        u32 ant   = (argc >= 4) ? parse_hex(argv[3]) : 0x04u;
        u32 bw    = (argc >= 5) ? parse_dec(argv[4]) : 0u;
        u32 tap   = (argc >= 6) ? parse_dec(argv[5]) : 1u;
        const char *outpath = (argc >= 7) ? argv[6] : NULL;
        int want_async = (argc >= 8 && streq(argv[7], "async")) ? 1 : 0;
        s64 ofd = -1;
        if (outpath && !(outpath[0] == '-' && outpath[1] == 0)) {
            ofd = sys_open(outpath, O_WRONLY | O_CREAT | O_TRUNC, 0644);
            if (ofd < 0) { err_str("ERROR: create streamraw outfile\n"); rc = 1; goto out; }
        }
        u64 t0 = now_us();
        struct odji_rsp rsp;
        if (send_cmd_hdr(fd, CMD_IQ_STREAM_RAW, total, ant, bw, tap, &rsp, 5000) != 0) {
            if (ofd >= 0) sys_close((int)ofd);
            rc = 1; goto out;
        }
        u32 expected = rsp.len;
        u32 got = 0;
        u32 queued = 0;
        u32 submitted = 0;
        int async_ok = want_async;
        struct usbdevfs_urb urbs[RAW_ASYNC_URBS];
        if (want_async) {
            for (u32 i = 0; i < RAW_ASYNC_URBS; i++) {
                for (u32 b = 0; b < (u32)sizeof(urbs[i]); b++) ((u8 *)&urbs[i])[b] = 0;
                u32 rem = expected - submitted;
                if (rem == 0) break;
                u32 chunk = rem > RAW_URB_CHUNK ? RAW_URB_CHUNK : rem;
                urbs[i].type = USBDEVFS_URB_TYPE_BULK;
                urbs[i].endpoint = EP_IN;
                urbs[i].buffer = g_async_buf[i];
                urbs[i].buffer_length = (int)chunk;
                urbs[i].usercontext = (void *)(u64)i;
                if (sys_ioctl(fd, USBDEVFS_SUBMITURB, &urbs[i]) < 0) {
                    async_ok = 0;
                    break;
                }
                submitted += chunk;
                queued++;
            }
        }
        if (async_ok && queued > 0) {
            while (queued > 0) {
                struct usbdevfs_urb *reaped = NULL;
                if (sys_ioctl(fd, USBDEVFS_REAPURB, &reaped) < 0 || !reaped) {
                    err_str("ERROR: REAPURB failed\n");
                    rc = 1;
                    break;
                }
                queued--;
                if (reaped->status < 0) {
                    err_str("ERROR: URB status="); out_s64(reaped->status); err_str("\n");
                    rc = 1;
                    break;
                }
                u32 alen = (u32)reaped->actual_length;
                if (alen > 0) {
                    if (ofd >= 0) sys_write((int)ofd, reaped->buffer, alen);
                    got += alen;
                }
                u32 rem = expected - submitted;
                if (rem > 0) {
                    u32 chunk = rem > RAW_URB_CHUNK ? RAW_URB_CHUNK : rem;
                    reaped->status = 0;
                    reaped->actual_length = 0;
                    reaped->buffer_length = (int)chunk;
                    if (sys_ioctl(fd, USBDEVFS_SUBMITURB, reaped) < 0) {
                        err_str("ERROR: resubmit URB failed\n");
                        rc = 1;
                        break;
                    }
                    submitted += chunk;
                    queued++;
                }
            }
            while (queued > 0) {
                struct usbdevfs_urb *reaped = NULL;
                for (u32 i = 0; i < RAW_ASYNC_URBS; i++) sys_ioctl(fd, USBDEVFS_DISCARDURB, &urbs[i]);
                if (sys_ioctl(fd, USBDEVFS_REAPURB, &reaped) < 0) break;
                queued--;
            }
        } else {
            for (u32 i = 0; i < queued; i++) {
                struct usbdevfs_urb *reaped = NULL;
                sys_ioctl(fd, USBDEVFS_DISCARDURB, &urbs[i]);
                sys_ioctl(fd, USBDEVFS_REAPURB, &reaped);
            }
            while (got < expected) {
                u32 rem = expected - got;
                u32 chunk = rem > 65536u ? 65536u : rem;
                s64 n = bulk_xfer(fd, EP_IN, g_xfer_buf, chunk, 5000);
                if (n < 0) { err_str("ERROR: streamraw bulk IN rc="); out_s64(n); err_str("\n"); rc = 1; break; }
                if (n == 0) continue;
                if (ofd >= 0) sys_write((int)ofd, g_xfer_buf, (size_t)n);
                got += (u32)n;
            }
        }
        if (ofd >= 0) sys_close((int)ofd);
        u64 dt = now_us() - t0;
        out_str("STREAM_RAW "); out_str(async_ok ? "async" : "sync");
        out_str(" ant=0x"); out_hex32(ant);
        out_str(" bw="); out_u64(bw);
        out_str(" tap="); out_u64(tap);
        out_str(" bytes="); out_u64(got);
        out_str(" in "); print_rate(got, dt); out_str("\n");
    } else if (streq(op, "ant")) {
        /* ant [nf_hex] [n3|g3] — probe each RXDFE chain and print RMS */
        u32 nf = (argc >= 3) ? parse_hex(argv[2]) : 0u;
        int g3 = (argc >= 4) ? (argv[3][0] == 'g' || argv[3][0] == 'G') : 0;
        struct odji_rsp rsp;
        if (nf) {
            if (send_cmd_hdr(fd, CMD_SET_BW, 4u, 0, 0, 0, &rsp, 3000) != 0) { rc = 1; goto out; }
            if (rsp.len) bulk_read_exact(fd, g_xfer_buf, rsp.len, 3000);
            if (send_cmd_hdr(fd, CMD_TUNE_5G, nf, 0, 0, 0, &rsp, 3000) != 0) { rc = 1; goto out; }
            if (rsp.len) bulk_read_exact(fd, g_xfer_buf, rsp.len, 3000);
        }
        static const u32 n3m[] = { 0x04u, 0x08u };
        static const u32 g3m[] = { 0x01u, 0x02u, 0x04u, 0x08u };
        const u32 *masks = g3 ? g3m : n3m;
        int nm = g3 ? 4 : 2;
        u32 best = 0u, best_rms = 0u;
        for (int i = 0; i < nm; i++) {
            if (send_cmd_hdr(fd, CMD_IQ_CAPTURE, 0x00103100u, 0x0003c000u, masks[i], 0xffffu,
                             &rsp, 4000) != 0) continue;
            if (rsp.len > sizeof(g_xfer_buf) ||
                bulk_read_exact(fd, g_xfer_buf, rsp.len, 5000) != 0) { rc = 1; goto out; }
            u32 rms = chain_rms_x10_cli(g_xfer_buf, rsp.len, 0u);
            u32 rms1 = chain_rms_x10_cli(g_xfer_buf, rsp.len, 1u);
            if (rms1 > rms) rms = rms1;
            out_str("mask=0x"); out_hex32(masks[i]); out_str(" rms="); out_u64(rms); out_str("\n");
            if (rms > best_rms) { best_rms = rms; best = masks[i]; }
        }
        out_str("BEST mask=0x"); out_hex32(best); out_str(" rms="); out_u64(best_rms); out_str("\n");
    } else if (streq(op, "demods8")) {
        /* demods8 [total_hex] [ant_mask] [word] [outfile|-] — AP FM-S8 phase stream */
        u32 total = (argc >= 3) ? parse_hex(argv[2]) : 0x00040000u;
        u32 ant   = (argc >= 4) ? parse_hex(argv[3]) : 0x04u;
        u32 word  = (argc >= 5) ? parse_dec(argv[4]) : 0u;
        const char *outpath = (argc >= 6) ? argv[5] : NULL;
        if (total > sizeof(g_xfer_buf)) total = sizeof(g_xfer_buf);
        struct odji_rsp rsp;
        u64 t0 = now_us();
        if (send_cmd_hdr(fd, CMD_IQ_DEMOD_S8, total, ant, 4u, (word & 1u),
                         &rsp, 5000) != 0) { rc = 1; goto out; }
        if (rsp.len > sizeof(g_xfer_buf) ||
            bulk_read_exact(fd, g_xfer_buf, rsp.len, 20000) != 0) { rc = 1; goto out; }
        u64 dt = now_us() - t0;
        out_str("DEMOD_S8 ant=0x"); out_hex32(ant); out_str(" word="); out_u64(word);
        out_str(" bytes="); out_u64(rsp.len); out_str(" in "); print_rate(rsp.len, dt); out_str("\n");
        if (outpath && !streq(outpath, "-")) {
            if (write_file_all(outpath, g_xfer_buf, rsp.len) != 0) { rc = 1; goto out; }
            out_str(" -> "); out_str(outpath); out_str("\n");
        }
    } else if (streq(op, "restore")) {
        struct odji_rsp rsp;
        u32 rb = 0;
        if (send_cmd_hdr(fd, CMD_RESTORE_DIGITAL, 0, 0, 0, 0, &rsp, 3000) != 0 ||
            bulk_read_exact(fd, (u8 *)&rb, 4, 3000) != 0) { rc = 1; goto out; }
        out_str("RESTORE_DIGITAL status=0x"); out_hex32(rsp.status);
        out_str(" scan_bw=0x"); out_hex32(rb); out_str("\n");
    } else if (streq(op, "bench")) {
        /* bench [flags_hex] [ant_hex] [bw_dec] -- CMD_AP_BENCH (G1); the old TX bench is `benchtx` */
        rc = op_bench(fd, (argc >= 3) ? parse_hex(argv[2]) : 0u, (argc >= 4) ? parse_hex(argv[3]) : 0x04u,
                      (argc >= 5) ? parse_dec(argv[4]) : 0u);
    } else if (streq(op, "phstream")) {
        rc = op_phstream(fd, argc, argv);
    } else if (streq(op, "probe")) {
        if (argc < 5) { err_str("usage: probe <addr_hex> <len_hex> <ms>\n"); rc = 2; goto out; }
        rc = op_probe(fd, parse_hex(argv[2]), parse_hex(argv[3]), parse_dec(argv[4]));
    } else if (streq(op, "armdiag")) {   /* round 10: armdiag [ant_hex] [hold_ticks] [probe_ticks] [flags_hex] */
        rc = op_armdiag(fd, (argc >= 3) ? parse_hex(argv[2]) : 0u, (argc >= 4) ? parse_dec(argv[3]) : 0u,
                        (argc >= 5) ? parse_dec(argv[4]) : 0u, (argc >= 6) ? parse_hex(argv[5]) : 0u);
    } else if (streq(op, "fast")) {
        if (argc < 3) { err_str("usage: fast <base_hex> [ms]\n"); rc = 2; goto out; }
        rc = op_fast(fd, parse_hex(argv[2]), (argc >= 4) ? parse_dec(argv[3]) : 200u);
    } else if (streq(op, "benchtx")) {
        u32 total = (argc >= 3) ? parse_hex(argv[2]) : 0x00800000u; /* 8 MiB */
        u32 src   = (argc >= 4) ? parse_hex(argv[3]) : 0x731d8000u;
        u64 t0 = now_us();
        struct odji_rsp rsp;
        if (send_cmd_hdr(fd, CMD_BENCH_TX, total, src, 0, 0, &rsp, 5000) != 0) { rc = 1; goto out; }
        u32 got = 0;
        while (got < rsp.len) {
            u32 rem = rsp.len - got;
            u32 chunk = rem > 65536u ? 65536u : rem;
            s64 n = bulk_xfer(fd, EP_IN, g_xfer_buf, chunk, 5000);
            if (n < 0) { err_str("ERROR: bench bulk IN\n"); rc = 1; goto out; }
            got += (u32)n;
        }
        u64 dt = now_us() - t0;
        out_str("BENCH src=0x"); out_hex32(src); out_str(" bytes="); out_u64(got);
        out_str(" in "); print_rate(got, dt); out_str("\n");
    } else {
        err_str("Unknown op\n");
        rc = 2;
    }

out:
    {
        u32 iface = IFACE_BULK10;
        sys_ioctl(fd, USBDEVFS_RELEASEINTERFACE, &iface);
    }
    sys_close(fd);
    return rc;
}

__attribute__((naked)) void _start(void)
{
    __asm__ volatile(
        "ldr x0, [sp]\n"
        "add x1, sp, #8\n"
        "bl c_main\n"
        "mov x8, #94\n"
        "svc #0\n"
    );
}
