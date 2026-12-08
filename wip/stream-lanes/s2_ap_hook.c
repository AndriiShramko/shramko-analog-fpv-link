/*
 * s2_ap_hook.c — Volatile Sparrow2 AP Cortex-M7 SDR hook for DJI Goggles N3 (fw 01.00.0900).
 *
 * Installed strictly in volatile AP ITCM at 0x00051000 (MPU R0 RX) by patching 1 word
 * in AP's do_system_init table (0x00000890: omc_init 0x00028781 -> 0x00051001).
 * Writable .bss lives at 0x61180000 (former LK SRAM, already RW in stock AP MPU R4).
 *
 * Programs unused MPU region R12 to map 0x73000000..0x733fffff (4 MiB SHARERAM/HARQRAM)
 * full RW so AP can directly read the 0x731d8000 Hardware I/Q DMA buffer and 0x731b6850 shminfo.
 *
 * Incorporates adv25 static verification findings F1-F6:
 *  - F1: reads live dump engine base pointer from L1C DTCM *(0x71201ddc) (fallback 0x50020000)
 *  - F2/F3: uses verified stock clock/reset sequence (base+0x34=1, 0x4000504c..0xb4=0x40060)
 *           and stock Mode A default cfg=0x00130001 (bit8=0)
 *  - F4: bounds CMD_BENCH_TX reads strictly within 0x1e8000 (no OOB past I/Q buffer)
 *  - F5: opens usb0bulk10 cleanly with stock pool settings (zero unverified struct pokes)
 *  - F6: receive-only write guard blocks TXDFE (0x52080000..0x5209ffff) and CP/TX release regs
 *  - F7: on-AP FM-S8 discriminator (CMD_IQ_DEMOD_S8) streams phase bytes; 127 codes == pi rad
 *  - F8 (lane B, 2026-12-08, SPDX AGPL-3.0-or-later for the new code): CMD_IQ_STREAM_PH (16, stream/stream_ph.h)
 *    continuous [ph_hdr_t][int8 phase] records from a worker task, stopped by any new command, a dead pipe or a
 *    stalled producer; CMD_AP_BENCH (17, G1) and CMD_AP_PROBE (18, read-only hash probe for the G2 ring check),
 *    stream/ap_bench.h. Kernel: stream/ap_ph_kernel.h (LDM-staged fm_mrc_lut.h fmk_one_block).
 */

#include <stdint.h>
#include <stddef.h>
#include "fm_s8_ap.h"
#include "stream/stream_ph.h"
#include "stream/ap_bench.h"
#define APK_USE_LDM 1
#include "stream/ap_ph_kernel.h"

typedef int      (*omc_init_fn)(void);
typedef void     (*ap_log_fn)(int level, const char *fmt, ...);
typedef int      (*kal_task_create_fn)(void **handle, const void *attr);
typedef void     (*vtask_delay_fn)(uint32_t ticks);
typedef uint32_t (*xtask_tick_fn)(void);
typedef void    *(*dev_find_name_fn)(const char *name);
typedef void    *(*dev_open_id_fn)(uint32_t dev_id, uint16_t flags);
typedef int      (*dev_read_fn)(void *dev, uint32_t off, void *buf, uint32_t len);
typedef int      (*dev_write_fn)(void *dev, uint32_t off, const void *buf, uint32_t len);

#ifdef TARGET_G3_1400
/* ---- Verified G3 (e3t_zv902, fw 01.00.1400) AP Thumb-2 symbols (bit0 = 1) ---- */
#define STOCK_OMC_INIT   ((omc_init_fn)0x0000a625u)
#define AP_LOG           ((ap_log_fn)0x00006409u)
#define KAL_TASK_CREATE  ((kal_task_create_fn)0x0001e3d1u)
#define VTASK_DELAY      ((vtask_delay_fn)0x00031809u)
#define XTASK_GET_TICK   ((xtask_tick_fn)0x000350edu)
#define DEV_FIND_NAME    ((dev_find_name_fn)0x0000e311u)
#define DEV_OPEN_ID      ((dev_open_id_fn)0x0000e36du)
#define DEV_READ         ((dev_read_fn)0x0000e399u)
#define DEV_WRITE        ((dev_write_fn)0x0000e425u)
#else
/* ---- Verified N3 01.00.0900 AP Thumb-2 symbols (bit0 = 1) ---- */
#define STOCK_OMC_INIT   ((omc_init_fn)0x00028781u)
#define AP_LOG           ((ap_log_fn)0x0000587du)
#define KAL_TASK_CREATE  ((kal_task_create_fn)0x00023391u)
#define VTASK_DELAY      ((vtask_delay_fn)0x0003a7d9u)
#define XTASK_GET_TICK   ((xtask_tick_fn)0x0003f6e9u)
#define DEV_FIND_NAME    ((dev_find_name_fn)0x0000e4cdu)
#define DEV_OPEN_ID      ((dev_open_id_fn)0x0000e529u)
#define DEV_READ         ((dev_read_fn)0x0000e555u)
#define DEV_WRITE        ((dev_write_fn)0x0000e5e1u)
#endif

#define REG32(addr) (*(volatile uint32_t *)(uintptr_t)(addr))

/* Cortex-M7 MPU registers */
#define MPU_RNR   0xe000ed98u
#define MPU_RBAR  0xe000ed9cu
#define MPU_RASR  0xe000eda0u

#ifdef TARGET_G3_1400
/* Live L1C dump base pointer (AP view of L1C DTCM 0x20002780), RXDFE_DUMP_CTRL & I/Q DMA buffer */
#define L1C_DUMP_BASE_PTR  0x71202780u
#define L1C_RXDFE_DUMP_CTL 0x71203634u
#else
/* Live L1C dump base pointer (AP view of L1C DTCM 0x20001ddc), RXDFE_DUMP_CTRL & I/Q DMA buffer */
#define L1C_DUMP_BASE_PTR  0x71201ddcu
#define L1C_RXDFE_DUMP_CTL 0x71202e64u
#endif
#define IQ_DUMP_FALLBACK   0x50020000u
#define IQ_DUMP_DST        0x731d8000u
#define IQ_DUMP_MAX        0x001e8000u  /* ~1.95 MiB (verified via shminfo @ 0x731b6850) */

/* Binary USB 3.0 protocol */
#define ODJI_MAGIC        0x494a444fu  /* "ODJI" little-endian */
#define CMD_PING          1u
#define CMD_R32           2u
#define CMD_W32           3u
#define CMD_READ_MEM      4u
#define CMD_IQ_CAPTURE    5u
#define CMD_BENCH_TX      6u
#define CMD_IQ_ARM_ONLY   7u
#define CMD_W32_BATCH     8u
#define CMD_TUNE_5G       9u
#define CMD_SET_BW        10u
#define CMD_SCAN_CH       11u
#define CMD_IQ_STREAM_I8     12u
#define CMD_IQ_STREAM_RAW    13u  /* a0=bytes, a1=ant_mask(4/8/0xc), a2=bw(0=keep,3=7.68M,4=15.36M), a3=tap(0/1=post,2=adc) */
#define CMD_RESTORE_DIGITAL  14u
#define CMD_IQ_DEMOD_S8      15u  /* a0=bytes, a1=ant_mask, a2=bw(0=keep), a3=word|tap<<8 */

#ifdef TARGET_G3_1400
#define G3_SCAN_SLOT0_A      0x71286ab0u  /* bw0 << 16 | nf0 (stock 0x00040a00) */
#define G3_SCAN_SLOT1_A      0x71286ab8u  /* nf1 << 16 | flag (stock 0x08560001) */
#define G3_SCAN_SLOT1_BW     0x71286abcu  /* bw1 (stock 0x00000005) */
#define G3_SCAN_SLOT0_B      0x71286ac4u  /* bw0 << 16 | nf0 mirror (stock 0x00040a00) */
#define G3_SCAN_SLOT1_B      0x71286ac8u  /* bw1 << 16 | nf1 mirror (stock 0x00050856) */
#define L1C_SCAN_BW          G3_SCAN_SLOT0_A
#define L1C_RF_CUR_NF        0x71248f7cu  /* cur_bw << 16 | cur_nf */
#else
#define L1C_SCAN_BW          0x7125331cu
#define L1C_SCAN_SLOT0       0x71253324u
#define L1C_SCAN_SLOT1       0x71253328u
#define L1C_RF_CUR_NF        0x71238dacu
#endif

struct __attribute__((packed)) odji_req {
    uint32_t magic;
    uint32_t cmd;
    uint32_t a0;
    uint32_t a1;
    uint32_t a2;
    uint32_t a3;
};

struct __attribute__((packed)) odji_rsp {
    uint32_t magic;
    uint32_t cmd;
    uint32_t status;
    uint32_t len;
};

/* kal_task_attr_t (40 bytes, verified at 0x00048790 & kal_task_create 0x23390) */
struct kal_task_attr {
    const char *name;
    void       *stack_buf;
    uint32_t    stack_size;
    uint32_t    priority;
    uint32_t    flags;
    void      (*entry)(void *);
    void       *arg;
    uint32_t    rsv[3];
};

static void    *g_task_handle;
static uint32_t g_mmio_buf[512];   /* 2 KiB scratch for safe 32-bit MMIO reads */
static uint8_t  g_rx_buf[2048];
static uint8_t  g_stream_buf[65536]; /* 64 KiB TX packing buffer in former LK SRAM 0x61180000 */

static int usb_send_all(void *dev, const uint8_t *src, uint32_t len);

/* Map 0x73000000..0x733fffff (4 MiB SHARERAM/HARQRAM) RW via unused MPU region R12 */
static void map_shareram_mpu_r12(void)
{
    REG32(MPU_RNR)  = 12u;
    REG32(MPU_RBAR) = 0x73000000u | 0x10u | 12u;
    /* XN=1 (bit28), AP=3 full RW (bits26:24), TEX=0 C=0 B=0 S=0, SIZE=21 (4 MiB -> 0x2a), EN=1 */
    REG32(MPU_RASR) = 0x1308002bu;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");
}

/* Receive-only address write guard (adv25 F6): forbid TXDFE and CP/TX reset/release regs */
static int is_write_forbidden(uint32_t addr)
{
    if (addr >= 0x52080000u && addr < 0x520a0000u) return 1; /* TXDFETOP/TXDFE/TXSRP/TXBRP */
    if (addr >= 0x50013150u && addr < 0x50013160u) return 1; /* CP/TX core release regs */
    return 0;
}

static uint32_t get_live_dump_base(void)
{
    uint32_t base = REG32(L1C_DUMP_BASE_PTR);
    if (base < 0x50000000u || base > 0x53000000u || (base & 0xfffu) != 0u) {
        base = IQ_DUMP_FALLBACK;
    }
    return base;
}

/* Receive-only 5 GHz NF band validator (5.13-5.249 GHz & expanded Band 4: 5.4705-5.9695 GHz) */
static int is_valid_n3_5g_nf(uint32_t nf)
{
    if (nf >= 0x0810u && nf <= 0x0887u) return 1; /* 5130.0 .. 5249.0 MHz */
    if (nf >= 0x08ecu && nf <= 0x0adfu) return 1; /* 5470.5 .. 5969.5 MHz (all 48 analog FPV ch) */
    return 0;
}

static uint32_t set_bw_code(uint32_t bw)
{
#ifdef TARGET_G3_1400
    uint32_t w_ab0 = (REG32(G3_SCAN_SLOT0_A) & 0x0000ffffu) | (bw << 16);
    uint32_t w_ac4 = (REG32(G3_SCAN_SLOT0_B) & 0x0000ffffu) | (bw << 16);
    uint32_t w_ac8 = (REG32(G3_SCAN_SLOT1_B) & 0x0000ffffu) | (bw << 16);
    REG32(G3_SCAN_SLOT0_A)  = w_ab0;
    REG32(G3_SCAN_SLOT1_BW) = bw;
    REG32(G3_SCAN_SLOT0_B)  = w_ac4;
    REG32(G3_SCAN_SLOT1_B)  = w_ac8;
#else
    uint32_t cur = REG32(L1C_SCAN_BW);
    REG32(L1C_SCAN_BW) = (cur & 0x0000ffffu) | (bw << 16);
#endif
    __asm__ volatile("dsb sy\n\t" ::: "memory");
    return REG32(L1C_SCAN_BW);
}

static void restore_digital_stock(void)
{
#ifdef TARGET_G3_1400
    REG32(G3_SCAN_SLOT0_A)  = 0x00040a00u;
    REG32(G3_SCAN_SLOT1_A)  = 0x08560001u;
    REG32(G3_SCAN_SLOT1_BW) = 0x00000005u;
    REG32(G3_SCAN_SLOT0_B)  = 0x00040a00u;
    REG32(G3_SCAN_SLOT1_B)  = 0x00050856u;
#else
    set_bw_code(5u);
    REG32(L1C_SCAN_SLOT0) = 0x0a000200u;
    REG32(L1C_SCAN_SLOT1) = 0x00010856u;
#endif
    __asm__ volatile("dsb sy\n\t" ::: "memory");
}

static uint32_t tune_5g_sync(uint32_t nf, uint32_t *out_ms)
{
#ifdef TARGET_G3_1400
    uint32_t bw0 = REG32(G3_SCAN_SLOT0_A) & 0xffff0000u;
    uint32_t bw1 = REG32(G3_SCAN_SLOT1_B) & 0xffff0000u;
    uint32_t flg = REG32(G3_SCAN_SLOT1_A) & 0x0000ffffu;
    REG32(G3_SCAN_SLOT0_A) = bw0 | nf;
    REG32(G3_SCAN_SLOT1_A) = flg | (nf << 16);
    REG32(G3_SCAN_SLOT0_B) = bw0 | nf;
    REG32(G3_SCAN_SLOT1_B) = bw1 | nf;
#else
    uint32_t w0 = (REG32(L1C_SCAN_SLOT0) & 0x0000ffffu) | (nf << 16);
    uint32_t w1 = (REG32(L1C_SCAN_SLOT1) & 0xffff0000u) | nf;
    REG32(L1C_SCAN_SLOT0) = w0;
    REG32(L1C_SCAN_SLOT1) = w1;
#endif
    __asm__ volatile("dsb sy\n\t" ::: "memory");
    uint32_t cur = 0u;
    uint32_t ms = 0u;
    for (; ms < 800u; ms++) {
#ifdef TARGET_G3_1400
        cur = REG32(L1C_RF_CUR_NF) & 0xffffu;
#else
        cur = (REG32(L1C_RF_CUR_NF) >> 16) & 0xffffu;
#endif
        if (cur == nf) break;
        VTASK_DELAY(1);
    }
    if (cur == nf && ms > 0u) {
        VTASK_DELAY(35); /* RFIC PLL/AGC stays muted ~15-30 ms after CUR_NF updates */
    }
    if (out_ms) *out_ms = ms;
    return cur;
}

/* Fast 32-bit integer sqrt (no libgcc 64-bit helpers needed in -nostdlib Cortex-M7) */
static uint32_t isqrt32(uint32_t x)
{
    uint32_t r = 0u;
    uint32_t bit = 1u << 30;
    while (bit > x) bit >>= 2;
    while (bit != 0u) {
        if (x >= r + bit) {
            x -= r + bit;
            r = (r >> 1) + bit;
        } else {
            r >>= 1;
        }
        bit >>= 2;
    }
    return r;
}

/* Continuous gapless real-time int8 I/Q streamer from live SHARERAM ring (0x731d8000) */
static void run_iq_stream_i8(void *dev, uint32_t ant_sel, uint32_t decim,
                             uint32_t total_out_bytes, uint32_t shift)
{
    uint32_t base = get_live_dump_base();
    const uint32_t ring_base = IQ_DUMP_DST;
    const uint32_t ring_len  = 0x001e0000u; /* 1,966,080 B (16 x 122,880 B = 16 ms @ 10 MHz) */
    if (decim < 1u) decim = 1u;
    if (decim > 4u) decim = 4u;
    if (total_out_bytes == 0u) total_out_bytes = 0x00400000u; /* 4 MiB default */
    uint32_t ant_mask;
    uint32_t word_off;
    if (ant_sel <= 1u) {
        ant_mask = (ant_sel == 1u) ? 0x08u : 0x04u; /* legacy 0=ANT2, 1=ANT3 */
        word_off = 0u;
    } else {
        ant_mask = ant_sel & 0xffu;        /* extended: low byte = ant_mask */
        word_off = (ant_sel >> 8) & 1u;    /* bit8 = lane (0/1) */
    }

    /* Arm continuous circular DMA ring (post-filter tap=1) */
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");
    REG32(base + 0x38u) = 0u;
    REG32(base + 0x20u) = 0x55aau;
    REG32(base + 0x24u) = 0x00103100u;
    REG32(base + 0x28u) = ring_len;
    REG32(base + 0x2cu) = ring_base;
    (void)REG32(base + 0x5cu);
    REG32(base + 0x5cu) = 0u;
    REG32(base + 0x30u) = 1u;
    __asm__ volatile("isb sy\n\tdsb sy\n\t" ::: "memory");
    REG32(base + 0x30u) = 0u;

    REG32(L1C_RXDFE_DUMP_CTL + 0x04u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x08u) = 0xffffu;
    REG32(L1C_RXDFE_DUMP_CTL + 0x0cu) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x10u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x14u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x20u) = 0u;
    __asm__ volatile("dsb sy\n\t" ::: "memory");
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 1u | (1u << 8) | (ant_mask << 16);

    uint32_t t0 = XTASK_GET_TICK();
    struct odji_rsp hdr = { ODJI_MAGIC, CMD_IQ_STREAM_I8, t0, total_out_bytes };
    if (usb_send_all(dev, (const uint8_t *)&hdr, sizeof(hdr)) < 0) goto stop;

    /* Wait for DMA to start */
    for (uint32_t w = 0; w < 100u; w++) {
        uint32_t cur = REG32(base + 0x5cu);
        if (cur >= ring_base && cur < ring_base + ring_len) break;
        VTASK_DELAY(1);
    }

    uint32_t rd_off = 0u;
    uint32_t out_sent = 0u;
    uint32_t in_stride_bytes = 8u * decim; /* 8 B per 2-slot hardware word pair */
    uint32_t stalls = 0u;

    while (out_sent < total_out_bytes) {
        uint32_t wr = REG32(base + 0x5cu);
        if (wr < ring_base || wr >= ring_base + ring_len) {
            VTASK_DELAY(1);
            if (++stalls > 500u) break;
            continue;
        }
        uint32_t wr_off = (wr - ring_base) & ~7u;
        uint32_t avail = (wr_off >= rd_off) ? (wr_off - rd_off) : (ring_len - rd_off + wr_off);
        /* If producer lapped > 75% of ring, jump forward to avoid stale overwrite */
        if (avail > (ring_len * 3u) / 4u) {
            rd_off = (wr_off + ring_len - (ring_len / 4u)) % ring_len;
            rd_off &= ~7u;
            avail = ring_len / 4u;
        }
        /* Wait without sleeping an entire 1 ms tick unless ring is nearly empty */
        if (avail < in_stride_bytes * 256u) {
            if (avail < in_stride_bytes * 64u) VTASK_DELAY(1);
            if (++stalls > 2000u) break;
            continue;
        }
        stalls = 0u;

        /* Pack up to 65536 output bytes (32768 int8 IQ pairs) per USB bulk burst */
        uint32_t max_pairs = (total_out_bytes - out_sent) / 2u;
        if (max_pairs > 32768u) max_pairs = 32768u;
        uint32_t avail_pairs = avail / in_stride_bytes;
        if (max_pairs > avail_pairs) max_pairs = avail_pairs;
        if (max_pairs == 0u) continue;

        int8_t *dst = (int8_t *)g_stream_buf;
        if (decim == 2u && shift == 0u) {
            /* Fast unrolled path for 10 MHz -> 7.68 MSPS int8 streaming */
            for (uint32_t k = 0; k < max_pairs; k++) {
                uint32_t off0 = rd_off + word_off * 4u;
                uint32_t w0 = *(const volatile uint32_t *)(uintptr_t)(ring_base + off0);
                rd_off += 8u;
                if (rd_off >= ring_len) rd_off = 0u;
                uint32_t off1 = rd_off + word_off * 4u;
                uint32_t w1 = *(const volatile uint32_t *)(uintptr_t)(ring_base + off1);
                rd_off += 8u;
                if (rd_off >= ring_len) rd_off = 0u;
                int32_t ai = ((int32_t)(int16_t)(w0 & 0xffffu) + (int32_t)(int16_t)(w1 & 0xffffu)) >> 1;
                int32_t aq = ((int32_t)(int16_t)(w0 >> 16)     + (int32_t)(int16_t)(w1 >> 16))     >> 1;
                if (ai > 127) ai = 127; else if (ai < -128) ai = -128;
                if (aq > 127) aq = 127; else if (aq < -128) aq = -128;
                dst[2u * k]      = (int8_t)ai;
                dst[2u * k + 1u] = (int8_t)aq;
            }
        } else {
            for (uint32_t k = 0; k < max_pairs; k++) {
                int32_t acc_i = 0, acc_q = 0;
                for (uint32_t d = 0; d < decim; d++) {
                    uint32_t w = *(const volatile uint32_t *)(uintptr_t)(ring_base + rd_off + word_off * 4u);
                    acc_i += (int16_t)(w & 0xffffu);
                    acc_q += (int16_t)(w >> 16);
                    rd_off += 8u;
                    if (rd_off >= ring_len) rd_off = 0u;
                }
                if (decim == 2u) { acc_i >>= 1; acc_q >>= 1; }
                else if (decim == 4u) { acc_i >>= 2; acc_q >>= 2; }
                if (shift > 0u) { acc_i >>= shift; acc_q >>= shift; }
                if (acc_i > 127) acc_i = 127; else if (acc_i < -128) acc_i = -128;
                if (acc_q > 127) acc_q = 127; else if (acc_q < -128) acc_q = -128;
                dst[2u * k]      = (int8_t)acc_i;
                dst[2u * k + 1u] = (int8_t)acc_q;
            }
        }
        uint32_t nbytes = max_pairs * 2u;
        if (usb_send_all(dev, g_stream_buf, nbytes) < 0) break;
        out_sent += nbytes;
    }

stop:
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");
}

/* On-AP FM-S8 discriminator: phase-difference bytes from the live DMA ring.
 * a0=total bytes, a1=ant_mask, a2=bw_code (0=keep), a3=word | tap<<8 | invert<<16.
 * tap 0 = post-filter (default), 1 = raw ADC. 127 codes == pi radians; the E3T runs sync/colour/frame assembly. */
static void run_iq_demod_s8(void *dev, uint32_t total_out_bytes, uint32_t ant_mask,
                            uint32_t bw_code, uint32_t word_tap_inv)
{
    uint32_t base = get_live_dump_base();
    if (total_out_bytes == 0u) total_out_bytes = 0x00400000u; /* 4 MiB default */
    if (ant_mask == 0u) ant_mask = 0x04u;
    uint32_t word_off = word_tap_inv & 1u;
    uint32_t tap = ((word_tap_inv >> 8) & 1u) ? 0u : 1u; /* default post-filter */
    uint32_t invert = (word_tap_inv >> 16) & 1u;
    if (bw_code >= 1u && bw_code <= 6u) (void)set_bw_code(bw_code);

    const uint32_t ring_base = IQ_DUMP_DST;
    const uint32_t ring_len  = 0x001e0000u; /* 1,966,080 B (16 ms @ 10 MHz) */

    /* Arm continuous circular DMA ring. */
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");
    REG32(base + 0x38u) = 0u;
    REG32(base + 0x20u) = 0x55aau;
    REG32(base + 0x24u) = (tap ? 0x00103100u : 0x00123100u);
    REG32(base + 0x28u) = ring_len;
    REG32(base + 0x2cu) = ring_base;
    (void)REG32(base + 0x5cu);
    REG32(base + 0x5cu) = 0u;
    REG32(base + 0x30u) = 1u;
    __asm__ volatile("isb sy\n\tdsb sy\n\t" ::: "memory");
    REG32(base + 0x30u) = 0u;

    REG32(L1C_RXDFE_DUMP_CTL + 0x04u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x08u) = 0xffffu;
    REG32(L1C_RXDFE_DUMP_CTL + 0x0cu) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x10u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x14u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x20u) = 0u;
    __asm__ volatile("dsb sy\n\t" ::: "memory");
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 1u | (tap << 8) | ((ant_mask & 0xffu) << 16);

    uint32_t t0 = XTASK_GET_TICK();
    struct odji_rsp hdr = { ODJI_MAGIC, CMD_IQ_DEMOD_S8, t0, total_out_bytes };
    if (usb_send_all(dev, (const uint8_t *)&hdr, sizeof(hdr)) < 0) goto stop_s8;

    for (uint32_t w = 0; w < 100u; w++) {
        uint32_t cur = REG32(base + 0x5cu);
        if (cur >= ring_base && cur < ring_base + ring_len) break;
        VTASK_DELAY(1);
    }

    uint32_t rd_off = 0u, out_sent = 0u, stalls = 0u;
    int32_t pi = 0, pq = 0;
    int have_prev = 0;

    while (out_sent < total_out_bytes) {
        uint32_t wr = REG32(base + 0x5cu);
        if (wr < ring_base || wr >= ring_base + ring_len) {
            VTASK_DELAY(1);
            if (++stalls > 500u) break;
            continue;
        }
        uint32_t wr_off = (wr - ring_base) & ~7u;
        uint32_t avail = (wr_off >= rd_off) ? (wr_off - rd_off) : (ring_len - rd_off + wr_off);
        if (avail > (ring_len * 3u) / 4u) {
            rd_off = (wr_off + ring_len - (ring_len / 4u)) % ring_len;
            rd_off &= ~7u;
            avail = ring_len / 4u;
            have_prev = 0; /* producer lapped us: restart the discriminator */
        }
        if (avail < 8u * 256u) {
            if (avail < 8u * 64u) VTASK_DELAY(1);
            if (++stalls > 2000u) break;
            continue;
        }
        stalls = 0u;

        uint32_t max_samples = total_out_bytes - out_sent;
        if (max_samples > 65536u) max_samples = 65536u;
        uint32_t avail_samples = avail / 8u;
        if (max_samples > avail_samples) max_samples = avail_samples;
        if (max_samples == 0u) continue;

        int8_t *dst = (int8_t *)g_stream_buf;
        for (uint32_t k = 0; k < max_samples; k++) {
            uint32_t w = *(const volatile uint32_t *)(uintptr_t)(ring_base + rd_off + word_off * 4u);
            int16_t ci = (int16_t)(w & 0xffffu);
            int16_t cq = (int16_t)(w >> 16);
            int8_t ph;
            if (!have_prev) {
                ph = 0;
                have_prev = 1;
            } else {
                ph = odji_fm_s8_phase((int16_t)pi, (int16_t)pq, ci, cq);
                if (invert) ph = (int8_t)(-ph);
            }
            pi = ci;
            pq = cq;
            dst[k] = ph;
            rd_off += 8u;
            if (rd_off >= ring_len) rd_off = 0u;
        }
        if (usb_send_all(dev, g_stream_buf, max_samples) < 0) break;
        out_sent += max_samples;
    }

stop_s8:
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");
}

/* Zero-copy continuous raw 16-bit I/Q DMA streamer (CMD_IQ_STREAM_RAW):
 * Hands 64 KiB SHARERAM ring slices directly to CherryUSB DWC3 DMA without
 * Cortex-M7 CPU copying, bypassing the ~8.2 MB/s uncached AXI packing ceiling.
 * Designed for 7.68 MSPS (bw=3, 30.72 MB/s 1-ant) & 15.36 MSPS (bw=4, 61.44 MB/s 1-ant).
 */
static void run_iq_stream_raw(void *dev, uint32_t total_out_bytes, uint32_t ant_mask,
                              uint32_t bw_code, uint32_t tap_sel)
{
    uint32_t base = get_live_dump_base();
    if (total_out_bytes == 0u) total_out_bytes = 0x00400000u; /* 4 MiB default */
    if (ant_mask == 0u)        ant_mask        = 0x04u;       /* ANT2 single-ant default */
    uint32_t tap = (tap_sel == 2u) ? 0u : 1u;

    if (bw_code >= 1u && bw_code <= 6u) {
        (void)set_bw_code(bw_code);
    }

    const uint32_t ring_base = IQ_DUMP_DST;
    const uint32_t ring_len  = 0x00180000u; /* 1.5 MiB = 24 x 64 KiB aligned */

    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    __asm__ volatile("dsb sy\n\t" ::: "memory");
    VTASK_DELAY(2);

    REG32(base + 0x38u) = 0u;
    REG32(base + 0x20u) = 0x55aau;
    REG32(base + 0x24u) = (tap ? 0x00103100u : 0x00123100u);
    REG32(base + 0x28u) = ring_len;
    REG32(base + 0x2cu) = ring_base;
    (void)REG32(base + 0x5cu);
    REG32(base + 0x5cu) = 0u;
    REG32(base + 0x30u) = 1u;
    __asm__ volatile("isb sy\n\tdsb sy\n\t" ::: "memory");
    REG32(base + 0x30u) = 0u;

    REG32(L1C_RXDFE_DUMP_CTL + 0x04u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x08u) = 0xffffu;
    REG32(L1C_RXDFE_DUMP_CTL + 0x0cu) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x10u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x14u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x20u) = 0u;
    __asm__ volatile("dsb sy\n\t" ::: "memory");
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 1u | (tap << 8) | (ant_mask << 16);

    uint32_t t0 = XTASK_GET_TICK();
    struct odji_rsp hdr = { ODJI_MAGIC, CMD_IQ_STREAM_RAW, t0, total_out_bytes };
    if (usb_send_all(dev, (const uint8_t *)&hdr, sizeof(hdr)) < 0) goto stop_raw;

    for (uint32_t w = 0; w < 100u; w++) {
        uint32_t cur = REG32(base + 0x5cu);
        if (cur >= ring_base && cur < ring_base + ring_len) break;
        VTASK_DELAY(1);
    }

    uint32_t rd_off = 0u;
    uint32_t out_sent = 0u;
    uint32_t stalls = 0u;

    while (out_sent < total_out_bytes) {
        uint32_t wr = REG32(base + 0x5cu);
        if (wr < ring_base || wr >= ring_base + ring_len) {
            VTASK_DELAY(1);
            if (++stalls > 500u) break;
            continue;
        }
        uint32_t wr_off = (wr - ring_base) & ~63u;
        uint32_t avail = (wr_off >= rd_off) ? (wr_off - rd_off) : (ring_len - rd_off + wr_off);
        if (avail > (ring_len * 3u) / 4u) {
            rd_off = ((wr_off + ring_len - (ring_len / 4u)) % ring_len) & ~63u;
            avail  = ring_len / 4u;
        }
        uint32_t rem = total_out_bytes - out_sent;
        uint32_t need = rem < 65536u ? rem : 65536u;
        if (avail < need) {
            if (avail < 16384u) VTASK_DELAY(1);
            if (++stalls > 2000u) break;
            continue;
        }
        stalls = 0u;

        /* Cap contiguous DMA slice at end of ring so zero-copy pointer never wraps */
        uint32_t contig = ring_len - rd_off;
        uint32_t chunk  = need;
        if (chunk > contig) chunk = contig;

        if (usb_send_all(dev, (const uint8_t *)(uintptr_t)(ring_base + rd_off), chunk) < 0) {
            break;
        }
        rd_off += chunk;
        if (rd_off >= ring_len) rd_off = 0u;
        out_sent += chunk;
    }

stop_raw:
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");
}

static int usb_send_all(void *dev, const uint8_t *src, uint32_t len)
{
    uint32_t sent = 0;
    uint32_t retries = 0;
    while (sent < len) {
        uint32_t chunk = len - sent;
        if (chunk > 65536u) chunk = 65536u;
        int n = DEV_WRITE(dev, 0, src + sent, chunk);
        if (n > 0) {
            sent += (uint32_t)n;
            retries = 0;
        } else {
            if (++retries > 500u) return -1;
            VTASK_DELAY(1);
        }
    }
    return (int)sent;
}

static void send_rsp(void *dev, uint32_t cmd, uint32_t status,
                     const void *payload, uint32_t len)
{
    struct odji_rsp hdr;
    hdr.magic  = ODJI_MAGIC;
    hdr.cmd    = cmd;
    hdr.status = status;
    hdr.len    = len;
    if (usb_send_all(dev, (const uint8_t *)&hdr, sizeof(hdr)) < 0) return;
    if (len > 0 && payload != NULL) {
        usb_send_all(dev, (const uint8_t *)payload, len);
    }
}

/* ===================== F8 (lane B): timers, ring tracker, CMD_IQ_STREAM_PH, CMD_AP_BENCH, CMD_AP_PROBE ===================== */

#define DEMCR_ADDR   0xe000edfcu
#define DWT_CTRL     0xe0001000u
#define DWT_CYCCNT   0xe0001004u
#define DWT_LAR      0xe0001fb0u
#define DWT_LSR      0xe0001fb4u
#define SYST_CSR     0xe000e010u
#define SYST_RVR     0xe000e014u
#define SYST_CVR     0xe000e018u
#define SYST_CALIB   0xe000e01cu
/* PH_MIN_CHUNK and the record bookkeeping (apk_pos_t, apk_plan, apk_advance) live in stream/ap_ph_kernel.h */

static int8_t     g_lut[FMK_LUT_SIZE];          /* 16 KiB atan2 table, built once */
static uint32_t   g_lut_ok;
static uint32_t   g_tv[2u * APK_TV_STEPS];      /* PH_FLAG_TESTVEC vector, 32 KiB */
static uint32_t   g_stage[2u * APK_BLK];        /* LDM staging, 2 KiB */
static ap_bench_t g_bench;
static ap_probe_t g_probe;
static uint32_t   g_cyc_src, g_tm_demcr, g_tm_ctrl, g_tm_unlocked, g_tm_active;

typedef struct {
    uint32_t dump_base, base, len;
    apk_trk_t t;                  /* producer tracker (stream/ap_ph_kernel.h): wr_idx, last_off, laps, cps256 */
} ph_ring_t;

static ph_ring_t  g_ring;
static apk_t      g_apk;
static apk_sel_t  g_sel;
static ap_ph_end_t g_ph_end;
static volatile uint32_t g_ph_stop, g_ph_busy, g_ph_go;
static void      *g_ph_dev;
static void      *g_ph_task;
static uint32_t   g_ph_args[4];
static uint32_t   g_ph_dropped;   /* commands dropped because a stream did not stop within 2 s */

typedef char odji_magic_check[(ODJI_MAGIC == AP_PH_ODJI_MAGIC && sizeof(struct odji_rsp) == 16u) ? 1 : -1];

static void dsb_isb(void) { __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory"); }

static void zero_words(void *p, uint32_t bytes)
{
    volatile uint32_t *w = (volatile uint32_t *)p;
    for (uint32_t i = 0; i < (bytes >> 2); i++) w[i] = 0u;
}

static uint32_t cyc_now(void)
{
    if (g_cyc_src == 1u) return REG32(DWT_CYCCNT);
    if (g_cyc_src == 2u) {
        uint32_t rvr = REG32(SYST_RVR) & 0x00ffffffu;
        for (uint32_t i = 0; i < 4u; i++) {
            uint32_t t = XTASK_GET_TICK();
            uint32_t v = REG32(SYST_CVR) & 0x00ffffffu;
            if (XTASK_GET_TICK() == t) return t * (rvr + 1u) + (rvr - v);
        }
    }
    return 0u;
}

/* The only register writes of G1: DEMCR.TRCENA and DWT_CTRL.CYCCNTENA (and DWT_LAR only when allowed and the
 * DWT is software-locked). timer_end() puts back what it found. Fallback timer: SysTick (read-only). */
static void timer_begin(uint32_t allow_unlock)
{
    if (g_tm_active) return;      /* never nest: a second save would record our own enable bits as "found" */
    g_tm_unlocked = 0u;
    g_tm_demcr = REG32(DEMCR_ADDR);
    if (!(g_tm_demcr & (1u << 24))) { REG32(DEMCR_ADDR) = g_tm_demcr | (1u << 24); dsb_isb(); }
    g_tm_ctrl = REG32(DWT_CTRL);
    if (allow_unlock && (REG32(DWT_LSR) & 3u) == 3u) { REG32(DWT_LAR) = 0xc5acce55u; g_tm_unlocked = 1u; dsb_isb(); }
    if (!(g_tm_ctrl & 1u)) { REG32(DWT_CTRL) = g_tm_ctrl | 1u; dsb_isb(); }
    g_tm_active = 1u;
    uint32_t c0 = REG32(DWT_CYCCNT);
    for (volatile uint32_t i = 0; i < 64u; i++) { }
    if (REG32(DWT_CYCCNT) != c0) g_cyc_src = 1u;
    else g_cyc_src = ((REG32(SYST_CSR) & 5u) == 5u) ? 2u : 0u;   /* SysTick enabled, processor clock */
}

static void timer_end(void)
{
    if (!g_tm_active) return;
    if (!(g_tm_ctrl & 1u)) REG32(DWT_CTRL) = g_tm_ctrl;
    if (g_tm_unlocked) REG32(DWT_LAR) = 0u;
    if (!(g_tm_demcr & (1u << 24))) REG32(DEMCR_ADDR) = g_tm_demcr;
    dsb_isb();
    g_tm_active = 0u;
}

/* Arm the continuous RXDFE dump (post-filter tap), same sequence as run_iq_demod_s8. */
static void ph_dma_arm(uint32_t base, uint32_t ring_base, uint32_t ring_len, uint32_t ant_mask)
{
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    dsb_isb();
    REG32(base + 0x38u) = 0u;
    REG32(base + 0x20u) = 0x55aau;
    REG32(base + 0x24u) = 0x00103100u;
    REG32(base + 0x28u) = ring_len;
    REG32(base + 0x2cu) = ring_base;
    (void)REG32(base + 0x5cu);
    REG32(base + 0x5cu) = 0u;
    REG32(base + 0x30u) = 1u;
    __asm__ volatile("isb sy\n\tdsb sy\n\t" ::: "memory");
    REG32(base + 0x30u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x04u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x08u) = 0xffffu;
    REG32(L1C_RXDFE_DUMP_CTL + 0x0cu) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x10u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x14u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x20u) = 0u;
    __asm__ volatile("dsb sy\n\t" ::: "memory");
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 1u | (1u << 8) | ((ant_mask & 0xffu) << 16);
}

static void ph_dma_stop(uint32_t base)
{
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    dsb_isb();
}

/* Follow the producer (read-only): the lap arithmetic is apk_trk_update() in stream/ap_ph_kernel.h (host test T5). */
static int ph_track(ph_ring_t *r)
{
    uint32_t wr = REG32(r->dump_base + 0x5cu);
    uint32_t c = cyc_now(), t = XTASK_GET_TICK();
    if (wr < r->base || wr >= r->base + r->len) return -1;
    apk_trk_update(&r->t, (wr - r->base) >> 3, c, t);
    return 0;
}

static int ph_ring_start(ph_ring_t *r, uint32_t steps_per_ms)
{
    uint32_t w = 0u, wr = 0u;
    for (; w < 100u; w++) {
        wr = REG32(r->dump_base + 0x5cu);
        if (wr >= r->base && wr < r->base + r->len) break;
        VTASK_DELAY(1);
    }
    if (w >= 100u) return -1;
    apk_trk_start(&r->t, r->len >> 3, (wr - r->base) >> 3, cyc_now(), XTASK_GET_TICK(), steps_per_ms);
    return 0;
}

/* Spin from one pointer change to the first change >= min_steps later; returns the cycles (0 on failure). */
static uint32_t ph_ring_measure(ph_ring_t *r, uint32_t min_steps, uint32_t max_ticks, uint32_t *steps_out)
{
    uint64_t i0 = r->t.wr_idx;
    uint32_t t0 = XTASK_GET_TICK();
    while (r->t.wr_idx == i0) {
        if (ph_track(r) != 0 || XTASK_GET_TICK() - t0 > max_ticks) return 0u;
    }
    uint64_t e0 = r->t.wr_idx;
    uint32_t c0 = r->t.last_cyc;
    while (r->t.wr_idx - e0 < min_steps) {
        if (ph_track(r) != 0 || XTASK_GET_TICK() - t0 > max_ticks) return 0u;
    }
    *steps_out = (uint32_t)(r->t.wr_idx - e0);
    return r->t.last_cyc - c0;
}

/* Scan BW words as found (reads only), so the lead can put them back with w32. */
static void bw_slots_read(uint32_t out[4])
{
#ifdef TARGET_G3_1400
    out[0] = REG32(G3_SCAN_SLOT0_A); out[1] = REG32(G3_SCAN_SLOT1_BW);
    out[2] = REG32(G3_SCAN_SLOT0_B); out[3] = REG32(G3_SCAN_SLOT1_B);
#else
    out[0] = REG32(L1C_SCAN_BW); out[1] = 0u; out[2] = 0u; out[3] = 0u;
#endif
}

/* apk_io_t of the hook: the stream driver apk_run() (stream/ap_ph_kernel.h) sees the device only through these. */
typedef struct { ph_ring_t *r; void *dev; uint32_t stoppable; } ph_ctx_t;

static int hk_track(void *c, uint64_t *wr_idx, uint32_t *wr_off)
{
    ph_ring_t *r = ((ph_ctx_t *)c)->r;
    if (ph_track(r) != 0) return -1;
    *wr_idx = r->t.wr_idx; *wr_off = r->t.last_off;
    return 0;
}
static int hk_write(void *c, const uint8_t *src, uint32_t len) { return DEV_WRITE(((ph_ctx_t *)c)->dev, 0, src, len); }
static void hk_sleep1(void *c) { (void)c; VTASK_DELAY(1); }
static uint32_t hk_tick(void *c) { (void)c; return XTASK_GET_TICK(); }
static uint32_t hk_cycles(void *c) { (void)c; return cyc_now(); }
static uint32_t hk_stop(void *c) { return ((ph_ctx_t *)c)->stoppable ? g_ph_stop : 0u; }

/* Reject a CMD_IQ_STREAM_PH: the trailer with an error status, no record, nothing written. */
static void ph_reject(void *dev, const uint32_t a[4], uint32_t mode, uint32_t status)
{
    ph_ctx_t cx = { &g_ring, dev, 0u };
    const apk_io_t io = { &cx, hk_track, hk_write, hk_sleep1, hk_tick, hk_cycles, hk_stop };
    ap_ph_end_t *e = &g_ph_end;
    zero_words(e, sizeof(*e));
    e->mode = mode; e->a0 = a[0]; e->a1 = a[1]; e->a2 = a[2]; e->a3 = a[3];
    e->cmds_dropped = g_ph_dropped;
    bw_slots_read(e->bw_found);
    apk_send_end(&io, e, 0u, status);
}

/*
 * CMD_IQ_STREAM_PH: a0 chunks (0 = until stopped; inline: 1..AP_PH_INLINE_MAX), a1 ant_mask, a2 bw (0 keep, 3, 4;
 * checked by the caller), a3 PH_FLAG_* | AP_PH_FLAG_*. The record loop is apk_run() in stream/ap_ph_kernel.h, the
 * same code the host test T5 runs; here only the producer is armed and stopped. Always ends with the trailer.
 */
static void run_iq_stream_ph(void *dev, const uint32_t a[4], uint32_t inl)
{
    ph_ring_t *r = &g_ring;
    ap_ph_end_t *e = &g_ph_end;
    const uint32_t chunks = a[0], ant_mask = a[1] ? a[1] : 0x04u, bw_code = a[2], flags = a[3];
    ph_ctx_t cx = { r, dev, inl ? 0u : 1u };
    const apk_io_t io = { &cx, hk_track, hk_write, hk_sleep1, hk_tick, hk_cycles, hk_stop };
    uint32_t base = 0u, steps = APK_TV_STEPS;
    const uint32_t *ring = g_tv;
    apk_cfg_t cf;

    zero_words(e, sizeof(*e));
    e->mode = inl; e->a0 = chunks; e->a1 = a[1]; e->a2 = bw_code; e->a3 = flags;
    e->cmds_dropped = g_ph_dropped;
    bw_slots_read(e->bw_found);
    e->rate_khz = apk_rate_khz(bw_code ? bw_code : ((e->bw_found[0] >> 16) & 0xffu));
    apk_cfg_init(&cf, chunks, ant_mask, flags, e->rate_khz, inl);
    zero_words(&g_apk, sizeof(g_apk));
    zero_words(&g_sel, sizeof(g_sel));
    timer_begin((flags & AP_PH_FLAG_DWT_UNLOCK) ? 1u : 0u);
    if (!g_lut_ok) { fmk_lut_build(g_lut, APK_FULL_SCALE); g_lut_ok = 1u; }
    if (!cf.live) {
        apk_tv_gen(g_tv, APK_TV_STEPS);
    } else {
        base = get_live_dump_base();
        if (bw_code) { (void)set_bw_code(bw_code); e->bw_written = bw_code; }   /* 3 or 4 only */
        r->dump_base = base;
        r->base = (flags & AP_PH_FLAG_RING_G2) ? AP_RING_G2_BASE : AP_RING_OLD_BASE;
        r->len  = (flags & AP_PH_FLAG_RING_G2) ? AP_RING_G2_LEN  : AP_RING_OLD_LEN;
        ph_dma_arm(base, r->base, r->len, ant_mask);
        if (ph_ring_start(r, e->rate_khz) != 0) {
            e->reason = AP_PH_END_NOSTART;
            goto end_ph;
        }
        uint32_t cs = 0u, cc = ph_ring_measure(r, 2u * PH_CHUNK_SAMPLES, 30u, &cs);
        if (cc && cs >= 256u) r->t.cps256 = cc / (cs >> 8);
        ring = (const uint32_t *)(uintptr_t)r->base;
        steps = r->t.steps;
    }
    apk_run(&cf, &io, e, &g_apk, &g_sel, ring, steps, g_stream_buf, g_stage, g_lut);
    if (cf.live) { e->lap_est = r->t.lap_est; e->cps256 = r->t.cps256; }
end_ph:
    if (cf.live) ph_dma_stop(base);
    timer_end();
    apk_send_end(&io, e, cf.live, 0u);
}

static void ph_worker(void *arg)
{
    (void)arg;
    for (;;) {
        if (g_ph_go) {
            g_ph_go = 0u;
            run_iq_stream_ph(g_ph_dev, g_ph_args, 0u);
            __asm__ volatile("dmb sy" ::: "memory");
            g_ph_busy = 0u;
        } else {
            VTASK_DELAY(1);
        }
    }
}

/*
 * Any command stops a running stream first. The worker sees the stop at the next record boundary (it sleeps at
 * least every APK_YIELD_RECS records, so this task gets the CPU), finishes that record, sends its trailer and
 * clears g_ph_busy. A record or the trailer gives up after 500 failed writes (~0.5 s each), so 2 s is enough
 * unless DEV_WRITE itself blocks; then the command is dropped and counted (ap_ph_end_t.cmds_dropped).
 */
static int ph_stop_worker(void)
{
    if (!g_ph_busy) return 0;
    g_ph_stop = 1u;
    for (uint32_t i = 0; i < 2000u && g_ph_busy; i++) VTASK_DELAY(1);
    if (g_ph_busy) { g_ph_dropped++; return -1; }
    return 0;
}

static int ph_start_worker(void *dev, const struct odji_req *req)
{
    if (!g_ph_task) {
        struct kal_task_attr attr;
        attr.name       = "odji_ph";
        attr.stack_buf  = NULL;
        attr.stack_size = 0x1000u;
        attr.priority   = 0x1au;
        attr.flags      = 0u;
        attr.entry      = ph_worker;
        attr.arg        = NULL;
        attr.rsv[0]     = 0u;
        attr.rsv[1]     = 0u;
        attr.rsv[2]     = 0u;
        int rc = KAL_TASK_CREATE(&g_ph_task, &attr);
        AP_LOG(4, "[ODJI-AP] ph worker rc=%d handle=%p\r\n", rc, g_ph_task);
        if (!g_ph_task) return -1;
    }
    g_ph_dev = dev;
    g_ph_args[0] = req->a0; g_ph_args[1] = req->a1; g_ph_args[2] = req->a2; g_ph_args[3] = req->a3;
    g_ph_stop = 0u;
    g_ph_busy = 1u;
    __asm__ volatile("dmb sy" ::: "memory");
    g_ph_go = 1u;
    return 0;
}

/* G1 read loops: cycles to read `bytes` with LDR, LDRD or LDM x8 (32 B per iteration). */
static uint32_t bench_rd(uint32_t addr, uint32_t bytes, uint32_t kind)
{
    const uint32_t *s = (const uint32_t *)(uintptr_t)addr;
    uint32_t n = bytes >> 5;
    uint32_t c0 = cyc_now();
    if (kind == 0u) {
        __asm__ volatile("1:\n\t"
                         "ldr r3, [%[s]], #4\n\tldr r3, [%[s]], #4\n\tldr r3, [%[s]], #4\n\tldr r3, [%[s]], #4\n\t"
                         "ldr r3, [%[s]], #4\n\tldr r3, [%[s]], #4\n\tldr r3, [%[s]], #4\n\tldr r3, [%[s]], #4\n\t"
                         "subs %[n], %[n], #1\n\tbne 1b\n\t"
                         : [s] "+r"(s), [n] "+r"(n) : : "r3", "cc", "memory");
    } else if (kind == 1u) {
        __asm__ volatile("1:\n\t"
                         "ldrd r3, r4, [%[s]], #8\n\tldrd r3, r4, [%[s]], #8\n\t"
                         "ldrd r3, r4, [%[s]], #8\n\tldrd r3, r4, [%[s]], #8\n\t"
                         "subs %[n], %[n], #1\n\tbne 1b\n\t"
                         : [s] "+r"(s), [n] "+r"(n) : : "r3", "r4", "cc", "memory");
    } else {
        __asm__ volatile("1:\n\t"
                         "ldmia %[s]!, {r3, r4, r5, r6, r8, r9, r10, r12}\n\t"
                         "subs %[n], %[n], #1\n\tbne 1b\n\t"
                         : [s] "+r"(s), [n] "+r"(n) : : "r3", "r4", "r5", "r6", "r8", "r9", "r10", "r12", "cc", "memory");
    }
    return cyc_now() - c0;
}

static uint32_t bench_rd_best(uint32_t addr, uint32_t kind)
{
    uint32_t best = 0xffffffffu;
    for (uint32_t i = 0; i < 3u; i++) {
        uint32_t c = bench_rd(addr, AP_BENCH_RD_BYTES, kind);
        if (c < best) best = c;
    }
    return best;
}

/* CMD_AP_BENCH (G1). Reply framing: see stream/ap_bench.h. */
static void run_ap_bench(void *dev, uint32_t bflags, uint32_t ant_mask, uint32_t bw_code)
{
    ap_bench_t *b = &g_bench;
    uint32_t c0, t;
    if (!apk_bw_ok(bw_code)) { send_rsp(dev, CMD_AP_BENCH, AP_PH_ST_BAD_BW, NULL, 0u); return; }   /* 0, 3, 4 */
    zero_words(b, sizeof(*b));
    bw_slots_read(b->bw_found);
    if (ant_mask == 0u) ant_mask = 0x04u;
    b->magic = AP_BENCH_MAGIC; b->version = AP_BENCH_VERSION; b->size = (uint32_t)sizeof(*b); b->flags = bflags;
    b->ant_mask = ant_mask; b->bw_code = bw_code;
    b->dwt_lsr_found = REG32(DWT_LSR);
    timer_begin(bflags & AP_BF_DWT_UNLOCK);
    b->demcr_found = g_tm_demcr; b->dwt_ctrl_found = g_tm_ctrl; b->cyc_src = g_cyc_src;
    if (g_tm_unlocked) b->status |= AP_BS_DWT_UNLOCKED;
    b->syst_csr = REG32(SYST_CSR); b->syst_rvr = REG32(SYST_RVR); b->syst_calib = REG32(SYST_CALIB);
    b->cpuid = REG32(0xe000ed00u); b->ccr = REG32(0xe000ed14u); b->actlr = REG32(0xe000e008u);
    b->clidr = REG32(0xe000ed78u); b->ctr = REG32(0xe000ed7cu); b->ccsidr = REG32(0xe000ed80u);
    b->csselr = REG32(0xe000ed84u);
    b->itcmcr = REG32(0xe000ef90u); b->dtcmcr = REG32(0xe000ef94u); b->ahbpcr = REG32(0xe000ef98u);
    b->cacr = REG32(0xe000ef9cu); b->ahbscr = REG32(0xe000efa0u);
    b->mpu_type = REG32(0xe000ed90u); b->mpu_ctrl = REG32(0xe000ed94u);
    if (bflags & AP_BF_MPU_DUMP) {   /* opt-in: MPU regions through the RNR selector (restored), IRQs masked */
        uint32_t primask;
        __asm__ volatile("mrs %0, primask\n\tcpsid i\n\t" : "=r"(primask) : : "memory");
        uint32_t rnr = REG32(MPU_RNR);
        uint32_t nreg = (b->mpu_type >> 8) & 0xffu;
        if (nreg > 16u) nreg = 16u;
        b->mpu_rnr_found = rnr;
        for (uint32_t i = 0; i < nreg; i++) {
            REG32(MPU_RNR) = i;
            __asm__ volatile("dsb sy" ::: "memory");
            b->mpu_rbar[i] = REG32(MPU_RBAR);
            b->mpu_rasr[i] = REG32(MPU_RASR);
        }
        REG32(MPU_RNR) = rnr;
        dsb_isb();
        __asm__ volatile("msr primask, %0" : : "r"(primask) : "memory");
    }
    /* cycles per XTASK tick over 20 ticks (bounded spins) */
    t = XTASK_GET_TICK();
    for (uint32_t i = 0; i < 20000000u && XTASK_GET_TICK() == t; i++) { }
    c0 = cyc_now(); t = XTASK_GET_TICK();
    for (uint32_t i = 0; i < 200000000u && XTASK_GET_TICK() - t < 20u; i++) { }
    b->tick_cyc = cyc_now() - c0; b->tick_n = XTASK_GET_TICK() - t;
    /* table build and read throughput */
    c0 = cyc_now(); fmk_lut_build(g_lut, APK_FULL_SCALE); g_lut_ok = 1u; b->lut_build_cyc = cyc_now() - c0;
    b->rd_bytes = AP_BENCH_RD_BYTES;
    b->rd_ram_ldr  = bench_rd_best((uint32_t)(uintptr_t)g_stream_buf, 0u);
    b->rd_ram_ldrd = bench_rd_best((uint32_t)(uintptr_t)g_stream_buf, 1u);
    b->rd_ram_ldm8 = bench_rd_best((uint32_t)(uintptr_t)g_stream_buf, 2u);
    b->rd_ring_ldr  = bench_rd_best(AP_RING_OLD_BASE, 0u);
    b->rd_ring_ldrd = bench_rd_best(AP_RING_OLD_BASE, 1u);
    b->rd_ring_ldm8 = bench_rd_best(AP_RING_OLD_BASE, 2u);
    /* T2 kernel from RAM (testvec), one antenna */
    apk_tv_gen(g_tv, APK_TV_STEPS);
    b->kern_steps = PH_CHUNK_SAMPLES;
    zero_words(&g_apk, sizeof(g_apk));
    c0 = cyc_now();
    apk_record(&g_apk, (ph_hdr_t *)(void *)g_stream_buf, (int8_t *)(g_stream_buf + 32u), g_tv, APK_TV_STEPS, 0u, 0u,
               PH_CHUNK_SAMPLES, 0u, 0u, 1u, 0u, 0u, g_stage, g_lut);
    b->kern_ram_cyc = cyc_now() - c0;
    if (!(bflags & AP_BF_NO_DMA)) {
        ph_ring_t *r = &g_ring;
        uint32_t base = get_live_dump_base();
        uint32_t rate = (bw_code == 3u) ? 7680u : 15360u;
        if (bw_code) (void)set_bw_code(bw_code);                       /* 3 or 4 (checked above) */
        b->l1c_bw_word = REG32(L1C_SCAN_BW);
        r->dump_base = base;
        r->base = (bflags & AP_BF_RING_G2) ? AP_RING_G2_BASE : AP_RING_OLD_BASE;
        r->len  = (bflags & AP_BF_RING_G2) ? AP_RING_G2_LEN  : AP_RING_OLD_LEN;
        b->dump_base = base; b->ring_base = r->base; b->ring_len = r->len;
        ph_dma_arm(base, r->base, r->len, ant_mask);
        if (ph_ring_start(r, rate) == 0) {
            b->status |= AP_BS_DMA_OK;
            /* write-pointer granularity: up to 32 changes or 40 ticks */
            uint32_t prev = REG32(base + 0x5cu), cprev = cyc_now(), cs0 = cprev, reads = 0u;
            t = XTASK_GET_TICK();
            while (b->wp_changes < AP_BENCH_WP_N) {
                uint32_t w = REG32(base + 0x5cu);
                reads++;
                if (w != prev) {
                    uint32_t c = cyc_now();
                    b->wp_delta[b->wp_changes] = (w >= prev) ? (w - prev) : (w + r->len - prev);
                    b->wp_dcyc[b->wp_changes] = c - cprev;
                    b->wp_changes++;
                    prev = w; cprev = c;
                }
                if ((reads & 255u) == 0u && XTASK_GET_TICK() - t > 40u) break;
            }
            b->wp_reads = reads; b->wp_read_cyc = cyc_now() - cs0;
            /* clock against the producer: >= 2 subframes, edge to edge, <= 30 ticks */
            if (ph_ring_start(r, rate) == 0) {
                uint32_t cs = 0u, cc = ph_ring_measure(r, 2u * PH_CHUNK_SAMPLES, 30u, &cs);
                if (cc) { b->status |= AP_BS_CAL_OK; b->wp_cal_steps = cs; b->wp_cal_cyc = cc; }
                /* T2 kernel on the live ring: the latest subframe, one antenna, then pair with quality */
                const uint32_t rsteps = r->t.steps;
                uint32_t off = (r->t.last_off + rsteps - PH_CHUNK_SAMPLES) % rsteps;
                const uint32_t *ring = (const uint32_t *)(uintptr_t)r->base;
                zero_words(&g_apk, sizeof(g_apk));
                c0 = cyc_now();
                apk_record(&g_apk, (ph_hdr_t *)(void *)g_stream_buf, (int8_t *)(g_stream_buf + 32u), ring, rsteps,
                           off, 0u, PH_CHUNK_SAMPLES, 0u, 0u, 1u, 0u, 0u, g_stage, g_lut);
                b->kern_ring_cyc = cyc_now() - c0;
                zero_words(&g_apk, sizeof(g_apk));
                c0 = cyc_now();
                apk_record(&g_apk, (ph_hdr_t *)(void *)g_stream_buf, (int8_t *)(g_stream_buf + 32u), ring, rsteps,
                           off, 0u, PH_CHUNK_SAMPLES, 0u, 0u, 3u, 0u, 0u, g_stage, g_lut);
                b->kern_ring_pair_cyc = cyc_now() - c0;
            }
        }
        ph_dma_stop(base);
    }
    /* DEV_WRITE timings: the bytes are real, so they are part of the reply */
    uint32_t dw_total = 0u;
    if (!(bflags & AP_BF_NO_DEVWRITE)) {
        for (uint32_t i = 0; i < AP_BENCH_DW_N; i++) dw_total += (1024u << i) * AP_BENCH_DW_REPS;
    }
    for (uint32_t i = 0; i < (sizeof(g_stream_buf) >> 2); i++) ((volatile uint32_t *)g_stream_buf)[i] = 0x5a5a5a5au;
    struct odji_rsp hdr = { ODJI_MAGIC, CMD_AP_BENCH, 0u, dw_total + (uint32_t)sizeof(*b) };
    if (usb_send_all(dev, (const uint8_t *)&hdr, sizeof(hdr)) < 0) { timer_end(); return; }
    b->dw_reps = (bflags & AP_BF_NO_DEVWRITE) ? 0u : AP_BENCH_DW_REPS;
    for (uint32_t i = 0; i < AP_BENCH_DW_N; i++) {
        uint32_t sz = 1024u << i;
        b->dw_size[i] = sz;
        if (bflags & AP_BF_NO_DEVWRITE) continue;
        b->dw_min[i] = 0xffffffffu;
        for (uint32_t rep = 0; rep < AP_BENCH_DW_REPS; rep++) {
            c0 = cyc_now();
            int rc = usb_send_all(dev, g_stream_buf, sz);
            uint32_t c = cyc_now() - c0;
            if (rc < 0) { b->dw_fail[i]++; b->status |= AP_BS_DW_FAIL; }
            if (c < b->dw_min[i]) b->dw_min[i] = c;
            if (c > b->dw_max[i]) b->dw_max[i] = c;
        }
    }
    timer_end();
    usb_send_all(dev, (const uint8_t *)b, sizeof(*b));
}

static uint32_t probe_pass(const ap_probe_t *p, uint32_t *bh)
{
    uint32_t all = 0x811c9dc5u;
    for (uint32_t i = 0; i < p->nblk; i++) {
        const volatile uint32_t *w = (const volatile uint32_t *)(uintptr_t)(p->addr + i * p->blk_bytes);
        uint32_t nw = ((i == p->nblk - 1u) ? (p->len - i * p->blk_bytes) : p->blk_bytes) >> 2;
        uint32_t h = 0x811c9dc5u;
        for (uint32_t j = 0; j < nw; j++) { h ^= w[j]; h *= 0x01000193u; }
        bh[i] = h;
        all ^= h; all *= 0x01000193u;
    }
    return all;
}

/* CMD_AP_PROBE: read-only; hash a region twice `ms` apart (G2: does anything else write 0x73280000+0x80000?). */
static void run_ap_probe(void *dev, uint32_t addr, uint32_t len, uint32_t ms)
{
    ap_probe_t *p = &g_probe;
    zero_words(p, sizeof(*p));
    p->magic = AP_PROBE_MAGIC; p->addr = addr; p->len = len; p->ms = ms;
    uint32_t ok = ((addr & 3u) == 0u) && ((len & 3u) == 0u) && len >= 256u && ms <= 10000u &&
                  ((addr >= 0x73000000u && addr < 0x73400000u && len <= 0x73400000u - addr) ||
                   (addr >= 0x61180000u && addr < 0x611c0000u && len <= 0x611c0000u - addr));
    if (!ok) {
        p->status = 0xe0000005u;
        send_rsp(dev, CMD_AP_PROBE, p->status, p, sizeof(*p));
        return;
    }
    p->nblk = 64u;
    p->blk_bytes = (len / 64u) & ~3u;
    timer_begin(0u);
    p->t0_tick = XTASK_GET_TICK();
    uint32_t c0 = cyc_now();
    p->hash0 = probe_pass(p, p->blk_hash0);
    p->pass_cyc = cyc_now() - c0;
    timer_end();
    if (ms) VTASK_DELAY(ms);
    p->t1_tick = XTASK_GET_TICK();
    p->hash1 = probe_pass(p, p->blk_hash1);
    for (uint32_t i = 0; i < p->nblk; i++) if (p->blk_hash0[i] != p->blk_hash1[i]) p->changed_blocks++;
    send_rsp(dev, CMD_AP_PROBE, 0u, p, sizeof(*p));
}

/* Trigger Hardware I/Q Dump Engine (via live base *(0x71201ddc)) + L1C RXDFE_DUMP_CTRL
 * (0x71202e64) into SHARERAM 0x731d8000.
 *
 * Live-verified on DJI Goggles N3 (01.00.0900):
 *  - RXDFE post-filter (30.72 MSPS/ant, DC-removed): cfg = 0x00103100, tap = 1
 *  - RXDFE raw ADC     (61.44 MSPS/ant):             cfg = 0x00123100, tap = 0
 *  - ant_mask (a2): 0x0c = ANT2+ANT3 (2x2 MIMO, 245,760 B/ms @ tap=1),
 *                   0x04 = ANT2 only (122,880 B/ms @ tap=1),
 *                   0x08 = ANT3 only (122,880 B/ms @ tap=1)
 *  - sf_count (a3): subframe count to capture (0 = auto from len, 0xffff = continuous)
 */
static uint32_t run_iq_capture(uint32_t cfg, uint32_t len, uint32_t ant_mask, uint32_t sf_count,
                               uint32_t timeout_ms, uint32_t *out_st)
{
    uint32_t base = get_live_dump_base();
    if (cfg == 0u)      cfg      = 0x00103100u; /* RXDFE post-filter (30.72 MSPS, DC-removed) */
    if (len == 0u)      len      = 0x00078000u; /* 491,520 B = 2 ms x 2 antennas @ 30.72 MSPS */
    if (len > IQ_DUMP_MAX) len   = IQ_DUMP_MAX;
    if (ant_mask == 0u) ant_mask = 0x0cu;       /* ANT2 + ANT3 (N3 active 2x2 MIMO chains) */
    if (sf_count == 0u) sf_count = 0xffffu;
    if (timeout_ms == 0u) timeout_ms = 250u;

    uint32_t tap = ((cfg & 0x00020000u) == 0u) ? 1u : 0u; /* bit17=0 -> post-filter, bit17=1 -> raw ADC */

    /* 1. Stop any previous RXDFE dump and release latched stop bit (+0x38) */
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");
    REG32(base + 0x38u) = 0u;

    /* 2. Arm Channel 1 hardware DMA ring (keep Channel 0 +0x08/+0x14/+0x18 untouched!) */
    REG32(base + 0x20u) = 0x55aau;
    REG32(base + 0x24u) = cfg;
    REG32(base + 0x28u) = len;
    REG32(base + 0x2cu) = IQ_DUMP_DST;
    (void)REG32(base + 0x5cu);
    REG32(base + 0x5cu) = 0u;
    REG32(base + 0x30u) = 1u;
    __asm__ volatile("isb sy\n\tdsb sy\n\t" ::: "memory");
    REG32(base + 0x30u) = 0u;

    /* 3. Enable L1C RXDFE_DUMP_CTRL so L1C sets descriptor +0x9c bit 5 on active RXDFE2/3 */
    REG32(L1C_RXDFE_DUMP_CTL + 0x04u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x08u) = (sf_count & 0xffffu);
    REG32(L1C_RXDFE_DUMP_CTL + 0x0cu) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x10u) = 0u; /* countdown=0, dumped_sf=0 */
    REG32(L1C_RXDFE_DUMP_CTL + 0x14u) = 0u;
    REG32(L1C_RXDFE_DUMP_CTL + 0x20u) = 0u;
    __asm__ volatile("dsb sy\n\t" ::: "memory");
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 1u | (tap << 8) | ((ant_mask & 0xffu) << 16);

    /* 4. Wait until hardware DMA fills full len (wrap or end) or sf_count completes & settles */
    uint32_t st = 0u;
    uint32_t prev_st = 0u;
    uint32_t wrapped = 0u;
    uint32_t settle = 0u;
    for (uint32_t t = 0; t < timeout_ms; t++) {
        st = REG32(base + 0x5cu);
        if (st >= IQ_DUMP_DST) {
            if (prev_st > st) {
                wrapped = 1u;
                break;
            }
            if (st >= IQ_DUMP_DST + len) break;
            if (sf_count != 0xffffu) {
                uint32_t done_sf = (REG32(L1C_RXDFE_DUMP_CTL + 0x10u) >> 16) & 0xffu;
                if (done_sf >= sf_count && st > IQ_DUMP_DST) {
                    if (st == prev_st) {
                        if (++settle >= 3u) break;
                    } else {
                        settle = 0u;
                    }
                }
            }
            prev_st = st;
        }
        VTASK_DELAY(1);
    }

    /* 5. Clean freeze so SHARERAM snapshot is 100% coherent during USB3 readout */
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");

    if (out_st) *out_st = wrapped ? (st | 1u) : st;
    return len;
}

static void odji_sdr_task(void *arg)
{
    (void)arg;
    VTASK_DELAY(1500);
    AP_LOG(4, "[ODJI-AP] task online tick=%u, locating usb0bulk10...\r\n", XTASK_GET_TICK());

    void *dev = NULL;
    for (int i = 0; i < 50 && !dev; i++) {
        dev = DEV_FIND_NAME("usb0bulk10");
        if (!dev) VTASK_DELAY(200);
    }
    if (!dev) {
        AP_LOG(4, "[ODJI-AP] usb0bulk10 not found!\r\n");
        for (;;) VTASK_DELAY(1000);
    }

    uint32_t dev_id = *(uint32_t *)((uint8_t *)dev + 12);
    void *opened = DEV_OPEN_ID(dev_id, 3u);
    if (!opened) {
        AP_LOG(4, "[ODJI-AP] usb0bulk10 open FAILED id=0x%08x\r\n", dev_id);
        for (;;) VTASK_DELAY(1000);
    }
    AP_LOG(4, "[ODJI-AP] usb0bulk10 OPEN OK! dev=%p id=0x%08x base=0x%08x\r\n",
           opened, dev_id, get_live_dump_base());

    for (;;) {
        int n = DEV_READ(opened, 0, g_rx_buf, sizeof(g_rx_buf));
        if (n < 0) {
            VTASK_DELAY(20);
            continue;
        }
        if (n < (int)sizeof(struct odji_req)) {
            continue;
        }

        const struct odji_req *req = (const struct odji_req *)g_rx_buf;
        if (req->magic != ODJI_MAGIC) {
            continue;
        }
        /* F8: any command stops a running CMD_IQ_STREAM_PH worker first (bounded; never runs both at once) */
        if (ph_stop_worker() != 0) {
            AP_LOG(4, "[ODJI-AP] ph worker busy, cmd %u dropped\r\n", req->cmd);
            continue;
        }

        switch (req->cmd) {
        case CMD_PING: {
            uint32_t base = get_live_dump_base();
            uint32_t info[8];
            info[0] = XTASK_GET_TICK();
            info[1] = REG32(base + 0x00u);
            info[2] = REG32(base + 0x24u);
            info[3] = REG32(base + 0x2cu);
            info[4] = REG32(0x52040000u);
            info[5] = REG32(0x5200c000u);
            info[6] = base;
            info[7] = REG32(0x731b6850u); /* verify MPU R12 SHARERAM read! */
            send_rsp(opened, CMD_PING, 0u, info, sizeof(info));
            break;
        }
        case CMD_R32: {
            uint32_t addr  = req->a0 & ~3u;
            uint32_t count = req->a1;
            if (count == 0u) count = 1u;
            if (count > 512u) count = 512u;
            for (uint32_t i = 0; i < count; i++) {
                g_mmio_buf[i] = REG32(addr + i * 4u);
            }
            send_rsp(opened, CMD_R32, 0u, g_mmio_buf, count * 4u);
            break;
        }
        case CMD_W32: {
            uint32_t addr = req->a0 & ~3u;
            if (is_write_forbidden(addr)) {
                uint32_t err = 0xe0000001u;
                send_rsp(opened, CMD_W32, 0xe0000001u, &err, 4u);
                break;
            }
            REG32(addr) = req->a1;
            uint32_t rb = REG32(addr);
            send_rsp(opened, CMD_W32, 0u, &rb, 4u);
            break;
        }
        case CMD_READ_MEM: {
            uint32_t addr = req->a0;
            uint32_t len  = req->a1;
            if (len > IQ_DUMP_MAX) len = IQ_DUMP_MAX;
            send_rsp(opened, CMD_READ_MEM, 0u, (const void *)(uintptr_t)addr, len);
            break;
        }
        case CMD_IQ_CAPTURE: {
            uint32_t st = 0u;
            uint32_t cap_len = run_iq_capture(req->a0, req->a1, req->a2, req->a3, 500u, &st);
            send_rsp(opened, CMD_IQ_CAPTURE, st, (const void *)(uintptr_t)IQ_DUMP_DST, cap_len);
            break;
        }
        case CMD_BENCH_TX: {
            /* Stream a0 total bytes in <=1 MiB chunks strictly inside IQ_DUMP_DST..+IQ_DUMP_MAX (adv25 F4) */
            uint32_t total = req->a0 ? req->a0 : 0x00400000u;
            uint32_t src   = req->a1 ? req->a1 : IQ_DUMP_DST;
            uint32_t t0 = XTASK_GET_TICK();
            struct odji_rsp hdr = { ODJI_MAGIC, CMD_BENCH_TX, t0, total };
            usb_send_all(opened, (const uint8_t *)&hdr, sizeof(hdr));
            uint32_t rem = total;
            while (rem > 0u) {
                uint32_t blk = rem > 0x00100000u ? 0x00100000u : rem;
                if (usb_send_all(opened, (const uint8_t *)(uintptr_t)src, blk) < 0) break;
                rem -= blk;
            }
            break;
        }
        case CMD_IQ_ARM_ONLY: {
            uint32_t st = 0u;
            uint32_t base = get_live_dump_base();
            uint32_t cap_len = run_iq_capture(req->a0, req->a1, req->a2, req->a3, 250u, &st);
            uint32_t res[8];
            res[0] = st;
            res[1] = cap_len;
            res[2] = REG32(base + 0x5cu);
            res[3] = REG32(base + 0x24u);
            res[4] = REG32(IQ_DUMP_DST + 0u);
            res[5] = REG32(IQ_DUMP_DST + 4u);
            res[6] = REG32(IQ_DUMP_DST + 8u);
            res[7] = REG32(IQ_DUMP_DST + 12u);
            send_rsp(opened, CMD_IQ_ARM_ONLY, st, res, sizeof(res));
            break;
        }
        case CMD_W32_BATCH: {
            uint32_t pairs = req->a0;
            if (pairs > 64u) pairs = 64u;
            const uint32_t *kv = (const uint32_t *)(g_rx_buf + sizeof(struct odji_req));
            uint32_t ok = 0u;
            for (uint32_t i = 0; i < pairs; i++) {
                uint32_t a = kv[i * 2u] & ~3u;
                if (is_write_forbidden(a)) continue;
                REG32(a) = kv[i * 2u + 1u];
                ok++;
            }
            send_rsp(opened, CMD_W32_BATCH, ok, NULL, 0u);
            break;
        }
        case CMD_TUNE_5G: {
            uint32_t nf = req->a0 & 0xffffu;
            if (!is_valid_n3_5g_nf(nf)) {
                uint32_t err = 0xe0000002u;
                send_rsp(opened, CMD_TUNE_5G, err, &err, 4u);
                break;
            }
            uint32_t ms = 0u;
            uint32_t cur = tune_5g_sync(nf, &ms);
            uint32_t res[2] = { cur, ms };
            send_rsp(opened, CMD_TUNE_5G, (cur == nf) ? 0u : 0xe0000003u, res, sizeof(res));
            break;
        }
        case CMD_SET_BW: {
            uint32_t bw = req->a0 & 0xffffu;
            if (bw != 4u && bw != 5u) {
                uint32_t err = 0xe0000004u;
                send_rsp(opened, CMD_SET_BW, err, &err, 4u);
                break;
            }
            uint32_t rb = set_bw_code(bw);
            send_rsp(opened, CMD_SET_BW, 0u, &rb, 4u);
            break;
        }
        case CMD_SCAN_CH: {
            /* Fast on-die channel power scan: tune nf (a0) -> capture 2 ms -> compute ANT2 & ANT3 RMS/Peak */
            uint32_t nf = req->a0 & 0xffffu;
            if (!is_valid_n3_5g_nf(nf)) {
                uint32_t err = 0xe0000002u;
                send_rsp(opened, CMD_SCAN_CH, err, &err, 4u);
                break;
            }
            uint32_t lock_ms = 0u;
            uint32_t cur = tune_5g_sync(nf, &lock_ms);
            uint32_t cap_len = req->a1 ? req->a1 : 0x0003c000u; /* 2 ms @ 10 MHz (or 1 ms @ 20 MHz) */
            if (cap_len > 0x000f0000u) cap_len = 0x000f0000u;
            uint32_t st = 0u;
            run_iq_capture(0x00103100u, cap_len, 0x0cu, 2u, 80u, &st);
            uint32_t valid = (st > IQ_DUMP_DST && (st & 1u) == 0u) ? ((st - IQ_DUMP_DST) & ~7u) : cap_len;
            if (valid > cap_len) valid = cap_len;
            uint32_t nsamp = valid / 8u;
            /* Pass 1: mean DC (32-bit safe for up to 16384 samples) */
            if (nsamp > 16384u) nsamp = 16384u;
            int32_t sum_i2 = 0, sum_q2 = 0, sum_i3 = 0, sum_q3 = 0;
            const volatile uint32_t *p = (const volatile uint32_t *)(uintptr_t)IQ_DUMP_DST;
            for (uint32_t k = 0; k < nsamp; k++) {
                uint32_t w2 = p[2u * k];
                uint32_t w3 = p[2u * k + 1u];
                sum_i2 += (int16_t)(w2 & 0xffffu);
                sum_q2 += (int16_t)(w2 >> 16);
                sum_i3 += (int16_t)(w3 & 0xffffu);
                sum_q3 += (int16_t)(w3 >> 16);
            }
            int32_t mi2 = nsamp ? (sum_i2 / (int32_t)nsamp) : 0;
            int32_t mq2 = nsamp ? (sum_q2 / (int32_t)nsamp) : 0;
            int32_t mi3 = nsamp ? (sum_i3 / (int32_t)nsamp) : 0;
            int32_t mq3 = nsamp ? (sum_q3 / (int32_t)nsamp) : 0;
            /* Pass 2: AC power + peak (32-bit scaled to avoid libgcc uldivmod) */
            uint32_t acc2_hi = 0, acc3_hi = 0;
            uint32_t pk2 = 0, pk3 = 0;
            for (uint32_t k = 0; k < nsamp; k++) {
                uint32_t w2 = p[2u * k];
                uint32_t w3 = p[2u * k + 1u];
                int32_t di2 = (int16_t)(w2 & 0xffffu) - mi2;
                int32_t dq2 = (int16_t)(w2 >> 16)     - mq2;
                int32_t di3 = (int16_t)(w3 & 0xffffu) - mi3;
                int32_t dq3 = (int16_t)(w3 >> 16)     - mq3;
                uint32_t e2 = (uint32_t)(di2 * di2 + dq2 * dq2);
                uint32_t e3 = (uint32_t)(di3 * di3 + dq3 * dq3);
                acc2_hi += (e2 + 8u) >> 4; /* scaled by 1/16 -> fits easily in u32 */
                acc3_hi += (e3 + 8u) >> 4;
                if (e2 > pk2) pk2 = e2;
                if (e3 > pk3) pk3 = e3;
            }
            /* rms_x100 = sqrt((mean_e) * 10000) = 4 * sqrt((acc_hi * 10000) / nsamp) */
            uint32_t m2 = nsamp ? ((acc2_hi / nsamp) * 10000u + ((acc2_hi % nsamp) * 10000u) / nsamp) : 0u;
            uint32_t m3 = nsamp ? ((acc3_hi / nsamp) * 10000u + ((acc3_hi % nsamp) * 10000u) / nsamp) : 0u;
            uint32_t rms2_x100 = 4u * isqrt32(m2);
            uint32_t rms3_x100 = 4u * isqrt32(m3);
            uint32_t res[8] = {
                cur, lock_ms, nsamp, st,
                rms2_x100, isqrt32(pk2),
                rms3_x100, isqrt32(pk3)
            };
            send_rsp(opened, CMD_SCAN_CH, (cur == nf) ? 0u : 0xe0000003u, res, sizeof(res));
            break;
        }
        case CMD_IQ_STREAM_I8: {
            run_iq_stream_i8(opened, req->a0, req->a1, req->a2, req->a3);
            break;
        }
        case CMD_IQ_STREAM_RAW: {
            run_iq_stream_raw(opened, req->a0, req->a1, req->a2, req->a3);
            break;
        }
        case CMD_RESTORE_DIGITAL: {
            restore_digital_stock();
            uint32_t ok = REG32(L1C_SCAN_BW);
            send_rsp(opened, CMD_RESTORE_DIGITAL, 0u, &ok, 4u);
            break;
        }
        case CMD_IQ_DEMOD_S8: {
            run_iq_demod_s8(opened, req->a0, req->a1, req->a2, req->a3);
            break;
        }
        case CMD_IQ_STREAM_PH: {
            /* Worker task by default: this task returns to DEV_READ, so any new command ends the stream.
               AP_PH_FLAG_INLINE runs it here, 1..AP_PH_INLINE_MAX records. No fallback from one to the other:
               a bad a2, a bad inline count or a failed task create gives the trailer with an error status. */
            const uint32_t a[4] = { req->a0, req->a1, req->a2, req->a3 };
            uint32_t inl = (req->a3 & AP_PH_FLAG_INLINE) ? 1u : 0u, st = 0u;
            if (!apk_bw_ok(req->a2)) st = AP_PH_ST_BAD_BW;
            else if (inl && !apk_inline_ok(req->a0)) st = AP_PH_ST_INLINE_N;
            else if (!inl && ph_start_worker(opened, req) != 0) st = AP_PH_ST_NO_WORKER;
            if (st) ph_reject(opened, a, inl, st);
            else if (inl) run_iq_stream_ph(opened, a, 1u);
            break;
        }
        case CMD_AP_BENCH: {
            run_ap_bench(opened, req->a0, req->a1, req->a2);
            break;
        }
        case CMD_AP_PROBE: {
            run_ap_probe(opened, req->a0, req->a1, req->a2);
            break;
        }
        default:
            send_rsp(opened, req->cmd, 0xdead0001u, NULL, 0u);
            break;
        }
    }
}

__attribute__((section(".text.entry")))
int odji_omc_hook(void)
{
    /* Map SHARERAM 0x73000000..0x733fffff RW via unused MPU region R12 */
    map_shareram_mpu_r12();

    /* Zero .bss in already-RW former LK SRAM (0x61180000, MPU R4) */
    extern uint32_t __bss_start, __bss_end;
    for (uint32_t *p = &__bss_start; p < &__bss_end; p++) {
        *p = 0u;
    }

    int ret = STOCK_OMC_INIT();

    struct kal_task_attr attr;
    attr.name       = "odji_sdr";
    attr.stack_buf  = NULL;
    attr.stack_size = 0x1000u;
    attr.priority   = 0x1au;
    attr.flags      = 0u;
    attr.entry      = odji_sdr_task;
    attr.arg        = NULL;
    attr.rsv[0]     = 0u;
    attr.rsv[1]     = 0u;
    attr.rsv[2]     = 0u;

    int rc = KAL_TASK_CREATE(&g_task_handle, &attr);
    AP_LOG(4, "[ODJI-AP] omc_hook ret=%d task_rc=%d handle=%p\r\n", ret, rc, g_task_handle);
    return ret;
}
