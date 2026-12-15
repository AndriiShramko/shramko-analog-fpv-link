/*
 * s2_sdr_daemon.c — Freestanding aarch64 Sparrow2 Internal SDR Engine for DJI Goggles N3.
 *
 * Runs natively on N3 E3T Linux (ARM64 Cortex-A53, zero libc/libusb dependencies).
 * Bridges Sparrow2 USB 3.0 SuperSpeed (2ca3:1020 iface 10 / usb0bulk10, ep 0x0b/0x8b)
 * to the ODJI UI ecosystem:
 *   - /data/local/tmp/odji/menu.cmd       (native "ODJI" sidebar entry via mod_menu_inject)
 *   - /data/local/tmp/odji/analog.cmd     (mode/channel/scan/antenna/gain/capture from analog-menu)
 *   - /data/local/tmp/odji/analog.status  (atomic status: signal_db, scan_mask[88b], temp_c, frames, die)
 *   - /data/local/tmp/odji/scan-results.txt (per-channel live RF RSSI/peak table)
 *   - /data/local/tmp/odji/sdr-canvas.bin (640x360 ARGB live RF spectrum + waterfall + scanner + FM scope)
 *
 * Strictly receive-only on own hardware. Instant <100 ms DIGITAL <-> ANALOG switching
 * without rebooting Sparrow2 (toggles L1C BW 20/10 MHz + scan slots).
 *
 * Build:
 *   clang --target=aarch64-linux-gnu -mcpu=cortex-a53 -O2 -Wall -Wextra \
 *     -fno-stack-protector -nostdlib -nostdinc -fno-builtin -static \
 *     -Wl,--build-id=none -Wl,-z,noseparate-code -Wl,-z,max-page-size=4096 \
 *     -o s2_sdr_daemon s2_sdr_daemon.c
 */

typedef unsigned char      u8;
typedef signed char        s8;
typedef unsigned short     u16;
typedef short              s16;
typedef unsigned int       u32;
typedef int                s32;
typedef unsigned long long u64;
typedef long long          s64;
typedef unsigned long      size_t;
#define NULL ((void *)0)

#include "fm_cvbs_demod.h"
#include "analog_routes.h"
#include "cvbs_snap.h"

/* ---- Linux aarch64 syscall numbers ---- */
#define SYS_unlinkat      35
#define SYS_openat        56
#define SYS_close         57
#define SYS_getdents64    61
#define SYS_read          63
#define SYS_write         64
#define SYS_ioctl         29
#define SYS_nanosleep     101
#define SYS_clock_gettime 113
#define SYS_renameat      38
#define SYS_mkdirat       34
#define SYS_exit_group    94

#define AT_FDCWD          (-100)
#define O_RDONLY          0
#define O_WRONLY          1
#define O_RDWR            2
#define O_CREAT           0100
#define O_TRUNC           01000
#define O_DIRECTORY       040000
#define CLOCK_MONOTONIC   1

/* usbfs ioctls */
#define USBDEVFS_BULK             0xc0185502UL
#define USBDEVFS_CLAIMINTERFACE   0x8004550fUL
#define USBDEVFS_RELEASEINTERFACE 0x80045510UL

struct usbdevfs_bulktransfer {
    u32 ep;
    u32 len;
    u32 timeout;
    u32 _pad;
    void *data;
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

/* ---- ODJI Sparrow2 USB 3.0 protocol ---- */
#define VID_DJI          0x2ca3u
#define PID_SPARROW2     0x1020u
#define IFACE_BULK10     10u
#define EP_OUT           0x0bu
#define EP_IN            0x8bu

#define ODJI_MAGIC       0x494a444fu
#define CMD_PING         1u
#define CMD_R32          2u
#define CMD_W32          3u
#define CMD_READ_MEM     4u
#define CMD_IQ_CAPTURE   5u
#define CMD_BENCH_TX     6u
#define CMD_IQ_ARM_ONLY  7u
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

/* ---- IPC file paths (100% compatible with analog-menu v0.3.0 & menu-inject) ---- */
#define ODJI_DIR         "/data/local/tmp/odji"
#define PATH_ANALOG_ON   ODJI_DIR "/analog-on"
#define PATH_ANALOG_CMD  ODJI_DIR "/analog.cmd"
#define PATH_ANALOG_ST   ODJI_DIR "/analog.status"
#define PATH_ANALOG_TMP  ODJI_DIR "/analog.status.tmp"
#define PATH_MENU_CMD    ODJI_DIR "/menu.cmd"
#define PATH_SCAN_TXT    ODJI_DIR "/scan-results.txt"
#define PATH_CANVAS_BIN  ODJI_DIR "/sdr-canvas.bin"
#define PATH_CANVAS_TMP  ODJI_DIR "/sdr-canvas.bin.tmp"

/* Shared live canvas header (read by mods/mods/sdr-view/mod_sdr_view.so) */
#define SDR_CANVAS_MAGIC 0x5244534fu /* "OSDR" */
#define CANVAS_W         640u
#define CANVAS_H         360u

struct sdr_canvas_hdr {
    u32 magic;
    u32 w;
    u32 h;
    u32 seq;
    u32 mode;        /* 0=digital, 1=analog, 2=scanning */
    u32 freq_mhz;
    s32 signal_db;
    u32 ant_sel;     /* 0=AUTO, 1=ANT2, 2=ANT3 */
    u32 hsync_score; /* 0..100 analog video sync confidence */
    u32 reserved[7];
};

/* ---- Syscall wrappers ---- */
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

static s64 sys_open(const char *p, int f, int m) { return sc6(SYS_openat, (u64)AT_FDCWD, (u64)p, (u64)f, (u64)m, 0, 0); }
static s64 sys_close(int fd) { return sc6(SYS_close, (u64)fd, 0, 0, 0, 0, 0); }
static s64 sys_read(int fd, void *b, size_t n) { return sc6(SYS_read, (u64)fd, (u64)b, (u64)n, 0, 0, 0); }
static s64 sys_write(int fd, const void *b, size_t n) { return sc6(SYS_write, (u64)fd, (u64)b, (u64)n, 0, 0, 0); }
static s64 sys_ioctl(int fd, u64 req, void *a) { return sc6(SYS_ioctl, (u64)fd, req, (u64)a, 0, 0, 0); }
static s64 sys_getdents64(int fd, void *b, size_t n) { return sc6(SYS_getdents64, (u64)fd, (u64)b, (u64)n, 0, 0, 0); }
static s64 sys_rename(const char *o, const char *n) { return sc6(SYS_renameat, (u64)AT_FDCWD, (u64)o, (u64)AT_FDCWD, (u64)n, 0, 0); }
static s64 sys_unlink(const char *p) { return sc6(SYS_unlinkat, (u64)AT_FDCWD, (u64)p, 0, 0, 0, 0); }
static s64 sys_mkdir(const char *p, int m) { return sc6(SYS_mkdirat, (u64)AT_FDCWD, (u64)p, (u64)m, 0, 0, 0); }

static void sleep_ms(u32 ms)
{
    struct timespec ts;
    ts.tv_sec  = (s64)(ms / 1000u);
    ts.tv_nsec = (s64)((ms % 1000u) * 1000000u);
    sc6(SYS_nanosleep, (u64)&ts, 0, 0, 0, 0, 0);
}

static u64 now_us(void)
{
    struct timespec ts = {0, 0};
    sc6(SYS_clock_gettime, CLOCK_MONOTONIC, (u64)&ts, 0, 0, 0, 0);
    return (u64)ts.tv_sec * 1000000ULL + (u64)ts.tv_nsec / 1000ULL;
}

/* ---- Minimal freestanding string/format helpers ---- */
static size_t slen(const char *s) { size_t n = 0; while (s[n]) n++; return n; }
static int streq(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == 0 && *b == 0; }
static int starts_with(const char *s, const char *p) { while (*p) { if (*s++ != *p++) return 0; } return 1; }
static int has_char(const char *s, char c) { while (*s) { if (*s++ == c) return 1; } return 0; }
static void scpy(char *d, const char *s) { while ((*d++ = *s++) != 0); }
static void scat(char *d, const char *s) { while (*d) d++; scpy(d, s); }
static void mset(void *d, u8 v, size_t n) { u8 *p = (u8 *)d; while (n--) *p++ = v; }

static void out_str(const char *s) { sys_write(1, s, slen(s)); }
static void err_str(const char *s) { sys_write(2, s, slen(s)); }

static char *buf_str(char *p, const char *s) { while (*s) *p++ = *s++; *p = 0; return p; }
static char *buf_u64(char *p, u64 v)
{
    char t[24]; int i = 0;
    if (v == 0) { *p++ = '0'; *p = 0; return p; }
    while (v) { t[i++] = (char)('0' + (v % 10u)); v /= 10u; }
    while (i--) *p++ = t[i];
    *p = 0;
    return p;
}
static char *buf_s64(char *p, s64 v) { if (v < 0) { *p++ = '-'; v = -v; } return buf_u64(p, (u64)v); }
static char *buf_hex16(char *p, u32 v)
{
    static const char H[] = "0123456789abcdef";
    for (int i = 3; i >= 0; i--) *p++ = H[(v >> (i * 4)) & 0xf];
    *p = 0;
    return p;
}

static u32 parse_hex(const char *s)
{
    u32 v = 0;
    if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) s += 2;
    while (*s) {
        char c = *s++; u32 d;
        if (c >= '0' && c <= '9') d = (u32)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (u32)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') d = (u32)(c - 'A' + 10);
        else break;
        v = (v << 4) | d;
    }
    return v;
}

static s32 parse_dec(const char *s)
{
    while (*s == ' ' || *s == '\t') s++;
    int neg = 0;
    if (*s == '-') { neg = 1; s++; }
    if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) return (s32)parse_hex(s);
    s32 v = 0;
    while (*s >= '0' && *s <= '9') v = v * 10 + (*s++ - '0');
    return neg ? -v : v;
}

static u32 isqrt32(u32 x)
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

/* Approximate 20*log10(x) in dB for x >= 1 using 6.02 dB/bit + linear mantissa interpolation */
static s32 approx_20log10(u32 x)
{
    if (x <= 1u) return 0;
    u32 bit = 0;
    u32 t = x;
    while (t > 1u) { t >>= 1; bit++; }
    /* frac in [0, 1024): (x - (1<<bit)) / (1<<bit) */
    u32 base = 1u << bit;
    u32 frac = (bit >= 10u) ? ((x - base) >> (bit - 10u)) : ((x - base) << (10u - bit));
    /* 20*log10(2) = 6.0206 dB; scaled x10 -> 60.2 */
    u32 db_x10 = bit * 60u + (frac * 60u) / 1024u;
    return (s32)(db_x10 / 10u);
}

/* ---- Standard 11x8 FPV Band Table (exact match with mods/mods/analog-menu/analog_menu.c) ---- */
static const char *const BAND_NAMES[11] = {
    "A", "B", "E", "F", "R", "L", "D", "U", "O", "H", "X"
};

static const u16 BAND_FREQ[11][8] = {
    {5865,5845,5825,5805,5785,5765,5745,5725}, /* 0: A (Boscam A) */
    {5733,5752,5771,5790,5809,5828,5847,5866}, /* 1: B (Boscam B) */
    {5705,5685,5665,5645,5885,5905,5925,5945}, /* 2: E (Boscam E) */
    {5740,5760,5780,5800,5820,5840,5860,5880}, /* 3: F (Fatshark) */
    {5658,5695,5732,5769,5806,5843,5880,5917}, /* 4: R (Raceband) */
    {5333,5373,5413,5453,5493,5533,5573,5613}, /* 5: L (Lowband)  */
    {5362,5399,5436,5473,5510,5547,5584,5621}, /* 6: D */
    {5325,5348,5371,5394,5417,5440,5463,5486}, /* 7: U */
    {5474,5492,5510,5528,5546,5564,5582,5600}, /* 8: O */
    {5653,5703,5753,5803,5853,5903,5953,6003}, /* 9: H */
    {4990,5020,5050,5080,5110,5140,5170,5200}  /* 10: X */
};

/* Map frequency MHz -> Sparrow2 NF channel (returns 0 if outside calibrated N3 5 GHz ranges) */
static u32 mhz_to_nf(u32 mhz)
{
    if (mhz >= 5130u && mhz <= 5249u) return 2064u + (mhz - 5130u); /* Band 1: 0x0810..0x0887 */
    if (mhz >= 5470u && mhz <= 5969u) return 2284u + (mhz - 5470u); /* Expanded Band 4: 0x08ec..0x0adf */
    return 0u;
}

/* ---- USB 3.0 usbfs transport to 2ca3:1020 iface 10 ---- */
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
    if (dfd < 0) return -1;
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
            u32 bus = (u32)parse_dec(tmp);
            scpy(p, "/sys/bus/usb/devices/"); scat(p, name); scat(p, "/devnum");
            if (read_sys_str(p, tmp, sizeof(tmp)) != 0) continue;
            u32 dev = (u32)parse_dec(tmp);
            char b3[4], d3[4]; fmt_3dec(b3, bus); fmt_3dec(d3, dev);
            scpy(devpath, "/dev/bus/usb/"); scat(devpath, b3); scat(devpath, "/"); scat(devpath, d3);
            break;
        }
        if (devpath[0]) break;
    }
    sys_close((int)dfd);
    if (!devpath[0]) return -1;
    s64 fd = sys_open(devpath, O_RDWR, 0);
    if (fd < 0) return -1;
    u32 iface = IFACE_BULK10;
    if (sys_ioctl((int)fd, USBDEVFS_CLAIMINTERFACE, &iface) < 0) {
        sys_close((int)fd);
        return -1;
    }
    return (int)fd;
}

static void close_sparrow2_bulk10(int fd)
{
    if (fd < 0) return;
    u32 iface = IFACE_BULK10;
    sys_ioctl(fd, USBDEVFS_RELEASEINTERFACE, &iface);
    sys_close(fd);
}

static s64 bulk_xfer(int fd, u32 ep, void *buf, u32 len, u32 timeout_ms)
{
    struct usbdevfs_bulktransfer bt = { ep, len, timeout_ms, 0, buf };
    return sys_ioctl(fd, USBDEVFS_BULK, &bt);
}

static int bulk_read_exact(int fd, u8 *dst, u32 total, u32 timeout_ms)
{
    u32 got = 0;
    while (got < total) {
        u32 rem = total - got;
        u32 chunk = rem > 65536u ? 65536u : rem;
        s64 n = bulk_xfer(fd, EP_IN, dst + got, chunk, timeout_ms);
        if (n < 0) return -1;
        if (n == 0) continue;
        got += (u32)n;
    }
    return 0;
}

static int s2_cmd(int fd, u32 cmd, u32 a0, u32 a1, u32 a2, u32 a3,
                  struct odji_rsp *rsp, void *payload, u32 max_len, u32 tmo)
{
    struct odji_req req = { ODJI_MAGIC, cmd, a0, a1, a2, a3 };
    if (bulk_xfer(fd, EP_OUT, &req, sizeof(req), 2000) != (s64)sizeof(req)) return -1;
    if (bulk_read_exact(fd, (u8 *)rsp, sizeof(*rsp), tmo) != 0) return -1;
    if (rsp->magic != ODJI_MAGIC || rsp->cmd != cmd) return -1;
    if (rsp->len > 0) {
        if (!payload || rsp->len > max_len) return -1;
        if (bulk_read_exact(fd, (u8 *)payload, rsp->len, tmo) != 0) return -1;
    }
    return 0;
}

/* ---- Read E3T CPU/SoC temperature in Celsius ---- */
static s32 read_soc_temp_c(void)
{
    char tmp[32];
    if (read_sys_str("/sys/class/thermal/thermal_zone0/temp", tmp, sizeof(tmp)) == 0) {
        s32 v = parse_dec(tmp);
        if (v > 1000) v /= 1000;
        if (v >= 0 && v <= 125) return v;
    }
    return 42;
}

/* ---- Atomic file writer ---- */
static int write_file_atomic(const char *tmp_path, const char *final_path, const void *buf, size_t len)
{
    s64 fd = sys_open(tmp_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return -1;
    size_t off = 0;
    const u8 *p = (const u8 *)buf;
    while (off < len) {
        s64 n = sys_write((int)fd, p + off, len - off);
        if (n <= 0) { sys_close((int)fd); return -1; }
        off += (size_t)n;
    }
    sys_close((int)fd);
    sys_rename(tmp_path, final_path);
    return 0;
}

/* ---- Fixed-point 256-point Radix-2 FFT + FM Discriminator ---- */
/* Q15 sin table for angles 0..64 (0..pi/2), generated with round(32767*sin(k*pi/128)) */
static const s16 SIN_Q15[65] = {
        0,   804,  1608,  2410,  3212,  4011,  4808,  5602,
     6393,  7179,  7962,  8739,  9512, 10278, 11039, 11793,
    12539, 13279, 14010, 14732, 15446, 16151, 16846, 17530,
    18204, 18868, 19519, 20159, 20787, 21403, 22005, 22594,
    23170, 23731, 24279, 24811, 25329, 25832, 26319, 26790,
    27245, 27683, 28105, 28510, 28898, 29268, 29621, 29956,
    30273, 30571, 30852, 31113, 31356, 31580, 31785, 31971,
    32137, 32285, 32412, 32521, 32609, 32678, 32728, 32757,
    32767
};

static s16 lut_sin(u32 idx256)
{
    idx256 &= 255u;
    if (idx256 <= 64u)  return SIN_Q15[idx256];
    if (idx256 <= 128u) return SIN_Q15[128u - idx256];
    if (idx256 <= 192u) return (s16)(-SIN_Q15[idx256 - 128u]);
    return (s16)(-SIN_Q15[256u - idx256]);
}
static s16 lut_cos(u32 idx256) { return lut_sin(idx256 + 64u); }

static void fft256(s32 *re, s32 *im)
{
    /* Bit-reversal permutation */
    for (u32 i = 1u, j = 0u; i < 256u; i++) {
        u32 bit = 128u;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) {
            s32 tr = re[i]; re[i] = re[j]; re[j] = tr;
            s32 ti = im[i]; im[i] = im[j]; im[j] = ti;
        }
    }
    /* Radix-2 DIT stages */
    for (u32 len = 2u; len <= 256u; len <<= 1) {
        u32 half = len >> 1;
        u32 step = 256u / len;
        for (u32 i = 0u; i < 256u; i += len) {
            u32 ang = 0u;
            for (u32 j = 0u; j < half; j++) {
                s32 wr = lut_cos(ang);
                s32 wi = -lut_sin(ang);
                u32 u = i + j, v = u + half;
                s32 tr = (s32)(((s64)re[v] * wr - (s64)im[v] * wi) >> 15);
                s32 ti = (s32)(((s64)re[v] * wi + (s64)im[v] * wr) >> 15);
                re[v] = (re[u] - tr) >> 1;
                im[v] = (im[u] - ti) >> 1;
                re[u] = (re[u] + tr) >> 1;
                im[u] = (im[u] + ti) >> 1;
                ang += step;
            }
        }
    }
}

/* Fast integer FM phase discriminator: returns instantaneous freq in [-127, +127] */
static inline s32 fast_fm_discrim(s32 i0, s32 q0, s32 i1, s32 q1)
{
    /* z1 * conj(z0) = (i1*i0 + q1*q0) + j*(q1*i0 - i1*q0) */
    s32 dot   = i1 * i0 + q1 * q0;
    s32 cross = q1 * i0 - i1 * q0;
    s32 ad = dot < 0 ? -dot : dot;
    s32 ac = cross < 0 ? -cross : cross;
    s32 denom = ad + ac + 1;
    /* Octant-approximate atan2 scaled to [-127, +127] */
    s32 r;
    if (dot >= 0) {
        r = (cross * 64) / denom;
    } else {
        s32 sgn = (cross >= 0) ? 1 : -1;
        r = sgn * (127 - (ad * 64) / denom);
    }
    return r;
}

/* ---- Global daemon & DSP state (static BSS) ---- */
#define ANALOG_IQ_BYTES  0x001e0000u  /* 1,966,080 B = 16.00 ms @ 15.36 MSPS (1-ant un-duplicated) */
static u8  g_iq_buf[ANALOG_IQ_BYTES]; /* ~1.9 MiB I/Q capture buffer */
static s16 g_demod_iq[245760 * 2];    /* DC-centered de-interleaved I/Q for FM-CVBS demod */
static fm_cvbs_demod_t g_demod;
static int g_demod_inited;
static u32 g_psd_db[256];             /* latest 256-bin FFT PSD (0..100 dB) */
static u32 g_psd_peak[256];       /* peak-hold PSD */
static u8  g_waterfall[120][256]; /* 120-row scrolling waterfall */
static u32 g_wf_row;
static s8  g_fm_scope[512];       /* demodulated FM baseband waveform preview */
static u32 g_scan_rms[11][8];     /* x100 RMS from last channel scan */
static s32 g_scan_db[11][8];      /* estimated dBm from last channel scan */
static u8  g_scan_hit[11][8];     /* 1 = active carrier above noise floor */
static char g_scan_mask_hex[24] = "0000000000000000000000";

static struct {
    struct sdr_canvas_hdr hdr;
    u32 pixels[CANVAS_W * CANVAS_H];
} g_canvas;

/* Analog route / antenna selection (toggles exposed via analog.cmd, CLI and menu). */
static int             g_target_g3 = 0;
static odji_route_t    g_route = ODJI_ROUTE_HOST_I16;
static odji_ant_mode_t g_ant_mode = ODJI_ANT_AUTO;
static u32             g_ant_mask = 0x0cu;   /* effective hardware mask */
static u32             g_ant_word = 0u;      /* effective lane for single-chain routes */
static u32             g_ant_auto_mask = 0x04u;
static u32             g_ant_auto_word = 0u;
static u32             g_ant_scan_rms[8];    /* last AUTO scan, per probed mask */
static u32             g_ant_scan_mask[8];   /* mask for each g_ant_scan_rms entry */
static u32             g_ant_scan_n = 0u;
static u32             g_demod_rate = 15360000u;
static u32             g_last_hsync = 0u;
static u32             g_last_cvbs = 0u;

/* Snapshot CVBS decoder (cvbs_snap.c): every RXDFE ring snapshot is decoded on its own
 * (sync-locked lines placed from the V-sync broad pulse) into a persistent field, so the
 * non-continuous captures build one stable picture.  --legacy-demod restores fm_cvbs. */
static cvbs_snap_t     g_snap;
static int             g_use_snap = 1;
static u32             g_snap_rot = 0u;        /* ring rotation applied by unroll_iq_buf */
static u32             g_snap_need_bw = 0u;    /* 1 = re-assert bw_code 4 (15.36 MSPS) */
static u64             g_snap_t_last = 0u;
static u32             g_snap_fps_x10 = 0u;
static u32             g_snap_run_bytes = 0u;
static u32             g_snap_loop_ms = 0u;
static u32             g_snap_decode_ms = 0u;
static int             g_snap_mrc = 0;          /* last snapshot used both antennas */
/* Both analog antennas in one capture: [Ia,Qa,Ib,Qb] per step, same bytes per
 * step (and so the same time span) as a single antenna [I,Q,0,0]. */
#define ODJI_SNAP_MRC_MASK 0x0000000cu
/* Physical ring window [0x28000, 0xA0000) of 0x731d8000 is overwritten by a stock DMA
 * producer (dual-lane, 7.68 MSPS) during every capture: never decode it. */
#define ODJI_RING_FOREIGN_LO 0x00028000u
#define ODJI_RING_FOREIGN_HI 0x000a0000u

/* Tiny 5x7 ASCII bitmap font (uppercase + digits + symbols) for canvas HUD */
static u8 font5x7_row(char c, int r)
{
    if (c >= 'a' && c <= 'z') c = (char)(c - 'a' + 'A');
    static const u8 DIG[10][7] = {
        {0x0e,0x11,0x13,0x15,0x19,0x11,0x0e}, {0x04,0x0c,0x04,0x04,0x04,0x04,0x0e},
        {0x0e,0x11,0x01,0x06,0x08,0x10,0x1f}, {0x1e,0x01,0x01,0x0e,0x01,0x01,0x1e},
        {0x02,0x06,0x0a,0x12,0x1f,0x02,0x02}, {0x1f,0x10,0x1e,0x01,0x01,0x11,0x0e},
        {0x06,0x08,0x10,0x1e,0x11,0x11,0x0e}, {0x1f,0x01,0x02,0x04,0x08,0x08,0x08},
        {0x0e,0x11,0x11,0x0e,0x11,0x11,0x0e}, {0x0e,0x11,0x11,0x0f,0x01,0x02,0x0c}
    };
    static const u8 LET[26][7] = {
        {0x0e,0x11,0x11,0x1f,0x11,0x11,0x11}, {0x1e,0x11,0x11,0x1e,0x11,0x11,0x1e},
        {0x0e,0x11,0x10,0x10,0x10,0x11,0x0e}, {0x1c,0x12,0x11,0x11,0x11,0x12,0x1c},
        {0x1f,0x10,0x10,0x1e,0x10,0x10,0x1f}, {0x1f,0x10,0x10,0x1e,0x10,0x10,0x10},
        {0x0e,0x11,0x10,0x17,0x11,0x11,0x0f}, {0x11,0x11,0x11,0x1f,0x11,0x11,0x11},
        {0x0e,0x04,0x04,0x04,0x04,0x04,0x0e}, {0x07,0x02,0x02,0x02,0x02,0x12,0x0c},
        {0x11,0x12,0x14,0x18,0x14,0x12,0x11}, {0x10,0x10,0x10,0x10,0x10,0x10,0x1f},
        {0x11,0x1b,0x15,0x15,0x11,0x11,0x11}, {0x11,0x19,0x15,0x13,0x11,0x11,0x11},
        {0x0e,0x11,0x11,0x11,0x11,0x11,0x0e}, {0x1e,0x11,0x11,0x1e,0x10,0x10,0x10},
        {0x0e,0x11,0x11,0x11,0x15,0x12,0x0d}, {0x1e,0x11,0x11,0x1e,0x14,0x12,0x11},
        {0x0f,0x10,0x10,0x0e,0x01,0x01,0x1e}, {0x1f,0x04,0x04,0x04,0x04,0x04,0x04},
        {0x11,0x11,0x11,0x11,0x11,0x11,0x0e}, {0x11,0x11,0x11,0x11,0x11,0x0a,0x04},
        {0x11,0x11,0x11,0x15,0x15,0x1b,0x11}, {0x11,0x11,0x0a,0x04,0x0a,0x11,0x11},
        {0x11,0x11,0x0a,0x04,0x04,0x04,0x04}, {0x1f,0x01,0x02,0x04,0x08,0x10,0x1f}
    };
    if (r < 0 || r >= 7) return 0;
    if (c >= '0' && c <= '9') return DIG[c - '0'][r];
    if (c >= 'A' && c <= 'Z') return LET[c - 'A'][r];
    if (c == '-') return (r == 3) ? 0x1f : 0;
    if (c == '+') return (r == 3) ? 0x1f : (r >= 1 && r <= 5) ? 0x04 : 0;
    if (c == '.') return (r == 6) ? 0x04 : 0;
    if (c == ':') return (r == 2 || r == 5) ? 0x04 : 0;
    if (c == '|') return 0x04;
    if (c == '/') return (r >= 1 && r <= 5) ? (u8)(1u << (r - 1)) : 0;
    return 0;
}

static void px_fill(u32 x, u32 y, u32 w, u32 h, u32 col)
{
    for (u32 j = 0; j < h && (y + j) < CANVAS_H; j++) {
        u32 *row = &g_canvas.pixels[(y + j) * CANVAS_W];
        for (u32 i = 0; i < w && (x + i) < CANVAS_W; i++) row[x + i] = col;
    }
}

static void px_text(u32 x, u32 y, const char *s, u32 col)
{
    while (*s && x + 6 < CANVAS_W) {
        for (int r = 0; r < 7; r++) {
            u8 bits = font5x7_row(*s, r);
            for (int c = 0; c < 5; c++) {
                if (bits & (0x10u >> c)) {
                    if (y + (u32)r < CANVAS_H && x + (u32)c < CANVAS_W)
                        g_canvas.pixels[(y + (u32)r) * CANVAS_W + (x + (u32)c)] = col;
                }
            }
        }
        x += 6;
        s++;
    }
}

static u32 thermal_color(u8 v)
{
    /* Dark blue -> cyan -> green -> yellow -> bright red */
    u32 r, g, b;
    if (v < 64u)       { r = 4; g = v * 2u; b = 32u + v * 3u; }
    else if (v < 128u) { u32 t = v - 64u; r = 4; g = 128u + t * 2u; b = 224u - t * 3u; }
    else if (v < 192u) { u32 t = v - 128u; r = t * 4u; g = 255u; b = 32u - (t >> 1); }
    else               { u32 t = v - 192u; r = 255u; g = 255u - t * 4u; b = t * 2u; }
    return 0xff000000u | (r << 16) | (g << 8) | b;
}

static void render_canvas(u32 mode, u32 freq_mhz, const char *band_lbl, u32 ch_num,
                          s32 sig_db, u32 ant_sel, u32 hsync_score, u32 seq, int use_cvbs)
{
    g_canvas.hdr.magic       = SDR_CANVAS_MAGIC;
    g_canvas.hdr.w           = CANVAS_W;
    g_canvas.hdr.h           = CANVAS_H;
    g_canvas.hdr.seq         = seq;
    g_canvas.hdr.mode        = mode;
    g_canvas.hdr.freq_mhz    = freq_mhz;
    g_canvas.hdr.signal_db   = sig_db;
    g_canvas.hdr.ant_sel     = ant_sel;
    g_canvas.hdr.hsync_score = hsync_score;

    if (use_cvbs && g_use_snap) {
        cvbs_snap_blit_640x360(&g_snap, g_canvas.pixels, (int)CANVAS_W);
        /* slim 12 px HUD so the camera picture stays visible */
        px_fill(0, 0, CANVAS_W, 12, 0xb0102434);
        char hud[128], *p = hud;
        p = buf_str(p, band_lbl); p = buf_u64(p, ch_num);
        p = buf_str(p, " "); p = buf_u64(p, freq_mhz); p = buf_str(p, " ");
        p = buf_s64(p, sig_db); p = buf_str(p, "DBM ");
        p = buf_str(p, g_snap.is_pal ? "PAL " : "NTSC ");
        if (g_snap_mrc) p = buf_str(p, g_snap.lane_a_weight_pm == 500u ? "2ANT " : (g_snap.lane_a_weight_pm ? "ANT-A " : "ANT-B "));
        p = buf_str(p, "L"); p = buf_u64(p, g_snap.lines_written);
        p = buf_str(p, " "); p = buf_u64(p, g_snap_fps_x10 / 10u); p = buf_str(p, ".");
        p = buf_u64(p, g_snap_fps_x10 % 10u); p = buf_str(p, "FPS");
        px_text(4, 3, hud, 0xffe8f7ff);
        write_file_atomic(PATH_CANVAS_TMP, PATH_CANVAS_BIN, &g_canvas, sizeof(g_canvas));
        return;
    }
    if (use_cvbs) {
        fm_cvbs_blit_640x360(&g_demod, g_canvas.pixels, (int)CANVAS_W);
        px_fill(0, 0, CANVAS_W, 24, 0xd0102434);
        px_fill(0, 23, CANVAS_W, 1, 0xff2fd3c8);
        char hud[128], *p = hud;
        p = buf_str(p, "ODJI SDR ");
        p = buf_str(p, band_lbl); p = buf_u64(p, ch_num);
        p = buf_str(p, " "); p = buf_u64(p, freq_mhz); p = buf_str(p, "M | ");
        p = buf_s64(p, sig_db); p = buf_str(p, "dBm | ");
        p = buf_str(p, g_demod.detected_std == CVBS_STD_PAL ? "PAL " : "NTSC ");
        p = buf_str(p, g_demod.color_locked ? "CLR | H" : "BW | H");
        p = buf_u64(p, g_demod.hsync_count);
        p = buf_str(p, " V"); p = buf_u64(p, g_demod.vsync_count);
        px_text(8, 8, hud, 0xffe8f7ff);
        write_file_atomic(PATH_CANVAS_TMP, PATH_CANVAS_BIN, &g_canvas, sizeof(g_canvas));
        return;
    }

    /* Background */
    px_fill(0, 0, CANVAS_W, CANVAS_H, 0xff08121a);

    /* Top HUD bar (24 px) */
    px_fill(0, 0, CANVAS_W, 24, 0xff102434);
    px_fill(0, 23, CANVAS_W, 1, 0xff2fd3c8);
    char hud[128], *p = hud;
    p = buf_str(p, "ODJI SPARROW2 SDR | ");
    p = buf_str(p, mode == 2 ? "SCANNING " : (mode == 1 ? "ANALOG " : "DIGITAL "));
    p = buf_str(p, band_lbl); p = buf_u64(p, ch_num);
    p = buf_str(p, " "); p = buf_u64(p, freq_mhz); p = buf_str(p, " MHZ | ");
    p = buf_s64(p, sig_db); p = buf_str(p, " DBM | ");
    p = buf_str(p, odji_ant_label(g_ant_mode));
    p = buf_str(p, " "); p = buf_str(p, odji_route_label(g_route));
    p = buf_str(p, " | SYNC "); p = buf_u64(p, hsync_score);
    px_text(8, 8, hud, 0xffe8f7ff);

    /* Left top: 256-bin live RF Spectrum (x=12..524, y=32..148 -> 512x116) */
    px_fill(12, 32, 512, 116, 0xff050c12);
    for (u32 gy = 48; gy < 148; gy += 24) px_fill(12, gy, 512, 1, 0xff142636);
    px_fill(12 + 256, 32, 1, 116, 0xff244056); /* center freq marker */
    for (u32 i = 0; i < 256; i++) {
        u32 v = g_psd_db[i]; if (v > 100u) v = 100u;
        u32 pk = g_psd_peak[i]; if (pk > 100u) pk = 100u;
        u32 h  = (v * 110u) / 100u;
        u32 hp = (pk * 110u) / 100u;
        u32 x  = 12u + i * 2u;
        if (h > 0) px_fill(x, 146u - h, 2, h, 0xff2fd3c8);
        px_fill(x, 146u - hp, 2, 2, 0xffb6ff3b);
    }
    px_text(16, 35, "LIVE 15.36 MSPS RF SPECTRUM (ANT2/3)", 0xff7de3ff);

    /* Left bottom: 120-row scrolling RF Waterfall (x=12..524, y=156..276) */
    for (u32 r = 0; r < 120u; r++) {
        u32 src_r = (g_wf_row + 120u - 1u - r) % 120u;
        u32 *dst = &g_canvas.pixels[(156u + r) * CANVAS_W + 12u];
        for (u32 i = 0; i < 256u; i++) {
            u32 col = thermal_color(g_waterfall[src_r][i]);
            dst[i * 2u] = col;
            dst[i * 2u + 1u] = col;
        }
    }
    px_text(16, 159, "WATERFALL", 0xffe8f7ff);

    /* Bottom strip: Demodulated FM Baseband Scope (x=12..524, y=284..352) */
    px_fill(12, 284, 512, 68, 0xff050c12);
    px_fill(12, 318, 512, 1, 0xff142636);
    for (u32 i = 0; i < 512u; i++) {
        s32 y = 318 - ((s32)g_fm_scope[i] * 28) / 128;
        if (y < 286) y = 286;
        if (y > 350) y = 350;
        g_canvas.pixels[(u32)y * CANVAS_W + 12u + i] = 0xffb6ff3b;
    }
    px_text(16, 287, "FM VIDEO DISCRIMINATOR BASEBAND", 0xff7c93a3);

    /* Right column: 5.8 GHz Raceband R1-R8 Live Channel Scanner Bars (x=532..632, y=32..352) */
    px_fill(532, 32, 100, 320, 0xff0c1a26);
    px_text(538, 38, "RACEBAND R1-R8", 0xffb6ff3b);
    for (u32 c = 0; c < 8u; c++) {
        u32 y = 56u + c * 36u;
        char lbl[16], *lp = lbl;
        lp = buf_str(lp, "R"); lp = buf_u64(lp, c + 1u);
        lp = buf_str(lp, " "); lp = buf_u64(lp, BAND_FREQ[4][c]);
        u32 col_txt = (BAND_FREQ[4][c] == freq_mhz) ? 0xffb6ff3b : 0xffe8f7ff;
        px_text(538, y, lbl, col_txt);
        /* Signal bar */
        s32 db = g_scan_db[4][c];
        if (db == 0) db = -105;
        s32 norm = db + 110;
        if (norm < 2) norm = 2;
        if (norm > 80) norm = 80;
        u32 bw = (u32)((norm * 86) / 80);
        u32 bcol = g_scan_hit[4][c] ? 0xffb6ff3b : 0xff2fd3c8;
        px_fill(538, y + 12u, 86, 10, 0xff142838);
        px_fill(538, y + 12u, bw, 10, bcol);
    }

    write_file_atomic(PATH_CANVAS_TMP, PATH_CANVAS_BIN, &g_canvas, sizeof(g_canvas));
}

static void save_canvas_ppm(const char *path)
{
    s64 fd = sys_open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return;
    const char *hdr = "P6\n640 360\n255\n";
    sys_write((int)fd, hdr, slen(hdr));
    static u8 row_rgb[CANVAS_W * 3u];
    for (u32 y = 0; y < CANVAS_H; y++) {
        for (u32 x = 0; x < CANVAS_W; x++) {
            u32 p = g_canvas.pixels[y * CANVAS_W + x];
            row_rgb[x * 3u + 0u] = (u8)((p >> 16) & 0xffu);
            row_rgb[x * 3u + 1u] = (u8)((p >> 8)  & 0xffu);
            row_rgb[x * 3u + 2u] = (u8)(p & 0xffu);
        }
        sys_write((int)fd, row_rgb, sizeof(row_rgb));
    }
    sys_close((int)fd);
}

/* ---- Build 88-bit hex scan_mask matching analog_menu.c (11 bands x 8 channels) ---- */
static void update_scan_mask_hex(void)
{
    static const char H[] = "0123456789abcdef";
    /* analog_menu.c checks bit (b*8 + c) from LSB of the hex string (22 hex digits = 88 bits) */
    for (int nib = 21; nib >= 0; nib--) {
        u32 v = 0;
        for (int k = 0; k < 4; k++) {
            int bit = nib * 4 + k;
            int b = bit / 8;
            int c = bit % 8;
            if (b < 11 && c < 8 && g_scan_hit[b][c]) v |= (1u << k);
        }
        g_scan_mask_hex[21 - nib] = H[v & 0xfu];
    }
    g_scan_mask_hex[22] = 0;
}

/* ---- Write atomic /data/local/tmp/odji/analog.status ---- */
static void write_analog_status(int link, s32 signal_db, u32 frames, u32 uptime_s)
{
    char buf[1536], *p = buf;
    s32 tc = read_soc_temp_c();
    p = buf_str(p, "link=");      p = buf_u64(p, (u64)(link ? 1 : 0)); p = buf_str(p, "\n");
    p = buf_str(p, "armed=0\n");
    p = buf_str(p, "signal_db="); p = buf_s64(p, signal_db);           p = buf_str(p, "\n");
    p = buf_str(p, "temp_c=");    p = buf_s64(p, tc);                  p = buf_str(p, "\n");
    p = buf_str(p, "frames=");    p = buf_u64(p, frames);              p = buf_str(p, "\n");
    p = buf_str(p, "uptime_s=");  p = buf_u64(p, uptime_s);            p = buf_str(p, "\n");
    p = buf_str(p, "die=Sparrow2-USB3-5G\n");
    p = buf_str(p, "route=");     p = buf_str(p, odji_route_name(g_route)); p = buf_str(p, "\n");
    p = buf_str(p, "ant_mode=");  p = buf_str(p, odji_ant_name(g_ant_mode)); p = buf_str(p, "\n");
    p = buf_str(p, "ant_mask=0x"); p = buf_hex16(p, g_ant_mask); p = buf_str(p, "\n");
    p = buf_str(p, "ant_word=");  p = buf_u64(p, g_ant_word); p = buf_str(p, "\n");
    p = buf_str(p, "ant_rms=");
    for (u32 i = 0; i < g_ant_scan_n; i++) {
        p = buf_u64(p, g_ant_scan_rms[i]);
        if (i + 1u < g_ant_scan_n) p = buf_str(p, ";");
    }
    p = buf_str(p, "\n");
    p = buf_str(p, "ant_scan=");
    for (u32 i = 0; i < g_ant_scan_n; i++) {
        p = buf_str(p, "0x"); p = buf_hex16(p, g_ant_scan_mask[i]);
        p = buf_str(p, ":"); p = buf_u64(p, g_ant_scan_rms[i]);
        if (i + 1u < g_ant_scan_n) p = buf_str(p, ";");
    }
    p = buf_str(p, "\n");
    p = buf_str(p, "hsync="); p = buf_u64(p, g_last_hsync); p = buf_str(p, "\n");
    p = buf_str(p, "cvbs="); p = buf_u64(p, g_last_cvbs); p = buf_str(p, "\n");
    p = buf_str(p, "decoder="); p = buf_str(p, g_use_snap ? "snap" : "legacy"); p = buf_str(p, "\n");
    if (g_use_snap) {
        p = buf_str(p, "snap_fs=");      p = buf_u64(p, g_snap.fs);              p = buf_str(p, "\n");
        p = buf_str(p, "snap_std=");     p = buf_str(p, g_snap.is_pal ? "PAL" : "NTSC"); p = buf_str(p, "\n");
        p = buf_str(p, "snap_lines=");   p = buf_u64(p, g_snap.lines_written);   p = buf_str(p, "\n");
        p = buf_str(p, "snap_rejected="); p = buf_u64(p, g_snap.lines_rejected); p = buf_str(p, "\n");
        p = buf_str(p, "snap_ant=");     p = buf_str(p, !g_snap_mrc ? "single" : (g_snap.lane_a_weight_pm == 500u ? "mrc" : (g_snap.lane_a_weight_pm ? "div-a" : "div-b"))); p = buf_str(p, "\n");
        p = buf_str(p, "snap_lane_q_x1e4="); p = buf_u64(p, (u64)(g_snap.lane_q_a * 10000.0f)); p = buf_str(p, ",");
        p = buf_u64(p, (u64)(g_snap.lane_q_b * 10000.0f)); p = buf_str(p, "\n");
        p = buf_str(p, "snap_ln_frac_x1000="); p = buf_s64(p, (s64)g_snap.ln_frac_x1000); p = buf_str(p, "\n");
        p = buf_str(p, "snap_h=");       p = buf_u64(p, g_snap.n_h);             p = buf_str(p, "\n");
        p = buf_str(p, "snap_vref=");    p = buf_u64(p, (u64)g_snap.vref);       p = buf_str(p, "\n");
        p = buf_str(p, "snap_clicks_pm="); p = buf_u64(p, g_snap.clicks_pm);     p = buf_str(p, "\n");
        p = buf_str(p, "snap_seq=");     p = buf_u64(p, g_snap.seq);             p = buf_str(p, "\n");
        p = buf_str(p, "snap_good_seq="); p = buf_u64(p, g_snap.last_good_seq);  p = buf_str(p, "\n");
        p = buf_str(p, "snap_fps_x10="); p = buf_u64(p, g_snap_fps_x10);         p = buf_str(p, "\n");
        p = buf_str(p, "snap_run_bytes="); p = buf_u64(p, g_snap_run_bytes);     p = buf_str(p, "\n");
        p = buf_str(p, "snap_loop_ms="); p = buf_u64(p, g_snap_loop_ms);         p = buf_str(p, "\n");
        p = buf_str(p, "snap_decode_ms="); p = buf_u64(p, g_snap_decode_ms);     p = buf_str(p, "\n");
    }
    p = buf_str(p, "air_model=Sparrow2-Internal-SDR\n");
    p = buf_str(p, "air_sw=s2-ap-hook-b4\n");
    p = buf_str(p, "air_hw=Sparrow2-RXDFE\n");
    p = buf_str(p, "scan_mask="); p = buf_str(p, g_scan_mask_hex);     p = buf_str(p, "\n");
    write_file_atomic(PATH_ANALOG_TMP, PATH_ANALOG_ST, buf, (size_t)(p - buf));
}

/* ---- Unroll wrapped circular DMA snapshot in-place if needed ---- */
static void unroll_iq_buf(u32 nbytes, u32 st_reg)
{
    g_snap_rot = 0u;
    if ((st_reg & 1u) == 0u || nbytes < 16u) return;
    u32 base_dst = 0x731d8000u;
    if (st_reg <= base_dst) return;
    u32 off = (st_reg - base_dst) & ~7u;
    if (off == 0u || off >= nbytes) return;
    g_snap_rot = off;
    /* Shift via spare half of g_demod_iq or chunked temp swap in stack? Rotate cleanly in 4 KiB blocks */
    static u8 rot_tmp[0x001e0000u];
    u32 tail = nbytes - off;
    const u8 *src = g_iq_buf;
    for (u32 i = 0; i < tail; i++) rot_tmp[i] = src[off + i];
    for (u32 i = 0; i < off; i++)  rot_tmp[tail + i] = src[i];
    for (u32 i = 0; i < nbytes; i++) g_iq_buf[i] = rot_tmp[i];
}

/* ---- Antenna scan, route helpers and alternative demod front-ends ---- */

/* RMS x10 of one lane in a 2x2 int16 capture (8 bytes per sample pair). */
static u32 chain_rms_x10(const u8 *raw, u32 nbytes, u32 word)
{
    u32 npairs = nbytes / 8u;
    if (npairs < 64u) return 0u;
    u32 n = npairs > 8192u ? 8192u : npairs;
    const s16 *s = (const s16 *)raw;
    s64 si = 0, sq = 0;
    for (u32 k = 0; k < n; k++) {
        si += s[4u * k + word * 2u + 0u];
        sq += s[4u * k + word * 2u + 1u];
    }
    s32 mi = (s32)(si / (s64)n), mq = (s32)(sq / (s64)n);
    u64 e = 0;
    for (u32 k = 0; k < n; k++) {
        s32 di = (s32)s[4u * k + word * 2u + 0u] - mi;
        s32 dq = (s32)s[4u * k + word * 2u + 1u] - mq;
        e += (u64)(di * di + dq * dq);
    }
    return isqrt32((u32)((e * 100ULL) / n));
}

/* Probe each available RXDFE chain at the current frequency and return the
 * strongest single-chain mask.  The caller then uses it as the AUTO choice. */
static u32 ant_scan(int fd, u32 *out_word, u32 *out_rms)
{
    struct odji_rsp rsp;
    u32 masks[8];
    int n = odji_ant_scan_masks(g_target_g3, masks, 8);
    u32 best_mask = 0u, best_rms = 0u;

    u32 bw = 0u;
    s2_cmd(fd, CMD_SET_BW, 4u, 0, 0, 0, &rsp, &bw, 4u, 3000);

    g_ant_scan_n = 0u;
    for (int i = 0; i < n; i++) {
        if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, 0x0003c000u, masks[i], 0xffffu,
                   &rsp, g_iq_buf, sizeof(g_iq_buf), 4000) != 0) {
            continue;
        }
        u32 rms = chain_rms_x10(g_iq_buf, rsp.len, 0u);
        u32 rms1 = chain_rms_x10(g_iq_buf, rsp.len, 1u);
        if (rms1 > rms) rms = rms1;
        if (g_ant_scan_n < 8u) {
            g_ant_scan_mask[g_ant_scan_n] = masks[i];
            g_ant_scan_rms[g_ant_scan_n++] = rms;
        }
        if (rms > best_rms) { best_rms = rms; best_mask = masks[i]; }
    }
    if (best_mask == 0u) best_mask = g_target_g3 ? 0x04u : 0x04u;
    if (out_word) *out_word = 0u;
    if (out_rms)  *out_rms  = best_rms;
    return best_mask;
}

static void resolve_ant(void)
{
    if (g_ant_mode == ODJI_ANT_AUTO) {
        g_ant_mask = g_ant_auto_mask;
        g_ant_word = g_ant_auto_word;
    } else if (g_ant_mode == ODJI_ANT_DIV) {
        g_ant_mask = odji_ant_mask_for(ODJI_ANT_DIV, g_target_g3);
        g_ant_word = 0u; /* per-frame selection */
    } else {
        g_ant_mask = odji_ant_mask_for(g_ant_mode, g_target_g3);
        g_ant_word = odji_ant_word_for(g_ant_mode);
    }
}

static s32 phase_rms_to_dbm(u32 rms_x10)
{
    s32 dbm = -112 + approx_20log10(rms_x10 + 1u) - 10;
    if (dbm < -115) dbm = -115;
    if (dbm > -20)  dbm = -20;
    return dbm;
}

/* HOST8 route: int8 I/Q from CMD_IQ_STREAM_I8, demodulated on the E3T. */
static s32 process_i8_frame(const u8 *raw, u32 nbytes, u32 *out_hsync, int *out_cvbs_ok)
{
    u32 npairs = nbytes / 2u;
    if (npairs < 512u) {
        if (out_hsync) *out_hsync = 0u;
        if (out_cvbs_ok) *out_cvbs_ok = 0;
        return -110;
    }
    const s8 *s = (const s8 *)raw;
    u32 n = npairs > 8192u ? 8192u : npairs;
    s32 si = 0, sq = 0;
    for (u32 k = 0; k < n; k++) { si += s[2u * k]; sq += s[2u * k + 1u]; }
    s32 mi = si / (s32)n, mq = sq / (s32)n;
    u64 e = 0;
    for (u32 k = 0; k < n; k++) {
        s32 di = (s32)s[2u * k] - mi;
        s32 dq = (s32)s[2u * k + 1u] - mq;
        e += (u64)(di * di + dq * dq);
    }
    u32 rms_x10 = isqrt32((u32)((e * 100ULL) / n));

    if (!g_demod_inited || g_demod_rate != 7680000u) {
        fm_cvbs_init(&g_demod, 7680000u, 1);
        g_demod_inited = 1;
        g_demod_rate = 7680000u;
    }
    u32 h_before = g_demod.hsync_count;
    fm_cvbs_process_i8(&g_demod, s, npairs);
    u32 h_gain = g_demod.hsync_count - h_before;
    int cvbs_ok = (h_gain >= 20u || (g_demod.hsync_locked && g_demod.hsync_count >= 50u));
    if (out_cvbs_ok) *out_cvbs_ok = cvbs_ok;
    if (out_hsync) *out_hsync = g_demod.hsync_count > 100u ? 100u : g_demod.hsync_count;
    for (u32 k = 0; k < 512u && 8u * k < nbytes; k++) g_fm_scope[k] = s[8u * k];
    return phase_rms_to_dbm(rms_x10);
}

/* AP8 route: phase-difference bytes from CMD_IQ_DEMOD_S8, baseband on the E3T. */
static s32 process_phase_frame(const u8 *raw, u32 nbytes, u32 *out_hsync, int *out_cvbs_ok)
{
    if (nbytes < 512u) {
        if (out_hsync) *out_hsync = 0u;
        if (out_cvbs_ok) *out_cvbs_ok = 0;
        return -110;
    }
    const s8 *ph = (const s8 *)raw;
    u32 n = nbytes > 8192u ? 8192u : nbytes;
    u64 e = 0;
    for (u32 k = 0; k < n; k++) e += (u64)((s32)ph[k] * (s32)ph[k]);
    u32 rms_x10 = isqrt32((u32)((e * 100ULL) / n));

    if (!g_demod_inited || g_demod_rate != 15360000u) {
        fm_cvbs_init(&g_demod, 15360000u, 1);
        g_demod_inited = 1;
        g_demod_rate = 15360000u;
    }
    u32 h_before = g_demod.hsync_count;
    fm_cvbs_process_phase_i8(&g_demod, ph, nbytes);
    u32 h_gain = g_demod.hsync_count - h_before;
    int cvbs_ok = (h_gain >= 20u || (g_demod.hsync_locked && g_demod.hsync_count >= 50u));
    if (out_cvbs_ok) *out_cvbs_ok = cvbs_ok;
    if (out_hsync) *out_hsync = g_demod.hsync_count > 100u ? 100u : g_demod.hsync_count;

    /* FM baseband scope from the phase stream. */
    for (u32 k = 0; k < 512u && (4u * k) < nbytes; k++) g_fm_scope[k] = ph[4u * k];
    return phase_rms_to_dbm(rms_x10);
}

/* ---- Process live I/Q buffer: FFT + Waterfall + FM Discriminator + FM-CVBS Video + RSSI ---- */
static s32 process_iq_frame(const u8 *raw, u32 nbytes, int pair_capture, int force_chain,
                            int combine, u32 *out_hsync, int *out_cvbs_ok)
{
    u32 npairs = nbytes / 8u;
    if (npairs < 512u) {
        if (out_hsync) *out_hsync = 0;
        if (out_cvbs_ok) *out_cvbs_ok = 0;
        return -110;
    }
    const s16 *s = (const s16 *)raw;

    /* Measure RMS & DC on first 4096 samples */
    u32 n_meas = npairs < 4096u ? npairs : 4096u;
    s64 si2 = 0, sq2 = 0, si3 = 0, sq3 = 0;
    for (u32 k = 0; k < n_meas; k++) {
        si2 += s[4u * k + 0u]; sq2 += s[4u * k + 1u];
        si3 += s[4u * k + 2u]; sq3 += s[4u * k + 3u];
    }
    s32 mi2 = (s32)(si2 / (s64)n_meas), mq2 = (s32)(sq2 / (s64)n_meas);
    s32 mi3 = (s32)(si3 / (s64)n_meas), mq3 = (s32)(sq3 / (s64)n_meas);
    u64 e2 = 0, e3 = 0;
    for (u32 k = 0; k < n_meas; k++) {
        s32 di2 = s[4u * k + 0u] - mi2, dq2 = s[4u * k + 1u] - mq2;
        s32 di3 = s[4u * k + 2u] - mi3, dq3 = s[4u * k + 3u] - mq3;
        e2 += (u64)(di2 * di2 + dq2 * dq2);
        e3 += (u64)(di3 * di3 + dq3 * dq3);
    }
    u32 rms2 = isqrt32((u32)((e2 * 100ULL) / n_meas)); /* x10 */
    u32 rms3 = isqrt32((u32)((e3 * 100ULL) / n_meas));
    u32 use_a3 = pair_capture ? ((force_chain == 1) || (force_chain < 0 && rms3 > rms2)) : 0u;
    u32 off = (combine && pair_capture) ? 0u : (use_a3 ? 2u : 0u);
    s32 mi = use_a3 ? mi3 : mi2, mq = use_a3 ? mq3 : mq2;
    u32 rms_x10 = (combine && pair_capture) ? (rms2 > rms3 ? rms2 : rms3)
                                            : (use_a3 ? rms3 : rms2);

    /* Run real-time FM-CVBS demodulator on single-antenna un-duplicated 15.36 MSPS stream */
    int cvbs_ok = 0;
    if (!g_use_snap && npairs <= 245760u && rms_x10 >= 800u) {
        if (!g_demod_inited) {
            fm_cvbs_init(&g_demod, 15360000u, 1);
            g_demod_inited = 1;
        }
        if (combine && pair_capture) {
            int32_t dot = 0;
            int sign = odji_combine_sign((const int16_t *)raw,
                                         npairs > 8192u ? 8192u : npairs, &dot);
            odji_combine_i16((const int16_t *)raw, npairs, sign, g_demod_iq);
        } else {
            s64 full_si = 0, full_sq = 0;
            for (u32 k = 0; k < npairs; k++) {
                full_si += s[4u * k + 0u];
                full_sq += s[4u * k + 1u];
            }
            s32 fmi = (s32)(full_si / (s64)npairs);
            s32 fmq = (s32)(full_sq / (s64)npairs);
            for (u32 k = 0; k < npairs; k++) {
                s32 vi = (s32)s[4u * k + 0u] - fmi;
                s32 vq = (s32)s[4u * k + 1u] - fmq;
                if (vi >  32767) vi =  32767; else if (vi < -32768) vi = -32768;
                if (vq >  32767) vq =  32767; else if (vq < -32768) vq = -32768;
                g_demod_iq[2u * k + 0u] = (s16)vi;
                g_demod_iq[2u * k + 1u] = (s16)vq;
            }
        }
        u32 h_before = g_demod.hsync_count;
        fm_cvbs_process_i16(&g_demod, g_demod_iq, npairs);
        u32 h_gain = g_demod.hsync_count - h_before;
        if (h_gain >= 20u || (g_demod.hsync_locked && g_demod.hsync_count >= 50u)) {
            cvbs_ok = 1;
        }
    }
    if (out_cvbs_ok) *out_cvbs_ok = cvbs_ok;

    /* Averaged 256-point FFT across up to 16 non-overlapping blocks */
    u32 nblks = npairs / 256u;
    if (nblks > 16u) nblks = 16u;
    u64 psd_acc[256];
    mset(psd_acc, 0, sizeof(psd_acc));
    for (u32 b = 0; b < nblks; b++) {
        s32 re[256], im[256];
        for (u32 k = 0; k < 256u; k++) {
            u32 idx = b * 256u + k;
            /* Hann window: (1 - cos(2*pi*k/256))/2 */
            s32 w = (32768 - (s32)lut_cos(k)) >> 1; /* 0..32767 */
            re[k] = (((s32)s[4u * idx + off]     - mi) * w) >> 11;
            im[k] = (((s32)s[4u * idx + off + 1] - mq) * w) >> 11;
        }
        fft256(re, im);
        for (u32 k = 0; k < 256u; k++) {
            u32 sk = (k + 128u) & 255u; /* fftshift */
            psd_acc[sk] += (u64)((s64)re[k] * re[k] + (s64)im[k] * im[k]);
        }
    }
    for (u32 k = 0; k < 256u; k++) {
        u32 pavg = (u32)(psd_acc[k] / (nblks ? nblks : 1u));
        u32 mag  = isqrt32(pavg);
        u32 db   = (u32)approx_20log10(mag + 1u);
        if (db > 100u) db = 100u;
        g_psd_db[k] = db;
        if (db > g_psd_peak[k]) g_psd_peak[k] = db;
        else if (g_psd_peak[k] > 0) g_psd_peak[k]--;
        u32 wf = (db * 255u) / 85u;
        g_waterfall[g_wf_row][k] = (u8)(wf > 255u ? 255u : wf);
    }
    g_wf_row = (g_wf_row + 1u) % 120u;

    /* Fast FM discriminator over 2048 samples -> 512-pt decimated baseband scope + H-sync score */
    u32 n_fm = npairs < 2048u ? npairs : 2048u;
    s32 pi = s[off] - mi, pq = s[off + 1u] - mq;
    u32 sync_dips = 0;
    for (u32 k = 1u; k < n_fm; k++) {
        s32 ci = s[4u * k + off] - mi, cq = s[4u * k + off + 1u] - mq;
        s32 f  = fast_fm_discrim(pi, pq, ci, cq);
        pi = ci; pq = cq;
        if (f < -75) sync_dips++;
        if ((k & 3u) == 0u && (k >> 2) < 512u) g_fm_scope[k >> 2] = (s8)f;
    }
    if (out_hsync) {
        if (cvbs_ok) {
            u32 sc = g_demod.hsync_count > 100u ? 100u : g_demod.hsync_count;
            *out_hsync = sc;
        } else {
            u32 sc = (sync_dips * 100u) / 160u;
            *out_hsync = sc > 100u ? 100u : sc;
        }
    }

    /* Calibrated dBm estimate: rms_x10=30 (rms=3.0 noise floor) -> ~-102 dBm, rms=1000 -> -52 dBm */
    s32 dbm = -112 + approx_20log10(rms_x10 + 1u) - 10;
    if (dbm < -115) dbm = -115;
    if (dbm > -20)  dbm = -20;
    return dbm;
}

/* ---- Snapshot decode of one unrolled ring capture into the persistent field ---- */
static void snap_process(const u8 *buf, u32 nbytes, int pair, int force_chain, int combine,
                         int mrc, u32 *out_hsync, int *out_cvbs_ok)
{
    u64 t0 = now_us();
    u32 start = 0u;
    u32 len = cvbs_snap_find_run(buf, nbytes, g_snap_rot, pair,
                                 ODJI_RING_FOREIGN_LO, ODJI_RING_FOREIGN_HI, &start);
    g_snap_run_bytes = len;
    u32 steps = len / 8u;
    if (steps > 245760u) steps = 245760u;
    if (steps > CVBS_SNAP_MAX_N) steps = CVBS_SNAP_MAX_N;
    const int16_t *iq = (const int16_t *)(const void *)(buf + start);
    u32 stride = 4u, lane = 0u;
    if (steps >= 20000u && pair && mrc) {
        lane = CVBS_SNAP_LANE_DIV;   /* MRC, or the better antenna alone when the other is far worse */
    } else if (steps >= 20000u && pair) {
        if (combine) {
            int32_t dot = 0;
            int sign = odji_combine_sign(iq, steps > 8192u ? 8192u : steps, &dot);
            odji_combine_i16(iq, steps, sign, g_demod_iq);
            iq = g_demod_iq;
            stride = 2u;
        } else if (force_chain < 0) {
            uint64_t p0 = 0, p1 = 0;
            lane = (u32)odji_div_choose(iq, steps, &p0, &p1) & 1u;
        } else {
            lane = g_ant_word & 1u;
        }
    }
    g_snap_mrc = (lane == CVBS_SNAP_LANE_DIV);
    int lines = 0;
    if (steps >= 20000u) {
        lines = cvbs_snap_decode_i16(&g_snap, iq, steps, stride, lane, 15360000u);
    }
    /* Stock firmware sometimes leaves the RXDFE at 7.68 MSPS: put 15.36 back. */
    if (g_snap.fs == 7680000u && g_snap.n_h >= 16u) g_snap_need_bw = 1u;
    u64 t1 = now_us();
    g_snap_decode_ms = (u32)((t1 - t0) / 1000ULL);
    if (lines > 0) {
        if (g_snap_t_last != 0u && t1 > g_snap_t_last) {
            u32 f = (u32)(10000000ULL / (t1 - g_snap_t_last));
            g_snap_fps_x10 = g_snap_fps_x10 ? (g_snap_fps_x10 * 3u + f) / 4u : f;
        }
        g_snap_t_last = t1;
    }
    /* Keep the picture on screen while fresh lines keep arriving (~2 s). */
    int fresh = (g_snap.last_good_seq != 0u) && ((g_snap.seq - g_snap.last_good_seq) < 20u);
    if (out_cvbs_ok) *out_cvbs_ok = fresh;
    if (out_hsync) *out_hsync = g_snap.n_h > 100u ? 100u : g_snap.n_h;
}

/* ---- Live hardware 5.8 GHz channel scan (common=A,B,E,F,R,H | all=all 11 bands) ---- */
static u32 run_live_scan(int fd, int scan_all, u32 *out_best_b, u32 *out_best_c, s32 *out_best_db)
{
    struct odji_rsp rsp;
    u32 rb = 0;
    /* Set 10 MHz BW (bw=4, 15.36 MSPS) for optimal 8 MHz analog channel selectivity */
    s2_cmd(fd, CMD_SET_BW, 4u, 0, 0, 0, &rsp, &rb, 4u, 3000);

    mset(g_scan_rms, 0, sizeof(g_scan_rms));
    mset(g_scan_db,  0, sizeof(g_scan_db));
    mset(g_scan_hit, 0, sizeof(g_scan_hit));

    static char report[8192];
    char *rp = report;
    rp = buf_str(rp, "# ODJI Sparrow2 Live 5 GHz Hardware Channel Scan\n");
    rp = buf_str(rp, "# band ch freq_mhz nf_hex rms2 rms3 pk2 pk3 est_dbm hit\n");

    u32 scanned = 0;
    u32 rms_list[88];
    u32 best_rms = 0, best_b = 4, best_c = 4;
    s32 best_db = -110;

    for (u32 b = 0; b < 11u; b++) {
        if (!scan_all && b >= 5u && b != 9u) continue; /* common: A,B,E,F,R + H */
        for (u32 c = 0; c < 8u; c++) {
            u32 mhz = BAND_FREQ[b][c];
            u32 nf  = mhz_to_nf(mhz);
            if (nf == 0u) continue;
            u32 res[8] = {0};
            if (s2_cmd(fd, CMD_SCAN_CH, nf, 0x0003c000u, 0, 0, &rsp, res, sizeof(res), 4000) != 0)
                continue;
            u32 rms = res[4] > res[6] ? res[4] : res[6]; /* max(ANT2, ANT3) x100 */
            s32 dbm = -112 + approx_20log10((rms / 10u) + 1u) - 10;
            if (dbm < -115) dbm = -115;
            if (dbm > -20)  dbm = -20;
            g_scan_rms[b][c] = rms;
            g_scan_db[b][c]  = dbm;
            if (scanned < 88u) rms_list[scanned] = rms;
            scanned++;
            if (rms > best_rms) { best_rms = rms; best_b = b; best_c = c; best_db = dbm; }
        }
    }

    /* Simple bubble sort to find median noise floor RMS */
    for (u32 i = 0; i < scanned; i++) {
        for (u32 j = i + 1; j < scanned; j++) {
            if (rms_list[j] < rms_list[i]) {
                u32 t = rms_list[i]; rms_list[i] = rms_list[j]; rms_list[j] = t;
            }
        }
    }
    u32 med_rms = scanned ? rms_list[scanned / 2u] : 350u;
    u32 thresh  = med_rms * 2u + 400u; /* > +6 dB over median noise floor */

    u32 hits = 0;
    for (u32 b = 0; b < 11u; b++) {
        for (u32 c = 0; c < 8u; c++) {
            if (g_scan_rms[b][c] == 0u) continue;
            if (g_scan_rms[b][c] >= thresh) { g_scan_hit[b][c] = 1u; hits++; }
            u32 nf = mhz_to_nf(BAND_FREQ[b][c]);
            rp = buf_str(rp, BAND_NAMES[b]); rp = buf_str(rp, " ");
            rp = buf_u64(rp, c + 1u);        rp = buf_str(rp, " ");
            rp = buf_u64(rp, BAND_FREQ[b][c]); rp = buf_str(rp, " 0x");
            rp = buf_hex16(rp, nf);          rp = buf_str(rp, " ");
            rp = buf_u64(rp, g_scan_rms[b][c] / 100u); rp = buf_str(rp, ".");
            if ((g_scan_rms[b][c] % 100u) < 10u) rp = buf_str(rp, "0");
            rp = buf_u64(rp, g_scan_rms[b][c] % 100u); rp = buf_str(rp, " ");
            rp = buf_s64(rp, g_scan_db[b][c]); rp = buf_str(rp, " ");
            rp = buf_u64(rp, g_scan_hit[b][c]); rp = buf_str(rp, "\n");
        }
    }
    update_scan_mask_hex();
    write_file_atomic(ODJI_DIR "/scan-results.txt.tmp", PATH_SCAN_TXT, report, (size_t)(rp - report));

    if (out_best_b) *out_best_b = best_b;
    if (out_best_c) *out_best_c = best_c;
    if (out_best_db) *out_best_db = best_db;

    char summary[160], *sp = summary;
    sp = buf_str(sp, "SCAN DONE: ch="); sp = buf_u64(sp, scanned);
    sp = buf_str(sp, " hits="); sp = buf_u64(sp, hits);
    sp = buf_str(sp, " med_rms="); sp = buf_u64(sp, med_rms / 100u);
    sp = buf_str(sp, " best="); sp = buf_str(sp, BAND_NAMES[best_b]); sp = buf_u64(sp, best_c + 1u);
    sp = buf_str(sp, "("); sp = buf_u64(sp, BAND_FREQ[best_b][best_c]); sp = buf_str(sp, "MHz ");
    sp = buf_s64(sp, best_db); sp = buf_str(sp, "dBm) mask="); sp = buf_str(sp, g_scan_mask_hex);
    sp = buf_str(sp, "\n");
    out_str(summary);
    return scanned;
}

/* ---- Restore stock O4 digital scanning (<100 ms, no die reboot!) ---- */
static void restore_digital_mode(int fd)
{
    struct odji_rsp rsp;
    u32 rb = 0;
    s2_cmd(fd, CMD_RESTORE_DIGITAL, 0, 0, 0, 0, &rsp, &rb, 4u, 3000);
}

/* ---- Load persisted scan-results.txt so Raceband R1-R8 bars show immediately ---- */
static void load_saved_scan_results(void)
{
    static char buf[8192];
    s64 fd = sys_open(PATH_SCAN_TXT, O_RDONLY, 0);
    if (fd < 0) return;
    s64 n = sys_read((int)fd, buf, sizeof(buf) - 1);
    sys_close((int)fd);
    if (n <= 0) return;
    buf[n] = 0;
    char *line = buf;
    while (*line) {
        char *nl = line;
        while (*nl && *nl != '\n' && *nl != '\r') nl++;
        char saved = *nl; *nl = 0;
        if (line[0] && line[0] != '#') {
            int bi = -1;
            for (int b = 0; b < 11; b++) if (BAND_NAMES[b][0] == line[0]) { bi = b; break; }
            if (bi >= 0 && line[1] == ' ') {
                const char *p = line + 2;
                int ch = parse_dec(p);
                /* skip ch, freq, nf, rms -> parse est_dbm & hit */
                for (int f = 0; f < 4 && *p; f++) {
                    while (*p && *p != ' ') p++;
                    while (*p == ' ') p++;
                }
                s32 dbm = parse_dec(p);
                while (*p && *p != ' ') p++;
                while (*p == ' ') p++;
                int hit = parse_dec(p);
                if (ch >= 1 && ch <= 8) {
                    g_scan_db[bi][ch - 1] = dbm;
                    g_scan_hit[bi][ch - 1] = (u8)(hit ? 1 : 0);
                }
            }
        }
        if (!saved) break;
        line = nl + 1;
        while (*line == '\n' || *line == '\r') line++;
    }
    update_scan_mask_hex();
}

/* ====================================================================================================
 * Lane D (2026-12-08), SPDX-License-Identifier: AGPL-3.0-or-later. Streaming path, see stream/STREAM-SPEC.md.
 *   --stream [ant=0xc] [flags=select] [freq=MHz] [chunks=N] [urbs=8] [urb_kib=16]
 *        CMD_IQ_STREAM_PH (stream/stream_ph.h) read with async bulk URBs (SUBMITURB / REAPURBNDELAY + ppoll),
 *        records -> cvbs_stream_feed() -> stream/sdr_rows_shm.h rows (futex wake). Resubmits each reaped URB at once
 *        with a spare buffer, before the data is parsed, so the queue never drains while the decoder runs.
 *   --replay file.ph [--realtime] [--loop N] [--read-bytes N]
 *        the same parser / decoder / shm writer from a file, no USB; --realtime paces records at 15.36 MS/s.
 *   common: [--seconds N] [--shm path|none] [--status path] [--pgm out.pgm] [--rt|--no-rt] [--prio 50] [--cpus 0xc]
 *   T8: SCHED_FIFO (default 50) + affinity CPUs 2-3 + mlockall. Default on for --stream, off for --replay.
 *   One thread does read + decode + write: the reaped buffer is decoded on the same core with no hand-off.
 *   A second, SCHED_OTHER thread off those CPUs writes analog.status from a snapshot (laned_status_main).
 *   Parser, shm writer and the line-age model: stream/daemon_stream.h.
 * ==================================================================================================== */
#define SYS_ftruncate          46
#define SYS_lseek              62
#define SYS_ppoll              73
#define SYS_futex              98
#define SYS_clock_nanosleep    115
#define SYS_sched_setscheduler 119
#define SYS_sched_setaffinity  122
#define SYS_rt_sigaction       134
#define SYS_getpid             172
#define SYS_munmap             215
#define SYS_mmap               222
#define SYS_mlockall           230

#define USBDEVFS_SUBMITURB      0x8038550aUL
#define USBDEVFS_DISCARDURB     0x0000550bUL
#define USBDEVFS_REAPURBNDELAY  0x4008550dUL
#define USBDEVFS_URB_TYPE_BULK  3u

struct usbdevfs_urb {
    u8   type;
    u8   endpoint;
    s32  status;
    u32  flags;
    void *buffer;
    s32  buffer_length;
    s32  actual_length;
    s32  start_frame;
    s32  number_of_packets;
    s32  error_count;
    u32  signr;
    void *usercontext;
};
typedef char usbdevfs_urb_size_check[(sizeof(struct usbdevfs_urb) == 56u) ? 1 : -1];   /* _IOR size 0x38 */
struct k_pollfd { s32 fd; s16 events; s16 revents; };
struct k_sigaction { void (*handler)(int); u64 flags; void (*restorer)(void); u64 mask; };

static u64 now_ns(void)
{
    struct timespec ts = {0, 0};
    sc6(SYS_clock_gettime, CLOCK_MONOTONIC, (u64)&ts, 0, 0, 0, 0);
    return (u64)ts.tv_sec * 1000000000ULL + (u64)ts.tv_nsec;
}
static void futex_wake_shared(volatile u32 *w) { sc6(SYS_futex, (u64)w, 1u /* FUTEX_WAKE, not private */, 0x7fffffffu, 0, 0, 0); }

/* Per-line time stamps: CNTVCT_EL0 re-based on CLOCK_MONOTONIC once per record, instead of one clock_gettime
 * syscall per line (no vDSO in this freestanding binary). Off with --clock syscall, or when the counter disagrees
 * with the kernel clock by more than 0.1 % at start. */
static u64 g_fc_cnt0, g_fc_ns0, g_fc_frq;
static u32 g_fc_on;
static inline u64 rd_cntvct(void) { u64 v; __asm__ volatile("isb\n" "mrs %0, cntvct_el0" : "=r"(v) : : "memory"); return v; }
static u64 fast_now_ns(void)
{
    if (!g_fc_on) return now_ns();
    return g_fc_ns0 + ((rd_cntvct() - g_fc_cnt0) * 1000000000ULL) / g_fc_frq;
}
static void fast_clock_rebase(void) { if (g_fc_on) { g_fc_cnt0 = rd_cntvct(); g_fc_ns0 = now_ns(); } }
/* The streaming decoder is optional at link time: build with stream/cvbs_stream.c (lane A, `daemon_build.sh final`),
 * with the test stub stream/daemon_cvbs_stub.c (`stub`), or with neither (`nodec`: the old modes only; --stream and
 * --replay then stop with "stream decoder not linked"). Weak references resolve to 0 when nothing defines them. */
#pragma weak cvbs_stream_init
#pragma weak cvbs_stream_feed
#pragma weak cvbs_stream_lane_switch
#pragma weak cvbs_stream_get_stats
#pragma weak cvbs_stream_r7
#pragma weak cvbs_stream_colour
#pragma weak cvbs_stream_chroma_async   /* 2026-12-15 issue #92 option 1: chroma on a second core */
#pragma weak cvbs_stream_chroma_drain
#include "stream/cvbs_stream.h"
void cvbs_stream_set_codes_per_pi(cvbs_stream_t *st, uint32_t codes_per_pi);   /* lane A round 3 (cvbs_stream_impl.h) */
#pragma weak cvbs_stream_set_codes_per_pi
#define DSTR_SET_CPP(dec, c) do { if (cvbs_stream_set_codes_per_pi) cvbs_stream_set_codes_per_pi((dec), (c)); } while (0)

#define DSTR_NOW_NS()        fast_now_ns()
#define DSTR_CLOCK_REBASE()  fast_clock_rebase()
#define DSTR_FUTEX_WAKE(w)   futex_wake_shared(w)
#define DSTR_MAX_URBS        64u   /* = LANED_MAX_URBS */
#include "stream/daemon_stream.h"

extern const char cvbs_stream_impl_name[] __attribute__((weak));   /* only the lane D test stub defines it */
static int laned_have_decoder(void)
{
    return cvbs_stream_init != 0 && cvbs_stream_feed != 0 && cvbs_stream_lane_switch != 0 && cvbs_stream_get_stats != 0;
}

/* calibration: tightest (counter, clock, counter) bracket at both ends, up to 3 attempts (dstr_cal_point) */
static uint64_t g_fc_cal_err = ~0ull;
static u32 g_fc_cal_tries;
static uint64_t fc_rd_cnt(void) { return rd_cntvct(); }
static uint64_t fc_rd_mono(void) { return now_ns(); }
static void fast_clock_init(int want)
{
    u64 f;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(f));
    g_fc_frq = f; g_fc_on = 0u;
    if (!want || f < 1000000u || f > 1000000000u) return;
    for (u32 att = 0; att < 3u && !g_fc_on; att++) {
        dstr_cal_pt_t a, b;
        dstr_cal_point(fc_rd_cnt, fc_rd_mono, &a);
        sleep_ms(20);
        dstr_cal_point(fc_rd_cnt, fc_rd_mono, &b);
        g_fc_cal_tries = att + 1u;
        if (dstr_cal_ok(&a, &b, f, &g_fc_cal_err)) { g_fc_on = 1u; g_fc_cnt0 = b.c; g_fc_ns0 = b.n; }
    }
}

/* round 7 step 3: raw cntvct -> CLOCK_MONOTONIC offset at start, every 10 s (status thread) and at the end; one stdout
 * line each ("clk t_s=.. off_ns=.. drift_ns=.. ok|DRIFT", gate 0.1 ms), totals in the status (dstr_status_r7) */
static dstr_clk_t g_clk;
static void laned_clk_sample(u64 t_s)
{
    if (!g_fc_frq) return;
    dstr_cal_pt_t pt;
    dstr_cal_point(fc_rd_cnt, fc_rd_mono, &pt);
    dstr_clk_add(&g_clk, &pt, g_fc_frq);
    char m[128];
    dstr_clk_line(m, &g_clk, t_s);
    out_str(m);
}

typedef struct {
    const char *replay, *shm, *status, *pgm;
    u32 stream, realtime, loops, read_bytes, seconds, chunks, ant, flags, freq, urbs, urb_bytes;
    u32 rt, rt_set, prio, cpus, fastclk;
    u32 allow_nontmpfs, mmap, drop_batch;
    u32 queue_kib, latest_ms;           /* round 3: URB depth in bytes (urbs=0 = auto), latest wins per record */
    u32 dec7, offwin_ms;                /* round 7: decoder bits cvbs_stream_r7 (decimal), min-offset window (0 = 100) */
    u32 pretune, pretune_ms;            /* r8-arm task: far tune before the target (0 = off), settle after it (0 = 50) */
    dstr_clean_t cl;                    /* round 8: clean=1 preset and its single options (dstr_clean_kv) */
    u32 colour;                         /* 2026-12-12: colour=1 / --colour 1: decoder chroma stage + shm UV extension */
    u32 chroma_async;                   /* 2026-12-15 issue #92 option 1: chroma_async=1: chroma demod on a second-core
                                         * worker thread (cvbs_stream_chroma_async), UV published by the worker with
                                         * per-row uv_seq; requires colour=1. Default 0 = the decoder does it inline. */
} laned_opt_t;

#define LANED_MAX_URBS 64u
static cvbs_stream_t g_cs;
static dstr_t g_ds;
static volatile u32 g_laned_stop;
static s64 g_rt_rc[3] = { 1, 1, 1 };   /* affinity, sched, mlockall return codes; 1 = not tried */
static u64 g_pace_t0;
static u64 g_drop_late_ns;             /* replay --realtime: a record later than this is skipped (latest wins) */
static struct usbdevfs_urb g_urbs[LANED_MAX_URBS];
static dstr_urbq_t g_q;                /* URB slots, buffers and counters (stream/daemon_stream.h) */
static u32 g_urb_mmap, g_urb_sz;

static void laned_sig(int s) { (void)s; g_laned_stop = 1u; }
__attribute__((naked)) static void laned_restorer(void) { __asm__ volatile("mov x8, #139\n" "svc #0\n"); }

static void laned_signals(void)
{
    struct k_sigaction sa = { laned_sig, 0x04000000ull /* SA_RESTORER */, laned_restorer, 0 };
    static const int sigs[3] = { 1, 2, 15 };   /* SIGHUP, SIGINT, SIGTERM: stop cleanly */
    for (int i = 0; i < 3; i++) sc6(SYS_rt_sigaction, (u64)sigs[i], (u64)&sa, 0, 8, 0, 0);
    /* round 6 step 3: SIGPIPE ignored. The per-second `live` line and the end print go to stdout; a reader that goes
       away (`| head`, a closed adb shell pipe) must not kill the daemon mid-stream: write() then returns -EPIPE,
       which out_str ignores, and the run ends normally (drain, trailer, analog.status). */
    struct k_sigaction ign = { (void (*)(int))1 /* SIG_IGN */, 0x04000000ull, laned_restorer, 0 };
    sc6(SYS_rt_sigaction, 13 /* SIGPIPE */, (u64)&ign, 0, 8, 0, 0);
}

static void laned_rt(const laned_opt_t *o)
{
    if (!o->rt) return;
    u64 mask = o->cpus;
    g_rt_rc[0] = sc6(SYS_sched_setaffinity, 0, sizeof(mask), (u64)&mask, 0, 0, 0);
    s32 prm = (s32)o->prio;
    g_rt_rc[1] = sc6(SYS_sched_setscheduler, 0, 1 /* SCHED_FIFO */, (u64)&prm, 0, 0, 0);
    g_rt_rc[2] = sc6(SYS_mlockall, 3 /* MCL_CURRENT | MCL_FUTURE */, 0, 0, 0, 0, 0);
}

/* Filesystem of the rows file. On ext4 (/data) every page cleaned by writeback takes a page_mkwrite fault on the
 * next store, and that fault waits for the journal: measured up to 230 ms on the decoder thread (2026-12-08).
 * Use a tmpfs path (/tmp on the goggles) for both writer and reader. */
static u64 g_shm_fs;
static u32 g_shm_refused;
#define LANED_O_EXCL 0200
/* Refuses (returns 0, g_shm_refused = 1) a rows file that is not on tmpfs/ramfs unless --allow-non-tmpfs; a file it
 * created for the check is removed again. */
static sdr_rows_shm_t *laned_shm_open(const laned_opt_t *o)
{
    const char *path = o->shm;
    if (!path || streq(path, "none")) return 0;
    int created = 0;
    s64 fd = sys_open(path, O_RDWR, 0);
    if (fd < 0) { fd = sys_open(path, O_RDWR | O_CREAT | LANED_O_EXCL, 0666); created = fd >= 0; }
    if (fd < 0) return 0;
    {
        u64 sfs[16] = { 0 };                                  /* struct statfs (aarch64): f_type first, 120 B */
        if (sc6(44 /* SYS_fstatfs */, (u64)fd, (u64)sfs, 0, 0, 0, 0) == 0) g_shm_fs = sfs[0];
        if (!dstr_shm_fs_ok(g_shm_fs)) {
            if (!o->allow_nontmpfs) {
                err_str("ERROR: rows shm is not on tmpfs: writeback faults stall the decoder thread (measured 230 ms).\n"
                        "       Use --shm /tmp/... (the default " SDR_ROWS_PATH ") or add --allow-non-tmpfs\n");
                sys_close((int)fd);
                if (created) sys_unlink(path);
                g_shm_refused = 1u;
                return 0;
            }
            err_str("WARN: rows shm is not on tmpfs (--allow-non-tmpfs): writeback faults can stall the decoder thread\n");
        }
    }
    /* round 7: + sdr_rows_ext_t (hold stamps); 2026-12-12 colour=1: + sdr_rows_ext_uv_t; 2026-12-15 issue #92 option 1
       colour=1 + chroma_async=1: + sdr_rows_ext_uvseq_t (per-row uv_seq, the chroma worker bumps it). The file only
       grows: a reader that mapped a smaller extension of an earlier run must not fault on a shrunk file. */
    u64 need = (o->colour && o->chroma_async) ? (u64)SDR_ROWS_FILE_BYTES_UVSEQ
              : o->colour ? (u64)SDR_ROWS_FILE_BYTES_UV : (u64)SDR_ROWS_FILE_BYTES;
    s64 cur = sc6(62 /* SYS_lseek */, (u64)fd, 0, 2 /* SEEK_END */, 0, 0, 0);
    if (cur < 0 || (u64)cur < need) sc6(SYS_ftruncate, (u64)fd, need, 0, 0, 0, 0);
    s64 a = sc6(SYS_mmap, 0, need, 3 /* PROT_READ|PROT_WRITE */, 1 /* MAP_SHARED */, (u64)fd, 0);
    sys_close((int)fd);
    if (a < 0 && a > -4096) return 0;
    return (sdr_rows_shm_t *)a;
}

/* replay --realtime: hold each record until its last sample would have been on air at 15.36 MS/s */
static void laned_pace(dstr_t *d, uint64_t end, uint64_t *reap_ns)
{
    u64 rel = dstr_idx_ns(d, end - d->first_index);
    if (!g_pace_t0) g_pace_t0 = now_ns() - rel;
    u64 tgt = g_pace_t0 + rel;
    struct timespec ts = { (s64)(tgt / 1000000000ULL), (s64)(tgt % 1000000000ULL) };
    while (sc6(SYS_clock_nanosleep, CLOCK_MONOTONIC, 1 /* TIMER_ABSTIME */, (u64)&ts, 0, 0, 0) == -4 && !g_laned_stop) {}
    u64 now = now_ns();
    *reap_ns = now;
    if (g_drop_late_ns && now > tgt + g_drop_late_ns) d->skip_once = 1u;   /* behind: latest wins */
}

static char *kv_u(char *p, const char *k, u64 v) { p = buf_str(p, k); p = buf_str(p, "="); p = buf_u64(p, v); return buf_str(p, "\n"); }
static char *kv_s(char *p, const char *k, s64 v) { p = buf_str(p, k); p = buf_str(p, "="); p = buf_s64(p, v); return buf_str(p, "\n"); }
static char *kv_t(char *p, const char *k, const char *v) { p = buf_str(p, k); p = buf_str(p, "="); p = buf_str(p, v); return buf_str(p, "\n"); }

/* ---- analog.status for the streaming modes ----
 * No file I/O on the SCHED_FIFO decoder thread: a status thread (SCHED_OTHER, CPUs outside --cpus) asks the decoder
 * thread for a snapshot once per second (g_st_req). The decoder thread answers at its next loop pass with a copy of
 * its counters and a flip of the period histogram set (laned_flip_poll: one load when nothing is asked, ~1 us when it
 * is), then the status thread formats and writes the file. The decoder thread only touches a file at the very end,
 * for the final status, after the stream has stopped. */
typedef struct {
    u64 t;
    cvbs_stream_stats_t cs;
    u64 urb_done, urb_err, urb_submit_err, urb_rearm, urb_full, reap_passes, reap_ge3, reap_max, usb_bytes, span_max;
    u32 urb_pending_min, urb_inflight, urb_mmap, per_idx;
} laned_snap_t;

#define LANED_DSC_BYTES ((u32)__builtin_offsetof(dstr_t, per))   /* scalar head of dstr_t */
static u64 g_snap_raw[(LANED_DSC_BYTES + 7u) / 8u];
static laned_snap_t g_lsnap;
static volatile u32 g_st_req, g_st_ack, g_st_quit, g_st_done;
static s64 g_st_rc[3] = { 1, 1, 1 };   /* status thread: clone, affinity, sched return codes; 1 = not tried */
static u64 g_st_writes, g_st_write_max_ns, g_st_write_slow, g_st_flip_max_ns, g_st_flip_lat_max_ns;
static u64 g_st_t0;
static const laned_opt_t *g_st_opt;
static u8 g_st_stack[65536] __attribute__((aligned(16)));

static void laned_snap_fill(laned_snap_t *s)
{
    s->t = now_ns();
    cvbs_stream_get_stats(&g_cs, &s->cs);
    s->urb_done = g_q.done; s->urb_err = g_q.err; s->urb_submit_err = g_q.submit_err; s->urb_rearm = g_q.rearm;
    s->urb_full = g_q.full_batches; s->reap_passes = g_q.passes; s->reap_ge3 = g_q.batch_ge3; s->reap_max = g_q.batch_max;
    s->usb_bytes = g_q.bytes; s->span_max = g_q.span_max;
    s->urb_pending_min = g_q.pending_min == 0xffffffffu ? 0u : g_q.pending_min;
    s->urb_inflight = g_q.inflight;
    s->urb_mmap = g_urb_mmap;
    s->per_idx = g_ds.pcur;
}

/* decoder thread, once per loop pass */
static inline void laned_flip_poll(void)
{
    u32 r = __atomic_load_n(&g_st_req, __ATOMIC_ACQUIRE);
    if (r == g_st_ack) return;
    laned_snap_fill(&g_lsnap);
    dstr_set_std(&g_ds, g_lsnap.cs.is_pal);
    const u64 *src = (const u64 *)(const void *)&g_ds;
    for (u32 i = 0; i < LANED_DSC_BYTES / 8u; i++) g_snap_raw[i] = src[i];
    g_ds.pcur ^= 1u;                                  /* the decoder now writes the set the status thread cleared */
    __atomic_store_n(&g_st_ack, r, __ATOMIC_RELEASE);
}

/* CMD_IQ_STREAM_PH trailer reasons (AP_PH_END_* in stream/ap_bench.h) */
static const char *laned_end_name(const dstr_t *d)
{
    static const char *const nm[8] = { "done", "stop", "stall", "track", "send", "time", "nostart", "reject" };
    if (!d->ended) return "none";
    return d->end_reason < 8u ? nm[d->end_reason] : "unknown";
}

/* exit code when the M7 ended the stream itself: 0 for done / stop / time limit, 8 for a reject or a failure */
static int laned_end_rc(const dstr_t *d)
{
    if (d->end_status) return 8;
    return (d->end_reason == 0u || d->end_reason == 1u || d->end_reason == 5u) ? 0 : 8;
}

static char *laned_status_text(char *p, const laned_opt_t *o, const dstr_t *d, const dstr_hist_t *H,
                               const laned_snap_t *s, u64 t_start, u64 dt, const u64 prev[3], int final,
                               const char *live, const char *ant)
{
    u64 t = s->t, run = t - t_start + 1u;
    if (!dt) dt = 1;
    p = buf_str(p, "live="); p = buf_str(p, live);                    /* round 5: the per-second line (run: final) */
    p = kv_u(p, "link", s->cs.locked);
    p = kv_t(p, "mode", o->stream ? "stream" : (o->realtime ? "replay-realtime" : "replay-fast"));
    p = kv_t(p, "decoder", cvbs_stream_impl_name ? cvbs_stream_impl_name : "cvbs_stream");
    p = kv_u(p, "final", (u64)final);
    p = kv_u(p, "uptime_s", (t - t_start) / 1000000000ULL);
    p = kv_s(p, "temp_c", read_soc_temp_c());
    p = kv_u(p, "frames", d->fields);
    p = kv_u(p, "records", d->records);
    p = kv_u(p, "bytes", d->bytes_in);
    p = kv_u(p, "samples", d->samples);
    p = kv_u(p, "resyncs", d->resyncs);
    p = kv_u(p, "resync_bytes", d->resync_bytes);
    p = kv_u(p, "bad_hdr", d->bad_hdr);
    p = kv_u(p, "seq_gaps", d->seq_gaps);
    p = kv_u(p, "idx_gaps", d->idx_gaps);
    p = kv_u(p, "idx_back", d->idx_back);
    p = kv_u(p, "gap_samples", d->gap_samples);
    p = kv_u(p, "hf_gap", d->hf_gap);
    p = kv_u(p, "hf_overrun", d->hf_overrun);
    p = kv_u(p, "hf_testvec", d->hf_testvec);
    p = kv_u(p, "lane", d->lane);
    p = kv_u(p, "lane_switches", d->lane_switches);
    p = kv_u(p, "q_a", d->q_a);
    p = kv_u(p, "q_b", d->q_b);
    p = kv_u(p, "lane0_records", d->rec_lane[0]);
    p = kv_u(p, "lane1_records", d->rec_lane[1]);
    p = kv_u(p, "lane2_records", d->rec_lane[2]);
    p = kv_u(p, "q_a_avg", d->q_n[0] ? d->q_sum[0] / d->q_n[0] : 0u);
    p = kv_u(p, "q_a_max", d->q_max[0]);
    p = kv_u(p, "q_b_avg", d->q_n[1] ? d->q_sum[1] / d->q_n[1] : 0u);
    p = kv_u(p, "q_b_max", d->q_max[1]);
    p = kv_t(p, "lane_rms_rho", "not_in_records");                    /* lane B request, see daemon_STATUS.md */
    p = dstr_status_listen(p, d);                                      /* round 5 D1: listening / foreign / pauses */
    p = kv_u(p, "m7_cycles_last", d->m7_last);
    p = kv_u(p, "m7_cycles_p50", dstr_hist_pct(&H[DSTR_H_M7], 50));
    p = kv_u(p, "m7_cycles_p99", dstr_hist_pct(&H[DSTR_H_M7], 99));
    p = kv_u(p, "lines", d->lines);
    p = kv_u(p, "fields", d->fields);
    p = kv_u(p, "lines_s", final ? d->lines * 1000000000ULL / run : (d->lines - prev[0]) * 1000000000ULL / dt);
    p = kv_u(p, "fields_s_x10", final ? d->fields * 10000000000ULL / run : (d->fields - prev[1]) * 10000000000ULL / dt);
    p = kv_u(p, "records_s", final ? d->records * 1000000000ULL / run : (d->records - prev[2]) * 1000000000ULL / dt);
    p = kv_u(p, "rows_bad", d->rows_bad);
    p = kv_u(p, "lines_noisy", d->noisy);
    p = kv_u(p, "lines_flywheel", d->flywheel);
    p = kv_u(p, "lines_after_gap", d->after_gap);
    p = kv_u(p, "dec_locked", s->cs.locked);
    p = kv_t(p, "dec_std", s->cs.is_pal ? "PAL" : "NTSC");
    p = kv_u(p, "dec_vsync_seen", s->cs.vsync_seen);
    p = kv_u(p, "dec_vsync_flywheel", s->cs.vsync_missed_flywheel);
    p = kv_u(p, "dec_fields", s->cs.fields);
    p = dstr_status_dec(p, &s->cs);                                    /* round 5 step 1: lane A round 4 counters */
    if (&cvbs_stream_r7) p = kv_u(p, "dec7", cvbs_stream_r7);            /* round 7: decoder bits in use */
    else p = kv_t(p, "dec7", "na");
    if (o->colour) { p = kv_u(p, "colour", 1u); p = kv_u(p, "colour_rows", d->colour_rows); }   /* 2026-12-12 */
    p = kv_t(p, "clock_src", g_fc_on ? "cntvct" : "syscall");
    p = kv_u(p, "clock_cal_err_ns", g_fc_cal_err == ~0ull ? 0u : g_fc_cal_err);
    p = kv_u(p, "clock_cal_tries", g_fc_cal_tries);
    p = buf_str(p, "shm_fs_magic=0x"); p = buf_hex16(p, (u32)(g_shm_fs >> 16)); p = buf_hex16(p, (u32)g_shm_fs & 0xffffu);
    p = buf_str(p, "\n");
    p = kv_t(p, "shm_tmpfs", dstr_shm_fs_ok(g_shm_fs) ? "1" : "0");
    p = kv_u(p, "shm_allow_non_tmpfs", o->allow_nontmpfs);
    p = kv_u(p, "shm_h_changes", d->h_changes);
    p = kv_u(p, "drop_batch", o->drop_batch);
    p = kv_u(p, "latest_ms", o->latest_ms);
    p = kv_u(p, "drop_latest", d->drop_latest);                        /* records skipped by the per-record rule */
    p = kv_u(p, "drop_records", d->drop_records);
    p = kv_u(p, "drop_samples", d->drop_samples);
    p = kv_u(p, "drop_ms", d->drop_samples * 1000u / d->fs_hz);
    p = kv_u(p, "hdr_implausible", d->hdr_implausible);
    p = kv_u(p, "partial_dropped", d->partial_dropped);
    p = kv_u(p, "m7_end", d->ended);                                   /* CMD_IQ_STREAM_PH trailer (ap_ph_end_t) */
    p = buf_str(p, "m7_end_status=0x"); p = buf_hex16(p, d->end_status >> 16); p = buf_hex16(p, d->end_status & 0xffffu);
    p = buf_str(p, "\n");
    p = kv_u(p, "m7_end_reason", d->end_reason);
    p = kv_t(p, "m7_end_reason_name", laned_end_name(d));
    p = kv_u(p, "m7_end_mode", d->end_mode);
    p = kv_u(p, "m7_end_records", d->end_records);
    p = kv_u(p, "m7_end_samples", d->end_samples);
    p = kv_u(p, "m7_end_gaps", d->end_gaps);
    p = kv_u(p, "m7_end_overruns", d->end_overruns);
    p = kv_u(p, "m7_end_send_retries", d->end_send_retries);
    p = kv_u(p, "m7_end_lap_est", d->end_lap_est);
    p = kv_u(p, "m7_end_rate_khz", d->end_rate_khz);
    p = kv_u(p, "m7_end_covered_pct_x100", dstr_covered_x1e4(d));    /* lane B round 8: payload / (wall x rate) */
    p = kv_u(p, "m7_end_wall_ticks", d->end_wall_ticks);
    p = kv_u(p, "m7_end_payload_steps", d->end_payload_steps);
    p = kv_u(p, "m7_end_stream_steps", d->end_stream_steps);
    p = kv_u(p, "m7_end_safe_ticks", d->end_safe_ticks);
    p = dstr_status_arm(p, d);                                         /* round 6: lane B round 9 ARM2 block (280 B) */
    p = kv_u(p, "trl_bad", d->trl_bad);
    p = kv_u(p, "fs_hz", d->fs_hz);                                    /* decoder rate (DECIM2: half the ring rate) */
    p = kv_u(p, "codes_per_pi", d->cpp);
    p = kv_u(p, "rec_abs8", d->rec_abs8);
    p = kv_u(p, "rec_decim2", d->rec_decim2);
    p = kv_u(p, "abs8_zero_starts", d->abs8_zero_starts);              /* ABS8 records fed with diff 0 at the start */
    p = kv_u(p, "fs_changes", d->fs_changes);
    p = kv_t(p, "set_codes_per_pi", cvbs_stream_set_codes_per_pi ? "1" : "0");
    p = kv_u(p, "dec_ns_per_sample_x100", d->samples ? d->dec_ns * 100u / d->samples : 0u);
    p = kv_t(p, "age_def", "shm_store_ns-(off+t(sync_index+line_len)),off=min_1-2s(reap_ns-t(record_end_index))");
    p = kv_t(p, "age_window", final ? "run" : "period");
    p = kv_u(p, "age_valid", (o->stream || o->realtime) ? 1u : 0u);
    p = kv_u(p, "age_n", H[DSTR_H_AGE].n);
    p = kv_u(p, "age_p50_us", dstr_hist_pct(&H[DSTR_H_AGE], 50) / 1000u);
    p = kv_u(p, "age_p95_us", dstr_hist_pct(&H[DSTR_H_AGE], 95) / 1000u);
    p = kv_u(p, "age_p99_us", dstr_hist_pct(&H[DSTR_H_AGE], 99) / 1000u);
    p = kv_u(p, "age_max_us", H[DSTR_H_AGE].max / 1000u);
    p = kv_u(p, "age_over_20ms_lines", d->age_over_ceil);
    p = kv_u(p, "rec_lat_p50_us", dstr_hist_pct(&H[DSTR_H_REC], 50) / 1000u);
    p = kv_u(p, "rec_lat_p99_us", dstr_hist_pct(&H[DSTR_H_REC], 99) / 1000u);
    p = kv_u(p, "rec_lat_max_us", H[DSTR_H_REC].max / 1000u);
    p = kv_u(p, "lag_p50_smp", dstr_hist_pct(&H[DSTR_H_LAG], 50));
    p = kv_u(p, "lag_max_smp", H[DSTR_H_LAG].max);
    p = dstr_status_stages(p, H);                                      /* round 5 D2: stage ages, same window */
    p = dstr_status_r7(p, d, H, &g_clk);                               /* round 7: hold stamp, off window, clock */
    p = dstr_status_r8(p, d, o->cl.clean, ant);                        /* round 8: clean options, counters, ant= */
    p = kv_s(p, "rt_affinity_rc", g_rt_rc[0]);
    p = kv_s(p, "rt_sched_rc", g_rt_rc[1]);
    p = kv_s(p, "rt_mlock_rc", g_rt_rc[2]);
    p = kv_u(p, "rt_prio", o->rt ? o->prio : 0u);
    p = buf_str(p, "rt_cpus=0x"); p = buf_hex16(p, o->rt ? o->cpus : 0u); p = buf_str(p, "\n");
    p = kv_s(p, "st_thread_rc", g_st_rc[0]);
    p = kv_s(p, "st_affinity_rc", g_st_rc[1]);
    p = kv_s(p, "st_sched_rc", g_st_rc[2]);
    p = kv_u(p, "st_writes", g_st_writes);
    p = kv_u(p, "st_write_max_us", g_st_write_max_ns / 1000u);
    p = kv_u(p, "st_write_over_20ms", g_st_write_slow);
    p = kv_u(p, "st_flip_wait_max_us", g_st_flip_max_ns / 1000u);      /* status thread side, incl. its own wake-up */
    p = kv_u(p, "st_flip_lat_max_us", g_st_flip_lat_max_ns / 1000u);   /* decoder side: request -> snapshot taken */
    if (o->stream) {
        p = kv_u(p, "urbs", o->urbs);
        p = kv_u(p, "urb_bytes", o->urb_bytes);
        p = kv_u(p, "queue_kib", o->queue_kib);
        p = kv_u(p, "urb_bytes_avg", s->urb_done ? s->usb_bytes / s->urb_done : 0u);   /* bytes per completion */
        p = kv_u(p, "urb_starve_per_min", s->urb_full * 60000000000ULL / run);
        p = kv_u(p, "urb_mmap", s->urb_mmap);
        p = kv_u(p, "urb_done", s->urb_done);
        p = kv_u(p, "urb_err", s->urb_err);
        p = kv_u(p, "urb_submit_err", s->urb_submit_err);
        p = kv_u(p, "urb_rearm", s->urb_rearm);
        p = kv_u(p, "urb_inflight", s->urb_inflight);
        p = kv_u(p, "urb_pending_min", s->urb_pending_min);
        p = kv_u(p, "urb_starve", s->urb_full);                /* passes that found the whole queue completed */
        p = kv_u(p, "reap_passes", s->reap_passes);
        p = kv_u(p, "reap_batch_max", s->reap_max);
        p = kv_u(p, "reap_batch_ge3", s->reap_ge3);
        p = kv_u(p, "pass_span_max_us", s->span_max * 1000000ULL / d->fs_hz);
        p = kv_u(p, "usb_kb_s", s->usb_bytes * 1000000ULL / run);
    } else {
        p = kv_u(p, "wall_ms", (t - t_start) / 1000000ULL);
        p = kv_u(p, "x_realtime_x100", d->samples ? (d->samples * 100000000000ULL / d->fs_hz) / run : 0u);
        p = kv_u(p, "ns_per_sample_total_x100", d->samples ? (t - t_start) * 100u / d->samples : 0u);
    }
    return p;
}

static void laned_status_write(const laned_opt_t *o, const char *buf, size_t len)
{
    char tmp[200];
    scpy(tmp, o->status); scat(tmp, ".tmp");
    write_file_atomic(tmp, o->status, buf, len);
}

static void laned_sleep_ns(u64 ns)
{
    struct timespec ts = { (s64)(ns / 1000000000ULL), (s64)(ns % 1000000000ULL) };
    sc6(SYS_nanosleep, (u64)&ts, 0, 0, 0, 0, 0);
}

/* the status thread */
static int laned_status_main(void *arg)
{
    (void)arg;
    const laned_opt_t *o = g_st_opt;
    static char buf[8192];
    u64 mask = (~(u64)o->cpus) & 0xffffu;            /* stay off the decoder CPUs (xHCI IRQs are on CPU 0 anyway) */
    if (!o->rt || !mask) mask = 0x3u;
    g_st_rc[1] = sc6(SYS_sched_setaffinity, 0, sizeof(mask), (u64)&mask, 0, 0, 0);
    s32 prm = 0;
    g_st_rc[2] = sc6(SYS_sched_setscheduler, 0, 0 /* SCHED_OTHER */, (u64)&prm, 0, 0, 0);
    u64 t_last = g_st_t0, next = g_st_t0 + 1000000000ULL, prev[3] = { 0, 0, 0 };
    static dstr_live_t lp, ln;                       /* round 5: per-second line, previous and current snapshot */
    static char lb[400], ab[320];
    u64 clk_s = 0;
    lp.t = g_st_t0;
    while (!g_st_quit) {
        u64 t = now_ns();
        if (t < next) { u64 w = next - t; laned_sleep_ns(w > 100000000ULL ? 100000000ULL : w); continue; }
        next += 1000000000ULL;
        if (next < t) next = t + 1000000000ULL;
        u32 r = g_st_req + 1u;
        u64 tw = now_ns();
        __atomic_store_n(&g_st_req, r, __ATOMIC_RELEASE);
        while (__atomic_load_n(&g_st_ack, __ATOMIC_ACQUIRE) != r && !g_st_quit) laned_sleep_ns(1000000ULL);
        if (__atomic_load_n(&g_st_ack, __ATOMIC_ACQUIRE) != r) break;   /* quit while the decoder had not answered */
        u64 fw = now_ns() - tw;
        if (fw > g_st_flip_max_ns) g_st_flip_max_ns = fw;
        /* Round 1 saw st_flip_wait_max ~31 ms with --shm none while line age stayed <= 1.1 ms: that wait includes
         * this SCHED_OTHER thread's own wake-up from its 1 ms sleeps on the busy CPUs 0-1. The decoder side alone is
         * the time from the request to the snapshot (s->t is taken by the decoder thread when it answers). */
        u64 fl = g_lsnap.t > tw ? g_lsnap.t - tw : 0u;
        if (fl > g_st_flip_lat_max_ns) g_st_flip_lat_max_ns = fl;
        const laned_snap_t *s = &g_lsnap;
        const dstr_t *d = (const dstr_t *)(const void *)g_snap_raw;   /* scalar head only */
        dstr_live_take(&ln, d, &s->cs, s->t);
        char *lq = buf_str(lb, "live ");
        dstr_live_line(lq, &lp, &ln, d, s->cs.is_pal);
        out_str(lb);                                 /* stdout: the lead reads it live during a drone window */
        if (++clk_s % 10u == 0u) laned_clk_sample(clk_s);   /* round 7: clock offset every 10 s */
        const char *aq = 0;                          /* round 8: per-antenna score of this period */
        if (d->cl_score) { aq = buf_str(ab, "ant "); buf_str(dstr_ant_line((char *)aq, &lp, &ln, d->fs_hz), "\n"); out_str(ab); }
        for (u32 i = 0; i < sizeof(ln) / 8u; i++) ((u64 *)(void *)&lp)[i] = ((const u64 *)(const void *)&ln)[i];
        char *p = laned_status_text(buf, o, d, g_ds.per[s->per_idx], s, g_st_t0, s->t - t_last, prev, 0, lq, aq);
        u64 tws = now_ns();
        laned_status_write(o, buf, (size_t)(p - buf));
        u64 wd = now_ns() - tws;
        g_st_writes++;
        if (wd > g_st_write_max_ns) g_st_write_max_ns = wd;
        if (wd > 20000000ULL) g_st_write_slow++;
        dstr_period_clear(&g_ds, s->per_idx);       /* retired set: cleared before the next request */
        prev[0] = d->lines; prev[1] = d->fields; prev[2] = d->records;
        t_last = s->t;
    }
    __atomic_store_n(&g_st_done, 1u, __ATOMIC_RELEASE);
    return 0;
}

/* clone(CLONE_VM|FS|FILES|SIGHAND|THREAD|SYSVSEM): x0 flags, x1 stack top, x2 fn, x3 arg. The child pops fn and arg
 * from its new stack, calls fn(arg) and leaves with exit(2) (not exit_group). */
long laned_clone(u64 flags, void *stack_top, int (*fn)(void *), void *arg);
__asm__(
    ".text\n"
    ".balign 4\n"
    ".type laned_clone, %function\n"
    "laned_clone:\n"
    "    and  x1, x1, #-16\n"
    "    stp  x2, x3, [x1, #-16]!\n"
    "    mov  x2, xzr\n"
    "    mov  x3, xzr\n"
    "    mov  x4, xzr\n"
    "    mov  x8, #220\n"
    "    svc  #0\n"
    "    cbz  x0, 1f\n"
    "    ret\n"
    "1:  ldp  x1, x0, [sp], #16\n"
    "    blr  x1\n"
    "    mov  x8, #93\n"
    "    svc  #0\n"
    "    b    .\n"
    ".size laned_clone, .-laned_clone\n");

static void laned_status_start(const laned_opt_t *o, u64 t0)
{
    g_st_opt = o; g_st_t0 = t0; g_st_quit = 0u; g_st_done = 0u;
    g_st_rc[0] = laned_clone(0x50f00ULL, g_st_stack + sizeof(g_st_stack), laned_status_main, 0);
    if (g_st_rc[0] < 0) err_str("WARN: no status thread; analog.status is written only at the end\n");
}

/* decoder thread, after the stream stopped: stop the status thread, then write the whole-run status */
static void laned_status_final(const laned_opt_t *o, u64 t0)
{
    static char buf[8192];
    g_st_quit = 1u;
    if (g_st_rc[0] > 0)
        for (u32 k = 0; k < 3000u && !__atomic_load_n(&g_st_done, __ATOMIC_ACQUIRE); k++) laned_sleep_ns(1000000ULL);
    laned_snap_t s;
    laned_snap_fill(&s);
    dstr_set_std(&g_ds, s.cs.is_pal);
    laned_clk_sample((s.t - t0) / 1000000000ULL);    /* round 7: clock offset at the end */
    u64 prev[3] = { 0, 0, 0 };
    static dstr_live_t l0, l1;                       /* round 5: the per-second line over the whole run */
    static char lb[400], ab[320];
    l0.t = t0;
    dstr_live_take(&l1, &g_ds, &s.cs, s.t);
    dstr_live_line(lb, &l0, &l1, &g_ds, s.cs.is_pal);
    if (g_ds.cl_score) buf_str(dstr_ant_line(ab, &l0, &l1, g_ds.fs_hz), "\n");   /* round 8: whole run */
    char *p = laned_status_text(buf, o, &g_ds, g_ds.tot, &s, t0, s.t - t0, prev, 1, lb, g_ds.cl_score ? ab : 0);
    laned_status_write(o, buf, (size_t)(p - buf));
    sys_write(1, buf, (size_t)(p - buf));
}

/* ---- issue #92 option 1 (2026-12-15): the chroma worker thread ----
 * With colour=1 + chroma_async=1 the decoder thread defers each finished line's per-pixel chroma to a small ring and
 * moves on; this SCHED_OTHER thread, pinned off the decoder CPUs (like the status thread), runs the pending jobs and
 * publishes each row's UV into the shm UV extension, bumping uv_seq[row] so a reader can tell fresh uv from stale.
 * The decoder thread no longer copies uv with its luma (d->uv_async). Started only when the stream decoder is linked
 * and colour+chroma_async are on; stopped (and the ring drained) at the end of the run. */
static volatile u32 g_cw_quit, g_cw_done;
static s64 g_cw_rc[3] = { 1, 1, 1 };   /* chroma worker: clone, affinity, sched return codes; 1 = not tried */
static u8 g_cw_stack[65536] __attribute__((aligned(16)));
static const laned_opt_t *g_cw_opt;

/* the drain callback: copy one finished row's UV into the shm extension, then bump uv_seq[row] (store-release, so a
 * reader that sees the new uv_seq also sees the uv bytes). The worker is the only writer of uv_seq[row]. */
static void laned_chroma_on_uv(void *ctx, int32_t row, const uint8_t *uv)
{
    (void)ctx;
    if (row < 0 || row >= (int32_t)SDR_ROWS_H_MAX) return;
    sdr_rows_ext_uv_t *uvx = g_ds.uvx;
    if (uvx) {
        uint8_t *dst = uvx->uv[row];
        for (uint32_t x = 0; x < SDR_ROWS_W; x++) dst[x] = uv[x];
    }
    sdr_rows_ext_uvseq_t *uvseq = g_ds.uvseq;
    if (uvseq) {
        uint32_t next = __atomic_load_n(&uvseq->uv_seq[row], __ATOMIC_RELAXED) + 1u;
        __atomic_store_n(&uvseq->uv_seq[row], next, __ATOMIC_RELEASE);
    }
}

static int laned_chroma_main(void *arg)
{
    (void)arg;
    const laned_opt_t *o = g_cw_opt;
    u64 mask = (~(u64)o->cpus) & 0xffffu;            /* stay off the decoder CPUs, like the status thread */
    if (!o->rt || !mask) mask = 0x3u;
    g_cw_rc[1] = sc6(SYS_sched_setaffinity, 0, sizeof(mask), (u64)&mask, 0, 0, 0);
    s32 prm = 0;
    g_cw_rc[2] = sc6(SYS_sched_setscheduler, 0, 0 /* SCHED_OTHER */, (u64)&prm, 0, 0, 0);
    /* The ring is filled once per line (~64 us); the worker is faster than the decoder per line, so it is idle most
     * of the time. Poll: drain everything pending, and when the ring is empty nap 20 us (well under one line) so the
     * UV never lags more than one nap behind the decoder. A futex wake would cut the nap, but the ring in
     * cvbs_stream.c has no futex word and the UV is not latency-critical the way the luma is. */
    while (!g_cw_quit) {
        if (!cvbs_stream_chroma_drain(laned_chroma_on_uv, 0)) laned_sleep_ns(20000ULL);
    }
    __atomic_store_n(&g_cw_done, 1u, __ATOMIC_RELEASE);
    return 0;
}

static void laned_chroma_start(const laned_opt_t *o)
{
    g_cw_opt = o; g_cw_quit = 0u; g_cw_done = 0u;
    g_cw_rc[0] = laned_clone(0x50f00ULL, g_cw_stack + sizeof(g_cw_stack), laned_chroma_main, 0);
    if (g_cw_rc[0] < 0) err_str("WARN: no chroma worker thread; UV stays grey with chroma_async=1\n");
}

/* decoder thread, after the stream stopped: stop the worker, then drain any line it had not picked up so the last
 * frame's UV is published before the shm goes away. */
static void laned_chroma_final(void)
{
    g_cw_quit = 1u;
    if (g_cw_rc[0] > 0)
        for (u32 k = 0; k < 3000u && !__atomic_load_n(&g_cw_done, __ATOMIC_ACQUIRE); k++) laned_sleep_ns(1000000ULL);
    cvbs_stream_chroma_drain(laned_chroma_on_uv, 0);
}

static void laned_pgm(const char *path, const sdr_rows_shm_t *s)
{
    if (!path || !s) return;
    char hdr[32], *p = hdr;
    p = buf_str(p, "P5\n640 "); p = buf_u64(p, s->h); p = buf_str(p, "\n255\n");
    s64 fd = sys_open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return;
    sys_write((int)fd, hdr, (size_t)(p - hdr));
    sys_write((int)fd, (const void *)s->rows, (size_t)s->h * SDR_ROWS_W);
    sys_close((int)fd);
}

static void laned_defaults(laned_opt_t *o)
{
    if (!o->shm) o->shm = o->stream ? SDR_ROWS_PATH : "/tmp/laneD_rows.shm";   /* both on tmpfs */
    if (!o->status) o->status = o->stream ? PATH_ANALOG_ST : ODJI_DIR "/laneD_analog.status";
    if (!o->rt_set) o->rt = o->stream ? 1u : 0u;
    if (o->urb_bytes < 4096u) o->urb_bytes = 4096u;
    if (o->urb_bytes > 65536u) o->urb_bytes = 65536u;
    o->urb_bytes &= ~1023u;
    if (o->queue_kib > 1024u) o->queue_kib = 1024u;
    if (!o->urbs) o->urbs = dstr_urbs_for(o->queue_kib * 1024u, o->urb_bytes);   /* auto: sized in bytes */
    if (o->urbs < 2u) o->urbs = 2u;
    if (o->urbs > LANED_MAX_URBS) o->urbs = LANED_MAX_URBS;
    if ((u64)2u * o->urbs * o->urb_bytes > sizeof(g_iq_buf))       /* 2 buffers per slot must fit the static pool */
        o->urbs = (u32)(sizeof(g_iq_buf) / (2u * (u64)o->urb_bytes));
    if (o->drop_batch == 1u) o->drop_batch = 2u;                   /* 1 would drop in every pass */
    g_drop_late_ns = (o->realtime && o->latest_ms) ? (u64)o->latest_ms * 1000000ULL : 0u;
    if (o->read_bytes < 1u) o->read_bytes = 1u;
    if (o->read_bytes > 65536u) o->read_bytes = 65536u;
    if (o->loops < 1u) o->loops = 1u;
}

static void laned_kv(laned_opt_t *o, const char *s)
{
    if (starts_with(s, "ant=")) o->ant = (u32)parse_dec(s + 4);
    else if (starts_with(s, "freq=")) o->freq = (u32)parse_dec(s + 5);
    else if (starts_with(s, "chunks=")) o->chunks = (u32)parse_dec(s + 7);
    else if (starts_with(s, "urbs=")) o->urbs = (u32)parse_dec(s + 5);
    else if (starts_with(s, "urb_kib=")) o->urb_bytes = (u32)parse_dec(s + 8) * 1024u;
    else if (starts_with(s, "mmap=")) o->mmap = (u32)parse_dec(s + 5);
    else if (starts_with(s, "drop_batch=")) o->drop_batch = (u32)parse_dec(s + 11);
    else if (starts_with(s, "queue_kib=")) o->queue_kib = (u32)parse_dec(s + 10);
    else if (starts_with(s, "latest_ms=")) o->latest_ms = (u32)parse_dec(s + 10);
    else if (starts_with(s, "dec7=")) o->dec7 = (u32)parse_dec(s + 5);
    else if (starts_with(s, "colour=")) o->colour = (u32)parse_dec(s + 7);
    else if (starts_with(s, "offwin_ms=")) o->offwin_ms = (u32)parse_dec(s + 10);
    else if (starts_with(s, "pretune=")) o->pretune = (u32)parse_dec(s + 8);
    else if (starts_with(s, "pretune_ms=")) o->pretune_ms = (u32)parse_dec(s + 11);
    else if (dstr_clean_kv(&o->cl, s, 0)) { }                          /* round 8: clean= drop10= hold= hlp= vlp= score= */
    else if (starts_with(s, "flags=")) {
        const char *v = s + 6;
        if (v[0] >= '0' && v[0] <= '9') o->flags = (u32)parse_dec(v);
        else {
            o->flags = 0u;
            for (const char *q = v; *q; q++) {
                if (starts_with(q, "select")) o->flags |= PH_FLAG_SELECT;
                if (starts_with(q, "testvec")) o->flags |= PH_FLAG_TESTVEC;
                if (starts_with(q, "mrc")) o->flags |= PH_FLAG_MRC;
                if (starts_with(q, "abs8")) o->flags |= DSTR_F_ABS8;       /* lane B round 8: names of the a3 bits */
                if (starts_with(q, "d2")) o->flags |= DSTR_F_D2;
                if (starts_with(q, "yield0")) o->flags |= DSTR_F_YIELD0;   /* SAFE bits 0 -> 20 ticks */
                if (starts_with(q, "pieces")) o->flags |= DSTR_F_PIECES;
                if (starts_with(q, "y0force")) o->flags |= DSTR_F_Y0_FORCE;
            }
        }
    }
}

/* round 7: decoder bits before cvbs_stream_init reads them (weak: the stub build has none), clock log, shm ext */
static void laned_r7_setup_pre(const laned_opt_t *o)
{
    if (&cvbs_stream_r7) cvbs_stream_r7 = dstr_clean_dec7(&o->cl, o->dec7);   /* round 8: clean=1 adds VPAT FLY CLAMP */
    if (&cvbs_stream_colour) cvbs_stream_colour = o->colour ? 1u : 0u;          /* 2026-12-12: chroma stage */
    /* 2026-12-15 issue #92 option 1: chroma_async=1 (with colour) defers the per-pixel chroma to the worker thread. */
    if (&cvbs_stream_chroma_async) cvbs_stream_chroma_async = (o->colour && o->chroma_async) ? 1u : 0u;
    dstr_bzero(&g_clk, sizeof(g_clk));
    laned_clk_sample(0);
}
static void laned_r7_setup_post(const laned_opt_t *o, sdr_rows_shm_t *shm)
{
    if (o->offwin_ms) g_ds.off_win_ns = (u64)o->offwin_ms * 1000000ULL;
    if (shm) dstr_shm_ext(&g_ds, (sdr_rows_ext_t *)(void *)(shm + 1));
    g_ds.colour = (o->colour && &cvbs_stream_colour) ? 1u : 0u;                  /* 2026-12-12 colour */
    if (shm) dstr_shm_uv(&g_ds, g_ds.colour ? (sdr_rows_ext_uv_t *)(void *)((u8 *)shm + SDR_ROWS_FILE_BYTES) : 0);
    /* 2026-12-15 issue #92 option 1: chroma_async -> the worker thread publishes uv + uv_seq; the decoder skips uv. */
    g_ds.uv_async = (g_ds.colour && o->chroma_async && &cvbs_stream_chroma_async) ? 1u : 0u;
    if (shm) dstr_shm_uvseq(&g_ds, g_ds.uv_async ? (sdr_rows_ext_uvseq_t *)(void *)((u8 *)shm + SDR_ROWS_FILE_BYTES_UV) : 0);
    dstr_clean_apply(&g_ds, &o->cl);                 /* round 8: publish policies (all 0 = the round-7 path) */
}

static int laned_replay(laned_opt_t *o)
{
    if (!laned_have_decoder()) { err_str("ERROR: stream decoder not linked (build: bash stream/daemon_build.sh final)\n"); return 9; }
    s64 fd = sys_open(o->replay, O_RDONLY, 0);
    if (fd < 0) { err_str("ERROR: cannot open the replay file\n"); return 1; }
    sdr_rows_shm_t *shm = laned_shm_open(o);
    if (g_shm_refused) { sys_close((int)fd); return 7; }
    if (!shm && !streq(o->shm, "none")) err_str("WARN: shm not mapped, rows are not published\n");
    fast_clock_init((int)o->fastclk);
    laned_r7_setup_pre(o);
    dstr_init(&g_ds, 15360000u, &g_cs, shm);
    if (shm) g_ds.wseq = dstr_shm_init(shm, (u32)sc6(SYS_getpid, 0, 0, 0, 0, 0, 0));
    laned_r7_setup_post(o, shm);
    if (o->realtime) g_ds.pace = laned_pace;
    laned_signals();
    u64 t0 = now_ns(), span = 0;
    laned_status_start(o, t0);          /* before laned_rt(): the status thread never runs SCHED_FIFO */
    if (g_ds.uv_async) laned_chroma_start(o);   /* issue #92 option 1: chroma worker, also before laned_rt() */
    laned_rt(o);
    u8 *rd = g_iq_buf;                  /* the snapshot buffer is free in this mode */
    u32 seqs = 0;
    for (u32 lp = 0; lp < o->loops && !g_laned_stop; lp++) {
        if (lp) {
            sc6(SYS_lseek, (u64)fd, 0, 0 /* SEEK_SET */, 0, 0, 0);
            g_ds.idx_add = (u64)lp * (span + g_ds.fs_hz / 1000u);   /* passes are 1 ms apart: one gap each */
            g_ds.seq_add = lp * seqs;
        }
        for (;;) {
            s64 n = sys_read((int)fd, rd, o->read_bytes);
            if (n <= 0) break;
            dstr_push(&g_ds, rd, (u32)n, now_ns());
            laned_flip_poll();
            u64 t = now_ns();
            if (o->seconds && t - t0 >= (u64)o->seconds * 1000000000ULL) g_laned_stop = 1u;
            if (g_laned_stop) break;
        }
        if (lp == 0) { span = g_ds.next_index - g_ds.first_index; seqs = g_ds.last_seq - g_ds.first_seq + 1u; }
    }
    sys_close((int)fd);
    if (g_ds.uv_async) laned_chroma_final();   /* issue #92 option 1: stop the worker, drain the last UV before shm goes */
    laned_status_final(o, t0);
    laned_pgm(o->pgm, shm);
    return g_ds.records ? 0 : 1;
}

/* usbfs hooks for dstr_urbq_t (ctx = the usbfs fd) */
static int laned_submit_hook(void *ctx, uint32_t i, uint8_t *buf)
{
    struct usbdevfs_urb *u = &g_urbs[i];
    mset(u, 0, sizeof(*u));
    u->type = USBDEVFS_URB_TYPE_BULK;
    u->endpoint = EP_IN;
    u->buffer = buf;
    u->buffer_length = (s32)g_urb_sz;
    u->usercontext = (void *)(u64)i;
    return sys_ioctl((int)(s64)ctx, USBDEVFS_SUBMITURB, u) < 0 ? -1 : 0;
}

static int laned_reap_hook(void *ctx, uint32_t *slot, uint8_t **buf, int32_t *got, int32_t *status)
{
    struct usbdevfs_urb *u = 0;
    s64 r = sys_ioctl((int)(s64)ctx, USBDEVFS_REAPURBNDELAY, &u);
    if (r < 0 || !u) return (r == -11 /* EAGAIN */) ? 1 : -1;
    *slot = (u32)(u64)u->usercontext; *buf = (u8 *)u->buffer; *got = u->actual_length; *status = u->status;
    return 0;
}

/* offset of the PING reply (odji_rsp: magic, cmd, ...) anywhere in a drained transfer, -1 if none: a reply that
 * follows a record without a short packet in between is found too */
static s64 laned_find_pong(const u8 *b, s64 n)
{
    for (s64 i = 0; i + 16 <= n; i++) {
        u32 w0 = (u32)b[i] | (u32)b[i + 1] << 8 | (u32)b[i + 2] << 16 | (u32)b[i + 3] << 24;
        u32 w1 = (u32)b[i + 4] | (u32)b[i + 5] << 8 | (u32)b[i + 6] << 16 | (u32)b[i + 7] << 24;
        if (w0 == ODJI_MAGIC && w1 == CMD_PING) return i;
    }
    return -1;
}

static int laned_stream(int fd, laned_opt_t *o)
{
    struct odji_rsp rsp;
    if (!laned_have_decoder()) { err_str("ERROR: stream decoder not linked (build: bash stream/daemon_build.sh final)\n"); return 9; }
    if (DSTR_Y0_REFUSED(o->flags)) {   /* lane B round 8 step 2: before any command to the M7 */
        err_str("ERROR: flags yield0 (0x10000) only with d2 (0x4000) until hardware proves other formats; y0force (0x40000) overrides\n");
        return 2;
    }
    sdr_rows_shm_t *shm = laned_shm_open(o);          /* before any command to the M7: a refused path changes nothing */
    if (g_shm_refused) return 7;
    u32 plan[2];
    const u32 nplan = dstr_tune_plan(o->freq, o->pretune, plan);       /* default: one step = SET_BW 4 + TUNE freq */
    for (u32 i = 0; i < nplan; i++) if (!mhz_to_nf(plan[i])) { err_str("ERROR: freq out of calibrated 5 GHz range\n"); return 2; }
    for (u32 i = 0; i < nplan; i++) {
        u32 nf = mhz_to_nf(plan[i]), rb = 0, tres[2] = {0};
        s2_cmd(fd, CMD_SET_BW, 4u, 0, 0, 0, &rsp, &rb, 4u, 3000);
        s2_cmd(fd, CMD_TUNE_5G, nf, 0, 0, 0, &rsp, tres, sizeof(tres), 3000);
        if (nplan > 1u) {                            /* r8-arm task: only with pretune (default output unchanged) */
            char m[128], *mp = m;
            mp = buf_str(mp, "pretune: step="); mp = buf_u64(mp, i); mp = buf_str(mp, " mhz="); mp = buf_u64(mp, plan[i]);
            mp = buf_str(mp, " bw_rb=0x"); mp = buf_hex16(mp, rb >> 16); mp = buf_hex16(mp, rb & 0xffffu);
            mp = buf_str(mp, " tune=0x"); mp = buf_hex16(mp, tres[0] >> 16); mp = buf_hex16(mp, tres[0] & 0xffffu);
            mp = buf_str(mp, " 0x"); mp = buf_hex16(mp, tres[1] >> 16); mp = buf_hex16(mp, tres[1] & 0xffffu);
            mp = buf_str(mp, "\n");
            out_str(m);
            if (i + 1u < nplan) sleep_ms(o->pretune_ms ? o->pretune_ms : 50u);
        }
    }
    if (!shm && !streq(o->shm, "none")) err_str("WARN: shm not mapped, rows are not published\n");
    fast_clock_init((int)o->fastclk);
    laned_r7_setup_pre(o);
    dstr_init(&g_ds, 15360000u, &g_cs, shm);
    if (shm) g_ds.wseq = dstr_shm_init(shm, (u32)sc6(SYS_getpid, 0, 0, 0, 0, 0, 0));
    laned_r7_setup_post(o, shm);
    g_ds.latest_ns = (u64)o->latest_ms * 1000000ULL;      /* latest wins per record (stream/daemon_stream.h) */
    laned_signals();
    u64 t0 = now_ns();
    laned_status_start(o, t0);          /* before laned_rt(): the status thread never runs SCHED_FIFO */
    if (g_ds.uv_async) laned_chroma_start(o);   /* issue #92 option 1: chroma worker, also before laned_rt() */
    laned_rt(o);

    /* 2 buffers per slot: nu in flight + up to nu held by one reap pass. Default: plain memory, the kernel copies each
     * URB (a few us per 16 KiB). mmap=1 maps usbfs DMA memory instead and decodes from it: opt-in for an A/B test only,
     * because on a non-coherent arm64 xHCI that mapping is uncached (slow decode) or, without the 2020 stable fix,
     * cached over DMA (stale data). Buffer reuse is safe either way: dstr_urbq_pass never queues a buffer it parses. */
    u32 nu = o->urbs, sz = o->urb_bytes, nbuf = 2u * nu;
    u8 *pool = g_iq_buf;
    g_urb_sz = sz;
    if (o->mmap) {
        s64 a = sc6(SYS_mmap, 0, (u64)nbuf * sz, 3, 1, (u64)fd, 0);
        if (!(a < 0 && a > -4096)) { pool = (u8 *)a; g_urb_mmap = 1u; }
    }
    dstr_urbq_init(&g_q, nu, pool, sz);
    g_q.reap = laned_reap_hook; g_q.submit = laned_submit_hook; g_q.ctx = (void *)(s64)fd;
    g_q.stop = &g_laned_stop; g_q.drop_batch = o->drop_batch; g_q.t_data = t0;
    for (u32 i = 0; i < nu; i++) dstr_urbq_arm(&g_q, i);

    int rc = 0;
    struct odji_req req = { ODJI_MAGIC, CMD_IQ_STREAM_PH, o->chunks, o->ant, 4u, o->flags };
    if (g_q.inflight == 0 || bulk_xfer(fd, EP_OUT, &req, sizeof(req), 2000) != (s64)sizeof(req)) {
        err_str("ERROR: could not start CMD_IQ_STREAM_PH\n");
        rc = 3;
        g_laned_stop = 1u;
    }
    /* Every pass is bounded (at most nu URBs, stop flag checked before each reap), so the stop signals, --seconds,
     * chunks= and the no-data check below run at least once per pass even when decoding is slower than real time. */
    while (!g_laned_stop) {
        struct k_pollfd pfd = { fd, 4 /* POLLOUT: a completed URB can be reaped */, 0 };
        struct timespec tmo = { 0, 100000000 };
        sc6(SYS_ppoll, (u64)&pfd, 1, (u64)&tmo, 0, 8, 0);
        int k = dstr_urbq_pass(&g_ds, &g_q);
        laned_flip_poll();
        u64 t = now_ns();
        if (k < 0) { err_str("ERROR: USB stream failed (device gone or reap error)\n"); rc = 4; break; }
        if (g_ds.ended) { rc = laned_end_rc(&g_ds); break; }        /* the M7 sent its trailer: no 2 s wait */
        if (t > g_q.t_data && t - g_q.t_data > 2000000000ULL) { err_str("ERROR: no stream data for 2 s\n"); rc = 5; break; }
        if (g_q.inflight == 0u) { err_str("ERROR: no URB left in flight\n"); rc = 6; break; }
        if (o->seconds && t - t0 >= (u64)o->seconds * 1000000000ULL) break;
        if (o->chunks && g_ds.records >= o->chunks) break;
    }

    /* teardown: cancel URBs, stop the M7 stream with another command, drain the pipe */
    for (u32 i = 0; i < nu; i++) if (g_q.busy[i]) sys_ioctl(fd, USBDEVFS_DISCARDURB, &g_urbs[i]);
    for (u32 k = 0; k < 50u && g_q.inflight; k++) {
        struct k_pollfd pfd = { fd, 4, 0 };
        struct timespec tmo = { 0, 20000000 };
        sc6(SYS_ppoll, (u64)&pfd, 1, (u64)&tmo, 0, 8, 0);
        u32 sl; u8 *b; s32 g, st;
        while (laned_reap_hook(g_q.ctx, &sl, &b, &g, &st) == 0) {
            if (sl < nu && g_q.busy[sl]) { g_q.busy[sl] = 0u; g_q.inflight--; }
            if (st == 0 && g > 0 && !g_ds.ended) dstr_trailer_scan(&g_ds, b, (u64)g);
        }
    }
    /* Any command ends CMD_IQ_STREAM_PH (stream/stream_ph.h). Drain for up to 2 s, scanning every transfer for the
     * reply; a stream that still runs after 2 s is reported (round 1 gave up after 64 reads, ~64 ms of records). */
    struct odji_req ping = { ODJI_MAGIC, CMD_PING, 0, 0, 0, 0 };
    u32 ponged = 0, drained = 0;
    u64 td0 = now_ns();
    if (bulk_xfer(fd, EP_OUT, &ping, sizeof(ping), 2000) == (s64)sizeof(ping)) {
        while (!ponged && now_ns() - td0 < 2000000000ULL) {
            s64 n = bulk_xfer(fd, EP_IN, g_iq_buf, 65536u, 300);
            if (n < 0) break;                                  /* 300 ms without data */
            drained++;
            if (!g_ds.ended) dstr_trailer_scan(&g_ds, g_iq_buf, (u64)n);   /* the trailer comes before the PING reply */
            s64 at = laned_find_pong(g_iq_buf, n);
            if (at >= 0) {
                ponged = 1u;
                u32 len = (u32)g_iq_buf[at + 12] | (u32)g_iq_buf[at + 13] << 8 | (u32)g_iq_buf[at + 14] << 16 |
                          (u32)g_iq_buf[at + 15] << 24;
                if (n - at == 16 && len > 0u && len <= 4096u) bulk_read_exact(fd, g_iq_buf + 16, len, 500);
            }
        }
    }
    u64 drain_ms = (now_ns() - td0) / 1000000ULL;
    if (!ponged) err_str(drained ? "WARN: no PING reply, data still arriving after the drain (M7 may still be streaming)\n"
                                 : "WARN: no PING reply after the stream\n");
    if (g_urb_mmap && !g_q.inflight) sc6(SYS_munmap, (u64)pool, (u64)nbuf * sz, 0, 0, 0, 0);
    if (g_ds.uv_async) laned_chroma_final();   /* issue #92 option 1: stop the worker, drain the last UV before shm goes */
    laned_status_final(o, t0);
    {
        char m[160], *mp = m;
        mp = buf_str(mp, "stream_end rc="); mp = buf_s64(mp, rc);
        mp = buf_str(mp, " ping="); mp = buf_u64(mp, ponged);
        mp = buf_str(mp, " drain_xfers="); mp = buf_u64(mp, drained);
        mp = buf_str(mp, " drain_ms="); mp = buf_u64(mp, drain_ms);
        mp = buf_str(mp, " left_inflight="); mp = buf_u64(mp, g_q.inflight); mp = buf_str(mp, "\n");
        out_str(m);
    }
    {
        char m[256], *mp = m;
        mp = buf_str(mp, "m7_trailer="); mp = buf_u64(mp, g_ds.ended);
        if (g_ds.end_stream_steps || g_ds.end_wall_ticks) {   /* lane B round 8: payload / (wall ticks x rate) */
            const uint64_t cv = dstr_covered_x1e4(&g_ds);
            mp = buf_str(mp, " covered_pct="); mp = buf_u64(mp, cv / 100u); mp = buf_str(mp, (cv % 100u) < 10u ? ".0" : ".");
            mp = buf_u64(mp, cv % 100u); mp = buf_str(mp, " safe_ticks="); mp = buf_u64(mp, g_ds.end_safe_ticks);
        }
        mp = buf_str(mp, " status=0x"); mp = buf_hex16(mp, g_ds.end_status >> 16); mp = buf_hex16(mp, g_ds.end_status & 0xffffu);
        mp = buf_str(mp, " reason="); mp = buf_str(mp, laned_end_name(&g_ds));
        mp = buf_str(mp, " records="); mp = buf_u64(mp, g_ds.end_records);
        mp = buf_str(mp, " gaps="); mp = buf_u64(mp, g_ds.end_gaps);
        mp = buf_str(mp, " overruns="); mp = buf_u64(mp, g_ds.end_overruns);
        mp = buf_str(mp, " send_retries="); mp = buf_u64(mp, g_ds.end_send_retries);
        mp = buf_str(mp, " lap_est="); mp = buf_u64(mp, g_ds.end_lap_est); mp = buf_str(mp, "\n");
        out_str(m);
        dstr_arm_line(m, &g_ds);                       /* round 6: "arm2: ..." only with lane B's ARM2 block */
        if (m[0]) out_str(m);
    }
    laned_pgm(o->pgm, shm);
    return rc;
}

/* ---- Main entry point ---- */
int c_main(int argc, char **argv)
{
    sys_mkdir(ODJI_DIR, 0777);
    load_saved_scan_results();

    int mode_scan_once = 0;
    int scan_all = 0;
    int mode_analog_test = 0;
    u32 test_freq = 5806u;
    u32 test_frames = 8u;
    const char *ppm_out = NULL;
    laned_opt_t lo;
    mset(&lo, 0, sizeof(lo));
    lo.loops = 1u; lo.read_bytes = 16384u; lo.ant = 0x0cu; lo.flags = PH_FLAG_SELECT;
    lo.urbs = 0u; lo.urb_bytes = 16384u; lo.prio = 50u; lo.cpus = 0x0cu; lo.fastclk = 1u; lo.drop_batch = 0u;
    lo.queue_kib = 64u; lo.latest_ms = 3u;   /* round 3; round-2 behaviour: urbs=8 latest_ms=0 drop_batch=3 */

    for (int i = 1; i < argc; i++) {
        if (streq(argv[i], "--scan-once")) {
            mode_scan_once = 1;
            if (i + 1 < argc && streq(argv[i + 1], "all")) { scan_all = 1; i++; }
            else if (i + 1 < argc && streq(argv[i + 1], "common")) { scan_all = 0; i++; }
        } else if (streq(argv[i], "--analog") && i + 1 < argc) {
            mode_analog_test = 1;
            test_freq = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--frames") && i + 1 < argc) {
            test_frames = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--ppm") && i + 1 < argc) {
            ppm_out = argv[++i];
        } else if (streq(argv[i], "--route") && i + 1 < argc) {
            odji_route_t r = odji_route_parse(argv[++i]);
            if (r < ODJI_ROUTE_COUNT) g_route = r;
        } else if (streq(argv[i], "--ant") && i + 1 < argc) {
            odji_ant_mode_t a = odji_ant_parse(argv[++i]);
            if (a < ODJI_ANT_COUNT) g_ant_mode = a;
        } else if (streq(argv[i], "--target") && i + 1 < argc) {
            const char *t = argv[++i];
            g_target_g3 = (t[0] == 'g' || t[0] == 'G') ? 1 : 0;
        } else if (streq(argv[i], "--legacy-demod")) {
            g_use_snap = 0;
        } else if (streq(argv[i], "--stream")) {
            lo.stream = 1u;
            while (i + 1 < argc && has_char(argv[i + 1], '=')) laned_kv(&lo, argv[++i]);
        } else if (streq(argv[i], "--replay") && i + 1 < argc) {
            lo.replay = argv[++i];
        } else if (streq(argv[i], "--realtime")) {
            lo.realtime = 1u;
        } else if (streq(argv[i], "--loop") && i + 1 < argc) {
            lo.loops = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--read-bytes") && i + 1 < argc) {
            lo.read_bytes = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--seconds") && i + 1 < argc) {
            lo.seconds = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--shm") && i + 1 < argc) {
            lo.shm = argv[++i];
        } else if (streq(argv[i], "--status") && i + 1 < argc) {
            lo.status = argv[++i];
        } else if (streq(argv[i], "--pgm") && i + 1 < argc) {
            lo.pgm = argv[++i];
        } else if (streq(argv[i], "--rt")) {
            lo.rt = 1u; lo.rt_set = 1u;
        } else if (streq(argv[i], "--no-rt")) {
            lo.rt = 0u; lo.rt_set = 1u;
        } else if (streq(argv[i], "--prio") && i + 1 < argc) {
            lo.prio = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--clock") && i + 1 < argc) {
            lo.fastclk = streq(argv[++i], "syscall") ? 0u : 1u;
        } else if (streq(argv[i], "--cpus") && i + 1 < argc) {
            lo.cpus = parse_hex(argv[++i]);
        } else if (streq(argv[i], "--allow-non-tmpfs")) {
            lo.allow_nontmpfs = 1u;
        } else if (streq(argv[i], "--drop-batch") && i + 1 < argc) {
            lo.drop_batch = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--latest-ms") && i + 1 < argc) {
            lo.latest_ms = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--dec7") && i + 1 < argc) {
            lo.dec7 = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--colour") && i + 1 < argc) {
            lo.colour = (u32)parse_dec(argv[++i]);
        } else if (streq(argv[i], "--chroma-async") && i + 1 < argc) {
            lo.chroma_async = (u32)parse_dec(argv[++i]);   /* 2026-12-15 issue #92 option 1: chroma on a second core */
        } else if (streq(argv[i], "--offwin-ms") && i + 1 < argc) {
            lo.offwin_ms = (u32)parse_dec(argv[++i]);
        } else if (argv[i][0] == '-' && argv[i][1] == '-' && i + 1 < argc && dstr_clean_kv(&lo.cl, argv[i] + 2, argv[i + 1])) {
            i++;                                     /* round 8: --clean N --drop10 N --hold N --hlp N --vlp N --score N */
        } else if (streq(argv[i], "--help") || streq(argv[i], "-h")) {
            out_str("Usage: s2_sdr_daemon [--daemon | --scan-once [common|all] | --analog <MHz> [--frames N] [--ppm file]]\n"
                    "       [--route host16|host8|ap8|raw] [--ant auto|ant2|ant3|rx0|rx1|mimo|div] [--target n3|g3]\n"
                    "       [--legacy-demod]   (default host16 decoder: snapshot sync-locked cvbs_snap)\n"
                    "       --stream [ant=0xc] [flags=select|none|mrc|testvec] [freq=MHz] [chunks=N] [urb_kib=16]\n"
                    "                [queue_kib=64 (urbs = queue / 2 KiB per completion) | urbs=N] [mmap=0|1]\n"
                    "                [latest_ms=3 (skip a record older than this when a newer one is in hand; 0 = off)]\n"
                    "                [drop_batch=0 (round-2 URB-count rule; urbs=8 latest_ms=0 drop_batch=3 = round 2)]\n"
                    "                [dec7=0 (decoder round-7 bits, decimal: 2 = VPAT; replay: --dec7 N)]\n"
                    "                [offwin_ms=100 (clock-model min window; replay: --offwin-ms N)]\n"
                    "                [colour=0|1 (NTSC chroma at 15.36 MS/s, no D2: UV into the rows shm extension;\n"
                    "                 status colour colour_rows; replay: --colour N)]\n"
                    "                [chroma_async=0|1 (issue #92 option 1: with colour=1 the per-pixel chroma runs on a\n"
                    "                 second-core worker thread off --cpus, UV published by it with per-row uv_seq;\n"
                    "                 replay: --chroma-async N; default 0 = the decoder does it inline, byte for byte)]\n"
                    "                [pretune=0 (MHz: SET_BW 4 + TUNE there first, an empty far channel, then the target)\n"
                    "                 pretune_ms=50 (settle after it); with pretune a \"pretune:\" line has the TUNE replies]\n"
                    "                [clean=0|1 (round-8 preset: dec7 |= 26 = VPAT FLY CLAMP, drop10=1 hold=2 hlp=1 vlp=1 score=1)]\n"
                    "                [drop10=0|1 hold=N (fields) hlp=0|1 vlp=0|1 score=0|1: each wins over the preset,\n"
                    "                 e.g. clean=1 drop10=0; replay: --clean N --drop10 N --hold N --hlp N --vlp N --score N]\n"
                    "                [fmask=0|1|2 (r12: learn the foreign ring window [0x5000,0x14000) from the record flags, feed the\n"
                    "                 decoder only the samples outside it; 2 = stop learning after 0.33 s; off by default;\n"
                    "                 status fw_ok fw_lo fw_span fw_rec fw_samples fw_resets; replay: --fmask N)]\n"
                    "       --replay file.ph [--realtime] [--loop N] [--read-bytes 16384]\n"
                    "       stream/replay: [--seconds N] [--shm path|none] [--status path] [--pgm out.pgm]\n"
                    "                      [--rt|--no-rt] [--prio 50] [--cpus 0xc] [--clock cntvct|syscall]\n"
                    "                      [--latest-ms N (replay --realtime: skip records later than N ms; 0 = off)]\n"
                    "                      [--drop-batch N (round-2 URB-count rule; 0 = off)] [--allow-non-tmpfs]\n"
                    "       rows shm default " SDR_ROWS_PATH " (--stream), /tmp/laneD_rows.shm (--replay); tmpfs only\n");
            return 0;
        }
    }
    if (lo.replay) { laned_defaults(&lo); return laned_replay(&lo); }

    cvbs_snap_init(&g_snap);
    resolve_ant();

    int fd = open_sparrow2_bulk10();
    if (fd < 0) {
        err_str("ERROR: Sparrow2 2ca3:1020 usb0bulk10 not available (run s2_ap_bringup.py first)\n");
        return 1;
    }

    struct odji_rsp rsp;
    u32 pinfo[8] = {0};
    if (s2_cmd(fd, CMD_PING, 0, 0, 0, 0, &rsp, pinfo, sizeof(pinfo), 3000) != 0) {
        err_str("ERROR: Sparrow2 AP hook ping failed\n");
        close_sparrow2_bulk10(fd);
        return 1;
    }

    u64 t_start = now_us();

    /* Lane D: continuous phase stream -> line decoder -> shared rows */
    if (lo.stream) {
        laned_defaults(&lo);
        int rc = laned_stream(fd, &lo);
        close_sparrow2_bulk10(fd);
        return rc;
    }

    /* Mode 1: One-shot live 5 GHz hardware channel scan + canvas snapshot */
    if (mode_scan_once) {
        u32 bb = 4, bc = 4; s32 bdb = -100;
        run_live_scan(fd, scan_all, &bb, &bc, &bdb);
        /* Tune to best channel and capture 1 live spectrum frame */
        u32 nf = mhz_to_nf(BAND_FREQ[bb][bc]);
        u32 tres[2] = {0};
        s2_cmd(fd, CMD_TUNE_5G, nf, 0, 0, 0, &rsp, tres, sizeof(tres), 3000);
        u32 hsync = 0;
        int cvbs_ok = 0;
        if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, 0x0003c000u, 0x0cu, 0xffffu,
                   &rsp, g_iq_buf, sizeof(g_iq_buf), 4000) == 0) {
            bdb = process_iq_frame(g_iq_buf, rsp.len, 1, -1, 0, &hsync, &cvbs_ok);
            g_last_hsync = hsync; g_last_cvbs = (u32)cvbs_ok;
        }
        render_canvas(1u, BAND_FREQ[bb][bc], BAND_NAMES[bb], bc + 1u, bdb, 0u, hsync, 1u, cvbs_ok);
        if (ppm_out) save_canvas_ppm(ppm_out);
        write_analog_status(bdb > -80 ? 1 : 0, bdb, 1u, (u32)((now_us() - t_start) / 1000000ULL));
        close_sparrow2_bulk10(fd);
        return 0;
    }

    /* Mode 2: Live analog RX test on a chosen frequency for N frames + optional PPM */
    if (mode_analog_test) {
        u32 nf = mhz_to_nf(test_freq);
        if (!nf) { err_str("ERROR: freq out of calibrated 5 GHz range\n"); close_sparrow2_bulk10(fd); return 2; }
        u32 rb = 0, tres[2] = {0};
        s2_cmd(fd, CMD_SET_BW, 4u, 0, 0, 0, &rsp, &rb, 4u, 3000);
        s2_cmd(fd, CMD_TUNE_5G, nf, 0, 0, 0, &rsp, tres, sizeof(tres), 3000);
        if (g_ant_mode == ODJI_ANT_AUTO) {
            u32 aw = 0u, ar = 0u;
            g_ant_auto_mask = ant_scan(fd, &aw, &ar);
            g_ant_auto_word = aw;
            resolve_ant();
        }
        int pair = odji_ant_is_pair(g_ant_mode) ? 1 : 0;
        int force = (g_ant_mode == ODJI_ANT_DIV) ? -1 : 0;
        s32 dbm = -105; u32 hsync = 0; int cvbs_ok = 0;
        for (u32 f = 1u; f <= test_frames; f++) {
            s32 f_dbm = -110;
            for (int tries = 0; tries < 3; tries++) {
                if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, ANALOG_IQ_BYTES, g_ant_mask, 0xffffu,
                           &rsp, g_iq_buf, sizeof(g_iq_buf), 4000) == 0) {
                    unroll_iq_buf(rsp.len, rsp.status);
                    f_dbm = process_iq_frame(g_iq_buf, rsp.len, pair, force, (g_ant_mode == ODJI_ANT_COMBINE), &hsync, &cvbs_ok);
                    if (f_dbm > -75) break;
                }
                sleep_ms(35);
            }
            if (f_dbm > dbm || f == 1u) dbm = f_dbm;
            g_last_hsync = hsync; g_last_cvbs = (u32)cvbs_ok;
            render_canvas(1u, test_freq, "A", 4u, dbm, (u32)g_ant_mode, hsync, f, cvbs_ok);
        }
        if (ppm_out) save_canvas_ppm(ppm_out);
        write_analog_status(dbm > -80 ? 1 : 0, dbm, test_frames, (u32)((now_us() - t_start) / 1000000ULL));
        char msg[160], *mp = msg;
        mp = buf_str(mp, "ANALOG RX OK freq="); mp = buf_u64(mp, test_freq);
        mp = buf_str(mp, "MHz nf=0x"); mp = buf_hex16(mp, nf);
        mp = buf_str(mp, " frames="); mp = buf_u64(mp, test_frames);
        mp = buf_str(mp, " sig="); mp = buf_s64(mp, dbm);
        mp = buf_str(mp, "dBm hsync="); mp = buf_u64(mp, g_demod.hsync_count);
        mp = buf_str(mp, " vsync="); mp = buf_u64(mp, g_demod.vsync_count);
        mp = buf_str(mp, " cvbs="); mp = buf_u64(mp, (u64)cvbs_ok);
        mp = buf_str(mp, "\n");
        out_str(msg);
        close_sparrow2_bulk10(fd);
        return 0;
    }

    /* Mode 3: Full continuous background daemon bridging menu.cmd + analog.cmd <-> Sparrow2 */
    out_str("s2_sdr_daemon online (Sparrow2 USB3 5GHz SDR <-> ODJI analog-menu)\n");
    int cur_mode = 0;      /* 0=digital, 1=analog */
    u32 cur_freq = 5806u;
    u32 cur_band = 4u;
    u32 cur_ch   = 5u;
    s32 cur_dbm  = -105;
    u32 frames   = 0u;
    u32 hsync    = 0u;
    u32 auto_tick = 0u;
    u32 status_tick = 0u;
    size_t cmd_pos = 0u;

    /* Initialize cmd_pos to current end of analog.cmd so stale commands aren't replayed */
    {
        static char tmpc[8192];
        s64 cfd = sys_open(PATH_ANALOG_CMD, O_RDONLY, 0);
        if (cfd >= 0) {
            s64 n = sys_read((int)cfd, tmpc, sizeof(tmpc));
            if (n > 0) cmd_pos = (size_t)n;
            sys_close((int)cfd);
        }
    }
    write_analog_status(0, cur_dbm, 0u, 0u);

    for (;;) {
        /* 1. Check /data/local/tmp/odji/menu.cmd (from native "ODJI" sidebar entry via mod_menu_inject) */
        {
            char mbuf[64];
            s64 mfd = sys_open(PATH_MENU_CMD, O_RDONLY, 0);
            if (mfd >= 0) {
                s64 mn = sys_read((int)mfd, mbuf, sizeof(mbuf) - 1);
                sys_close((int)mfd);
                sys_unlink(PATH_MENU_CMD);
                if (mn > 0) {
                    mbuf[mn] = 0;
                    if (starts_with(mbuf, "analog") || starts_with(mbuf, "open")) {
                        s64 tfd = sys_open(PATH_ANALOG_ON, O_WRONLY | O_CREAT | O_TRUNC, 0666);
                        if (tfd >= 0) sys_close((int)tfd);
                    } else if (starts_with(mbuf, "close")) {
                        sys_unlink(PATH_ANALOG_ON);
                    } else if (starts_with(mbuf, "status")) {
                        write_analog_status(cur_mode && cur_dbm > -80, cur_dbm, frames,
                                            (u32)((now_us() - t_start) / 1000000ULL));
                    }
                }
            }
        }

        /* 2. Check /data/local/tmp/odji/analog.cmd for new lines */
        {
            static char cbuf[16384];
            s64 cfd = sys_open(PATH_ANALOG_CMD, O_RDONLY, 0);
            if (cfd >= 0) {
                s64 cn = sys_read((int)cfd, cbuf, sizeof(cbuf) - 1);
                sys_close((int)cfd);
                if (cn > 0) {
                    cbuf[cn] = 0;
                    if ((size_t)cn < cmd_pos) cmd_pos = 0u; /* truncated */
                    char *line = cbuf + cmd_pos;
                    while (*line) {
                        char *nl = line;
                        while (*nl && *nl != '\n' && *nl != '\r') nl++;
                        char saved = *nl;
                        *nl = 0;
                        if (starts_with(line, "set-mode analog")) {
                            /* Parse "set-mode analog band X ch N freq FFFF" */
                            const char *fp = line;
                            while (*fp && !starts_with(fp, "freq ")) fp++;
                            if (starts_with(fp, "freq ")) cur_freq = (u32)parse_dec(fp + 5);
                            const char *bp = line;
                            while (*bp && !starts_with(bp, "band ")) bp++;
                            if (starts_with(bp, "band ")) {
                                for (u32 bi = 0; bi < 11u; bi++)
                                    if (BAND_NAMES[bi][0] == bp[5]) cur_band = bi;
                            }
                            const char *cp = line;
                            while (*cp && !starts_with(cp, "ch ")) cp++;
                            if (starts_with(cp, "ch ")) cur_ch = (u32)parse_dec(cp + 3);

                            u32 nf = mhz_to_nf(cur_freq);
                            if (nf) {
                                u32 rb = 0;
                                u32 tres[2] = {0};
                                s2_cmd(fd, CMD_SET_BW, 4u, 0, 0, 0, &rsp, &rb, 4u, 3000);
                                s2_cmd(fd, CMD_TUNE_5G, nf, 0, 0, 0, &rsp, tres, sizeof(tres), 3000);
                                cur_mode = 1;
                                mset(g_psd_peak, 0, sizeof(g_psd_peak));
                                g_demod_inited = 0;
                                resolve_ant();
                                if (g_ant_mode == ODJI_ANT_AUTO) {
                                    u32 aw = 0u, ar = 0u;
                                    g_ant_auto_mask = ant_scan(fd, &aw, &ar);
                                    g_ant_auto_word = aw;
                                    resolve_ant();
                                }
                            }
                        } else if (starts_with(line, "set-mode digital")) {
                            cur_mode = 0;
                            g_demod_inited = 0;
                            restore_digital_mode(fd);
                            render_canvas(0u, cur_freq, BAND_NAMES[cur_band], cur_ch, -110, (u32)g_ant_mode, 0u, ++frames, 0);
                        } else if (starts_with(line, "search ")) {
                            int do_all = starts_with(line + 7, "all");
                            u32 bb = cur_band, bc = cur_ch > 0 ? cur_ch - 1u : 0u;
                            run_live_scan(fd, do_all, &bb, &bc, &cur_dbm);
                            cur_band = bb; cur_ch = bc + 1u; cur_freq = BAND_FREQ[bb][bc];
                            u32 nf = mhz_to_nf(cur_freq);
                            if (nf) {
                                u32 tres[2] = {0};
                                s2_cmd(fd, CMD_TUNE_5G, nf, 0, 0, 0, &rsp, tres, sizeof(tres), 3000);
                            }
                            if (g_ant_mode == ODJI_ANT_AUTO && cur_mode == 1) {
                                u32 aw = 0u, ar = 0u;
                                g_ant_auto_mask = ant_scan(fd, &aw, &ar);
                                g_ant_auto_word = aw;
                                resolve_ant();
                            }
                            render_canvas(cur_mode ? 1u : 2u, cur_freq, BAND_NAMES[cur_band], cur_ch,
                                          cur_dbm, (u32)g_ant_mode, hsync, ++frames, 0);
                        } else if (starts_with(line, "set-antenna ")) {
                            odji_ant_mode_t am = odji_ant_parse(line + 12);
                            if (am < ODJI_ANT_COUNT) {
                                g_ant_mode = am;
                                g_demod_inited = 0;
                                resolve_ant();
                                if (am == ODJI_ANT_AUTO && cur_mode == 1) {
                                    u32 aw = 0u, ar = 0u;
                                    g_ant_auto_mask = ant_scan(fd, &aw, &ar);
                                    g_ant_auto_word = aw;
                                    resolve_ant();
                                }
                                render_canvas(cur_mode ? 1u : 2u, cur_freq, BAND_NAMES[cur_band], cur_ch,
                                              cur_dbm, (u32)g_ant_mode, hsync, ++frames, 0);
                                write_analog_status(cur_mode && cur_dbm > -80, cur_dbm, frames,
                                                    (u32)((now_us() - t_start) / 1000000ULL));
                            }
                        } else if (starts_with(line, "set-route ")) {
                            odji_route_t rr = odji_route_parse(line + 10);
                            if (rr < ODJI_ROUTE_COUNT) {
                                g_route = rr;
                                g_demod_inited = 0;
                                write_analog_status(cur_mode && cur_dbm > -80, cur_dbm, frames,
                                                    (u32)((now_us() - t_start) / 1000000ULL));
                            }
                        } else if (starts_with(line, "ant-scan")) {
                            u32 aw = 0u, ar = 0u;
                            g_ant_auto_mask = ant_scan(fd, &aw, &ar);
                            g_ant_auto_word = aw;
                            resolve_ant();
                            cur_dbm = phase_rms_to_dbm(ar);
                            render_canvas(cur_mode ? 1u : 2u, cur_freq, BAND_NAMES[cur_band], cur_ch,
                                          cur_dbm, (u32)g_ant_mode, hsync, ++frames, 0);
                            write_analog_status(cur_dbm > -80 ? 1 : 0, cur_dbm, frames,
                                                (u32)((now_us() - t_start) / 1000000ULL));
                        } else if (starts_with(line, "capture")) {
                            if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, 0x000f0000u, 0x0cu, 0xffffu,
                                       &rsp, g_iq_buf, sizeof(g_iq_buf), 5000) == 0) {
                                char cpath[96], *cp = cpath;
                                cp = buf_str(cp, ODJI_DIR "/capture_");
                                cp = buf_u64(cp, cur_freq);
                                cp = buf_str(cp, "MHz.iq");
                                write_file_atomic(ODJI_DIR "/capture.tmp", cpath, g_iq_buf, rsp.len);
                            }
                        }
                        if (!saved) break;
                        line = nl + 1;
                        while (*line == '\n' || *line == '\r') line++;
                    }
                    cmd_pos = (size_t)cn;
                }
            }
        }

        /* 3. If in ANALOG mode, run the selected route + antenna mode. */
        if (cur_mode == 1) {
            int ok = 0, cvbs_ok = 0;
            if (g_route == ODJI_ROUTE_HOST_I16) {
                int pair  = odji_ant_is_pair(g_ant_mode) ? 1 : 0;
                int force = (g_ant_mode == ODJI_ANT_DIV) ? -1 : 0;
                int comb  = (g_ant_mode == ODJI_ANT_COMBINE) ? 1 : 0;
                int mrc   = g_use_snap && (g_ant_mode == ODJI_ANT_AUTO || g_ant_mode == ODJI_ANT_COMBINE);
                u32 cap_mask = mrc ? ODJI_SNAP_MRC_MASK : g_ant_mask;
                if (mrc) { pair = 1; force = 0; comb = 0; }
                if (g_use_snap && g_snap_need_bw) {
                    u32 rb = 0u;
                    s2_cmd(fd, CMD_SET_BW, 4u, 0, 0, 0, &rsp, &rb, 4u, 3000);
                    g_snap_need_bw = 0u;
                }
                u64 t_loop = now_us();
                if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, ANALOG_IQ_BYTES, cap_mask, 0xffffu,
                           &rsp, g_iq_buf, sizeof(g_iq_buf), 3000) == 0) {
                    unroll_iq_buf(rsp.len, rsp.status);
                    cur_dbm = process_iq_frame(g_iq_buf, rsp.len, pair, force, comb, &hsync, &cvbs_ok);
                    if (g_use_snap) {
                        snap_process(g_iq_buf, rsp.len, pair, force, comb, mrc, &hsync, &cvbs_ok);
                    }
                    ok = 1;
                }
                g_snap_loop_ms = (u32)((now_us() - t_loop) / 1000ULL);
            } else if (g_route == ODJI_ROUTE_HOST_I16_RAW) {
                int pair  = odji_ant_is_pair(g_ant_mode) ? 1 : 0;
                int force = (g_ant_mode == ODJI_ANT_DIV) ? -1 : 0;
                if (s2_cmd(fd, CMD_IQ_STREAM_RAW, ANALOG_IQ_BYTES, g_ant_mask, 0u, 1u,
                           &rsp, g_iq_buf, sizeof(g_iq_buf), 6000) == 0) {
                    cur_dbm = process_iq_frame(g_iq_buf, rsp.len, pair, force,
                                               (g_ant_mode == ODJI_ANT_COMBINE), &hsync, &cvbs_ok);
                    ok = 1;
                }
            } else if (g_route == ODJI_ROUTE_HOST_I8) {
                u32 word = g_ant_word;
                if (g_ant_mode == ODJI_ANT_DIV || g_ant_mode == ODJI_ANT_COMBINE) {
                    if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, 0x0003c000u, g_ant_mask, 0xffffu,
                               &rsp, g_iq_buf, sizeof(g_iq_buf), 3000) == 0) {
                        uint64_t p0 = 0, p1 = 0;
                        word = (u32)odji_div_choose((const int16_t *)g_iq_buf, rsp.len / 8u, &p0, &p1);
                    }
                }
                u32 ant_sel = (g_ant_mask & 0xffu) | ((word & 1u) << 8);
                if (s2_cmd(fd, CMD_IQ_STREAM_I8, ant_sel, 2u, ANALOG_IQ_BYTES, 0u,
                           &rsp, g_iq_buf, sizeof(g_iq_buf), 6000) == 0) {
                    cur_dbm = process_i8_frame(g_iq_buf, rsp.len, &hsync, &cvbs_ok);
                    ok = 1;
                }
            } else if (g_route == ODJI_ROUTE_AP_S8) {
                u32 word = g_ant_word;
                if (g_ant_mode == ODJI_ANT_DIV || g_ant_mode == ODJI_ANT_COMBINE) {
                    if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, 0x0003c000u, g_ant_mask, 0xffffu,
                               &rsp, g_iq_buf, sizeof(g_iq_buf), 3000) == 0) {
                        uint64_t p0 = 0, p1 = 0;
                        word = (u32)odji_div_choose((const int16_t *)g_iq_buf, rsp.len / 8u, &p0, &p1);
                    }
                }
                u32 flags = (word & 1u); /* bit8=0 -> post-filter */
                if (s2_cmd(fd, CMD_IQ_DEMOD_S8, 0x00040000u, g_ant_mask, 4u, flags,
                           &rsp, g_iq_buf, sizeof(g_iq_buf), 4000) == 0) {
                    cur_dbm = process_phase_frame(g_iq_buf, rsp.len, &hsync, &cvbs_ok);
                    ok = 1;
                }
            } else { /* ODJI_ROUTE_RAW: capture only, no live demod */
                if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, 0x000f0000u, g_ant_mask, 0xffffu,
                           &rsp, g_iq_buf, sizeof(g_iq_buf), 5000) == 0) {
                    char cpath[96], *cp = cpath;
                    cp = buf_str(cp, ODJI_DIR "/capture_");
                    cp = buf_u64(cp, cur_freq);
                    cp = buf_str(cp, "MHz.iq");
                    write_file_atomic(ODJI_DIR "/capture.tmp", cpath, g_iq_buf, rsp.len);
                    cur_dbm = phase_rms_to_dbm(chain_rms_x10(g_iq_buf, rsp.len, g_ant_word));
                    hsync = 0;
                    cvbs_ok = 0;
                    ok = 1;
                }
            }
            if (ok) {
                if (cur_dbm > -75 || cvbs_ok) {
                    frames++;
                    render_canvas(1u, cur_freq, BAND_NAMES[cur_band], cur_ch, cur_dbm,
                                  (u32)g_ant_mode, hsync, frames, cvbs_ok);
                }
            } else {
                /* Reopen USB handle cleanly if Sparrow2 re-enumerated */
                close_sparrow2_bulk10(fd);
                sleep_ms(250);
                fd = open_sparrow2_bulk10();
            }
            g_last_hsync = hsync;
            g_last_cvbs = (u32)cvbs_ok;
            /* Status must reflect route/antenna even when the channel is quiet. */
            if ((++status_tick & 3u) == 0u) {
                write_analog_status(cur_mode && cur_dbm > -80, cur_dbm, frames,
                                    (u32)((now_us() - t_start) / 1000000ULL));
            }
            /* AUTO antenna: re-probe periodically so a fading chain is abandoned. */
            if (g_ant_mode == ODJI_ANT_AUTO && !(g_use_snap && g_route == ODJI_ROUTE_HOST_I16) &&
                (++auto_tick % 90u) == 0u) {
                u32 aw = 0u, ar = 0u;
                g_ant_auto_mask = ant_scan(fd, &aw, &ar);
                g_ant_auto_word = aw;
                resolve_ant();
            }
            /* host16 + snapshot decoder is paced by the USB transfer: no extra sleep (latency). */
            if (!(g_use_snap && g_route == ODJI_ROUTE_HOST_I16)) sleep_ms(30);
        } else {
            /* Digital mode: lightweight idle poll + periodic status heartbeat */
            static u32 idle_ticks;
            if ((++idle_ticks % 20u) == 0u) {
                write_analog_status(0, -110, frames, (u32)((now_us() - t_start) / 1000000ULL));
            }
            sleep_ms(50);
        }
    }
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
