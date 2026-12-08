/* SPDX-License-Identifier: AGPL-3.0-or-later
 * lat_stamp.h - per-stage latency stamps for s2_sdr_daemon (freestanding, aarch64, no libc).
 *
 * Clock: the ARMv8 generic timer virtual counter CNTVCT_EL0 (Linux enables EL0 access for the
 * vDSO), read in ~10 ns without a syscall. CLOCK_MONOTONIC, printk/dmesg time and this counter all
 * tick from the same hardware timer, so they differ only by constant offsets, which
 * lat_sync_kmsg() measures by writing markers into /dev/kmsg (the printk record of each marker
 * carries the kernel's own timestamp; the marker text carries ours).
 *
 * Use (self-contained header; it carries its own syscall wrapper):
 *   LAT_MARK(LAT_REQ_OUT, seq, 0);       before s2_cmd()            (s2_sdr_daemon.c:1679)
 *   LAT_MARK(LAT_RSP_HDR, seq, rsp.status) after header IN          (s2_sdr_daemon.c:396)
 *   LAT_MARK(LAT_USB_DONE, seq, rsp.len)   after payload IN         (s2_sdr_daemon.c:399)
 *   LAT_MARK(LAT_LEGACY_DONE, seq, 0)      after process_iq_frame   (s2_sdr_daemon.c:1684)
 *   LAT_MARK(LAT_DECODE_DONE, seq, lines)  after snap_process       (s2_sdr_daemon.c:1686)
 *   LAT_MARK(LAT_RENAME_DONE, seq, 0)      after sys_rename         (s2_sdr_daemon.c:431)
 *   LAT_MARK(LAT_FLASH_SET, n, level)      loop test: canvas toggled
 *   LAT_MARK(LAT_FLASH_SEEN, n, row)       loop test: toggle seen in decoded rows
 *   lat_sync_kmsg();  at start and every ~10 s (8 markers, ~50 us)
 *   lat_dump("/data/local/tmp/odji/lat.bin");  on command or on exit (never inside the hot loop)
 * Record: 16 bytes {u64 cnt; u32 stage<<24 | seq&0xffffff; u32 arg}.
 */
#ifndef ODJI_LAT_STAMP_H
#define ODJI_LAT_STAMP_H
#include <stdint.h>

enum {
    LAT_REQ_OUT = 1, LAT_RSP_HDR, LAT_USB_DONE, LAT_LEGACY_DONE, LAT_DECODE_DONE,
    LAT_RENAME_DONE, LAT_FLASH_SET, LAT_FLASH_SEEN, LAT_SYNC, LAT_USER = 32
};

typedef struct { uint64_t cnt; uint32_t stage_seq; uint32_t arg; } lat_rec_t; /* stage:8 | seq:24 */

#ifndef LAT_N
#define LAT_N 65536u            /* 1 MiB of records; ~10 min at 100 records/s */
#endif
static lat_rec_t g_lat[LAT_N];
static uint32_t  g_lat_n;

static inline uint64_t lat_cnt(void)
{
    uint64_t v;
    __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(v) :: "memory");
    return v;
}

static inline uint64_t lat_hz(void)
{
    uint64_t v;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(v));
    return v;
}

#define LAT_MARK(st_, sq_, ar_) do { \
        uint32_t i_ = g_lat_n++ & (LAT_N - 1u); \
        g_lat[i_].cnt = lat_cnt(); \
        g_lat[i_].stage_seq = ((uint32_t)(st_) << 24) | ((uint32_t)(sq_) & 0xffffffu); \
        g_lat[i_].arg = (uint32_t)(ar_); \
    } while (0)

/* --- minimal syscalls (own names so they do not clash with the daemon's) --- */
static inline long lat_sc(long nr, long a0, long a1, long a2, long a3)
{
    register long x8 __asm__("x8") = nr;
    register long x0 __asm__("x0") = a0;
    register long x1 __asm__("x1") = a1;
    register long x2 __asm__("x2") = a2;
    register long x3 __asm__("x3") = a3;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory");
    return x0;
}
#define LAT_NR_OPENAT 56
#define LAT_NR_CLOSE 57
#define LAT_NR_WRITE 64
#define LAT_NR_CLOCK_GETTIME 113

static char *lat_u64(char *p, uint64_t v)
{
    char t[24]; int n = 0;
    do { t[n++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    while (n) *p++ = t[--n];
    return p;
}

/* Writes 8 markers "ODJI-LAT sync cnt=<cnt> mono_ns=<ns> hz=<hz>" into /dev/kmsg.
 * Offline: printk_ts_us(marker) - cnt/hz gives the printk offset; mono_ns - cnt/hz gives the
 * CLOCK_MONOTONIC offset. Take the minimum over the 8 markers (write latency is one-sided). */
static void lat_sync_kmsg(void)
{
    long fd = lat_sc(LAT_NR_OPENAT, -100, (long)"/dev/kmsg", 01 /*O_WRONLY*/, 0);
    if (fd < 0) return;
    for (int k = 0; k < 8; k++) {
        struct { long s, ns; } ts;
        uint64_t c0 = lat_cnt();
        lat_sc(LAT_NR_CLOCK_GETTIME, 1 /*CLOCK_MONOTONIC*/, (long)&ts, 0, 0);
        char b[128], *p = b;
        const char *h = "<6>ODJI-LAT sync cnt=";
        while (*h) *p++ = *h++;
        p = lat_u64(p, c0);
        h = " mono_ns="; while (*h) *p++ = *h++;
        p = lat_u64(p, (uint64_t)ts.s * 1000000000ull + (uint64_t)ts.ns);
        h = " hz="; while (*h) *p++ = *h++;
        p = lat_u64(p, lat_hz());
        *p++ = '\n';
        lat_sc(LAT_NR_WRITE, fd, (long)b, (long)(p - b), 0);
        LAT_MARK(LAT_SYNC, k, 0);
    }
    lat_sc(LAT_NR_CLOSE, fd, 0, 0, 0);
}

/* Dump: 16-byte header {"ODJILAT1", u32 n, u32 hz} then n records (oldest first). */
static void lat_dump(const char *path)
{
    long fd = lat_sc(LAT_NR_OPENAT, -100, (long)path, 01 | 0100 | 01000 /*WRONLY|CREAT|TRUNC*/, 0644);
    if (fd < 0) return;
    uint32_t n = g_lat_n < LAT_N ? g_lat_n : LAT_N;
    uint32_t first = g_lat_n < LAT_N ? 0u : (g_lat_n & (LAT_N - 1u));
    struct { char m[8]; uint32_t n, hz; } hdr = { {'O','D','J','I','L','A','T','1'}, n, (uint32_t)lat_hz() };
    lat_sc(LAT_NR_WRITE, fd, (long)&hdr, sizeof(hdr), 0);
    if (first) {
        lat_sc(LAT_NR_WRITE, fd, (long)&g_lat[first], (long)((LAT_N - first) * sizeof(lat_rec_t)), 0);
        lat_sc(LAT_NR_WRITE, fd, (long)&g_lat[0], (long)(first * sizeof(lat_rec_t)), 0);
    } else {
        lat_sc(LAT_NR_WRITE, fd, (long)&g_lat[0], (long)(n * sizeof(lat_rec_t)), 0);
    }
    lat_sc(LAT_NR_CLOSE, fd, 0, 0, 0);
}

#endif /* ODJI_LAT_STAMP_H */
