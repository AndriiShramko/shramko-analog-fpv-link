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
#define APK_NOINLINE __attribute__((noinline))
#define HK_COLD __attribute__((minsize))   /* round 6: commands and bench code for size (kernels stay -Os) */
#define APK_COLD HK_COLD                   /* round 12: per-record time-model helpers of ap_ph_kernel.h */
/* Margin plan step 0 (2026-12-09): the FM live path (folded 4 KiB / LUT16 tables, fmk kernels) and its bench rows
   (kern[0..6], [10], [11], record loops [0..1]) only with -DAP_HOOK_FM. The default live hook streams ABS8 and
   ABS8-D2 only; an FM request (no a3 0x2000 / 0x4000) gets the trailer status AP_PH_ST_FM_OFF, nothing is sent. */
#ifndef AP_HOOK_FM
#define APK_NO_FM 1
#endif
#include "stream/ap_ph_kernel.h"
#include "stream/ap_fast.h"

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

static HK_COLD void restore_digital_stock(void)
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

static HK_COLD uint32_t tune_5g_sync(uint32_t nf, uint32_t *out_ms)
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
static HK_COLD void run_iq_stream_i8(void *dev, uint32_t ant_sel, uint32_t decim,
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
static HK_COLD void run_iq_demod_s8(void *dev, uint32_t total_out_bytes, uint32_t ant_mask,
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
static HK_COLD void run_iq_stream_raw(void *dev, uint32_t total_out_bytes, uint32_t ant_mask,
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

static uint32_t g_dw_calls;   /* round 7: DEV_WRITE calls made by usb_send_all (bench v5 E1 per-call count) */
static int usb_send_all(void *dev, const uint8_t *src, uint32_t len)
{
    uint32_t sent = 0;
    uint32_t retries = 0;
    while (sent < len) {
        uint32_t chunk = len - sent;
        if (chunk > 65536u) chunk = 65536u;
        g_dw_calls++;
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

/*
 * Speed round (2026-12-09): HOOK_RAM costs ~32 cycles per LDR (caches off). The stream's table is the folded const
 * fmk_fold_tab (4 KiB, .rodata in ITCM). Round 4: the link-time DTCM builds (0x200c0000) are gone - that address
 * is past the 640 KiB of physical DTCM (writes dropped, reads 0; stream/ap_fast.h). The 16 KiB table and the LDM
 * staging live in a run-time "fast region" g_fast: HOOK_RAM by default, or a DTCM range given by CMD_AP_FAST after
 * a write-readback check, repeated at the start of every stream/bench and zeroed at its end. Records always live in
 * HOOK_RAM (g_ph_buf = g_stream_buf), so DEV_WRITE never reads TCM.
 */
#ifdef APK_NO_FM   /* margin step 0: no LUT16 in the default region (16 KiB of .bss back for the step 1-3 data) */
#define HK_FAST_RAM_BYTES (((uint32_t)__builtin_offsetof(apk_fast_t, lut) + 7u) & ~7u)
#else
#define HK_FAST_RAM_BYTES APK_FAST_RAM_BYTES
#endif
static uint32_t g_fast_ram_w[HK_FAST_RAM_BYTES / 4u] __attribute__((aligned(8)));  /* default region: head (+ LUT16) */
#define G_FAST_RAM ((apk_fast_t *)(void *)g_fast_ram_w)  /* round 6: no a8/ob in HOOK_RAM (stream/ap_fast.h) */
static apk_fast_t *g_fast;                       /* set to G_FAST_RAM at entry (no .data section) */
#define g_lut   (g_fast->lut)                   /* 16 KiB atan2 table, built once per region (AP_PH_FLAG_LUT16 / bench) */
#define g_stage (g_fast->stage)                 /* LDM staging, 2 KiB */
static uint32_t   g_lut_ok;
static uint32_t   g_tv[2u * APK_TV_STEPS];      /* PH_FLAG_TESTVEC vector, 32 KiB (HOOK_RAM: as slow as the ring) */
#define g_ph_buf g_stream_buf                   /* CMD_IQ_STREAM_PH record buffers (2 x 32 KiB), always HOOK_RAM */
/* bench and probe replies never live at the same time (both run in the command task, one command at a time); the
 * overlay keeps the default .bss inside the range the lead proved unused (..0x6119de54, ap_build.sh checks it) */
static union { ap_bench_t bench; ap_probe_t probe; ap_armdiag_t armdiag; } g_bp;   /* round 10: + CMD_AP_ARMDIAG */
#define g_armdiag g_bp.armdiag
#define g_bench g_bp.bench
#define g_probe g_bp.probe
static uint32_t   g_cyc_src, g_tm_demcr, g_tm_ctrl, g_tm_unlocked, g_tm_active;

typedef struct {
    uint32_t dump_base, base, len;
    apk_trk_t t;                  /* producer tracker (stream/ap_ph_kernel.h): wr_idx, last_off, laps, cps256 */
} ph_ring_t;

static ph_ring_t  g_ring;
#define g_apk   (g_fast->apk)                   /* round 5: lane state lives in the fast region too */
#define g_sel   (g_fast->sel)
static uint32_t   g_lut_crc;                    /* apk_crc32 of g_lut after the build (AP_PH_FLAG_LUT16) */
static uint32_t   g_a8_ok, g_a8_crc;            /* round 6: folded ABS8 table built (shares the bytes of g_lut) */
#ifdef AP_HOOK_FM
static HK_COLD void tab_lut(void)
{
    if (g_lut_ok) return;
    fmk_lut_build(g_lut, APK_FULL_SCALE); g_lut_ok = 1u; g_a8_ok = 0u; g_lut_crc = apk_crc32(g_lut, FMK_LUT_SIZE);
}
#endif
static HK_COLD void tab_a8(void)   /* TCM fast region only */
{
    if (g_a8_ok) return;
    abs8_fold_build(g_fast->a8); g_a8_ok = 1u; g_lut_ok = 0u; g_a8_crc = apk_crc32(g_fast->a8, ABS8_FOLD_SIZE);
}
static uint32_t   g_itcm_mapped;

/* Round 5: map the ITCM fast window 0x57000..0x5ffff RW/XN with MPU R13 + R14 (stream/ap_fast.h). Both were 0 in the
   lead's MPU dump (laneB-hw/b4_mpu.txt); R12 is ours too. Idempotent. */
static void map_itcm_fast_mpu(void)
{
    if (g_itcm_mapped) return;
    __asm__ volatile("dsb sy" ::: "memory");
    REG32(MPU_RNR) = 13u; REG32(MPU_RBAR) = AP_ITCM_R13_RBAR; REG32(MPU_RASR) = AP_ITCM_R13_RASR;
    REG32(MPU_RNR) = 14u; REG32(MPU_RBAR) = AP_ITCM_R14_RBAR; REG32(MPU_RASR) = AP_ITCM_R14_RASR;
    __asm__ volatile("dsb sy\n\tisb sy\n\t" ::: "memory");
    g_itcm_mapped = 1u;
}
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

/* Arm the continuous RXDFE dump (post-filter tap), same sequence as run_iq_demod_s8. Round 9: split into the stop
   (ph_dma_halt) and the start (ph_dma_go) so AP_PH_FLAG_ARM2 can hold the stop across a tick; ph_dma_arm() is the two
   back to back, the round-8 write sequence unchanged. */
static inline void ph_dma_halt(uint32_t base)
{
    REG32(L1C_RXDFE_DUMP_CTL + 0x00u) = 0u;
    REG32(base + 0x38u) = 1u;
    dsb_isb();
}

static inline void ph_dma_go(uint32_t base, uint32_t ring_base, uint32_t ring_len, uint32_t ant_mask)
{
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

static void ph_dma_arm(uint32_t base, uint32_t ring_base, uint32_t ring_len, uint32_t ant_mask)
{
    ph_dma_halt(base);
    ph_dma_go(base, ring_base, ring_len, ant_mask);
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
    if (r->t.learn) r->t.nf = REG32(L1C_RF_CUR_NF);         /* round 12 (X2 v2): the rate key with the reading */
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

/* Round 9 (AP_PH_FLAG_ARM2): the register side of apk_arm2() (stream/ap_ph_kernel.h, host test T11). Settle gap after
   free-visor (mojavemesa-lgtm, sim/patches/03 + cs_arm_hw, GPL-3.0-or-later): idea and register facts only, no code
   copied. Reads only besides ph_dma_halt/ph_dma_go (the round-8 writes): DUMP_CTL, DUMP_CTL + 0x10, base + 0x5c,
   CUR_NF. */
typedef struct { ph_ring_t *r; uint32_t base, ant_mask, rate_khz, tick_cyc, stoppable, learn; } ph_arm_ctx_t;
static HK_COLD void ha_halt(void *c) { ph_dma_halt(((ph_arm_ctx_t *)c)->base); }
static HK_COLD void ha_go(void *c)
{
    const ph_arm_ctx_t *x = (const ph_arm_ctx_t *)c;
    ph_dma_go(x->base, x->r->base, x->r->len, x->ant_mask);
}
static HK_COLD int ha_in_ring(void *c)
{
    const ph_arm_ctx_t *x = (const ph_arm_ctx_t *)c;
    const uint32_t wr = REG32(x->base + 0x5cu);
    return wr >= x->r->base && wr < x->r->base + x->r->len;
}
static HK_COLD void ha_sleep(void *c, uint32_t n) { (void)c; VTASK_DELAY(n); }
static HK_COLD uint32_t ha_tick(void *c) { (void)c; return XTASK_GET_TICK(); }
static HK_COLD uint32_t ha_cycles(void *c) { (void)c; return cyc_now(); }
static HK_COLD uint32_t ha_stop(void *c) { return ((ph_arm_ctx_t *)c)->stoppable ? g_ph_stop : 0u; }
/* Tracker probe: a quarter tick of pointer readings per tick (the stream's read pattern, ~25 % CPU, never starves the
   stock tasks), `ticks` ticks; rejects (ahead of the clock) + readings outside the ring. */
static HK_COLD uint32_t ha_probe(void *c, uint32_t ticks, uint32_t *reads)
{
    ph_arm_ctx_t *x = (ph_arm_ctx_t *)c;
    ph_ring_t *r = x->r;
    if (ph_ring_start(r, x->rate_khz) != 0) { *reads = 0u; return 1u; }
    if (x->tick_cyc) r->t.cps256 = (x->tick_cyc << 8) / x->rate_khz;
    r->t.learn = x->learn;                       /* round 12 (X2 v2): learn NF -> rate, the clock check unchanged */
    const uint32_t spin = (x->tick_cyc ? x->tick_cyc : 624000u) >> 2, t0 = XTASK_GET_TICK();
    uint32_t outs = 0u, n = 0u;
    while (XTASK_GET_TICK() - t0 < ticks) {
        const uint32_t c0 = cyc_now();
        uint32_t k = 0u;
        do { if (ph_track(r) != 0) outs++; n++; } while (cyc_now() - c0 < spin && ++k < 4096u);
        VTASK_DELAY(1);
    }
    *reads = n;
    return r->t.rejects + outs;
}
static HK_COLD void ha_diag(void *c, ap_ph_end_t *e, uint32_t after)
{
    const ph_arm_ctx_t *x = (const ph_arm_ctx_t *)c;
    if (!after) {
        e->arm_dump_base = x->base; e->arm_ctl_found = REG32(L1C_RXDFE_DUMP_CTL); e->arm_nf_found = REG32(L1C_RF_CUR_NF);
        return;
    }
    e->arm_ctl_last = REG32(L1C_RXDFE_DUMP_CTL); e->arm_cnt_last = REG32(L1C_RXDFE_DUMP_CTL + 0x10u);
    e->arm_wp_last = REG32(x->base + 0x5cu); e->arm_nf_last = REG32(L1C_RF_CUR_NF);
}
static HK_COLD int ph_arm2(ph_ring_t *r, uint32_t base, uint32_t ant_mask, ap_ph_end_t *e, uint32_t stoppable,
                           uint32_t hold0, uint32_t learn)
{
    ph_arm_ctx_t ax = { r, base, ant_mask, e->rate_khz, e->tick_cyc, stoppable, learn };
    const apk_arm_io_t aio = { &ax, ha_halt, ha_go, ha_in_ring, ha_sleep, ha_tick, ha_cycles, ha_stop, ha_probe, ha_diag,
                               hold0 };
    return apk_arm2(&aio, e);
}

/* CMD_AP_ARMDIAG (round 10, stream/ap_bench.h): GOOD / BAD / NOSTART in ~0.5 s after a bring-up. Writes only the
   stream's own arm (set_bw_code(4), ph_dma_halt, ph_dma_go, ph_dma_stop); a1 > 0 holds the stop a1 ticks (corrective
   test without a bring-up); AP_AD_NOARM writes nothing. */
static void bw_slots_read(uint32_t out[4]);
static HK_COLD void run_ap_armdiag(void *dev, uint32_t ant, uint32_t hold, uint32_t ticks, uint32_t fl)
{
    ap_armdiag_t *g = &g_armdiag;
    zero_words(g, sizeof(*g));
    if (!ant) ant = 0x0cu;
    if (!ticks) ticks = AP_AD_TICKS_DEF;
    g->magic = AP_ARMDIAG_MAGIC; g->ant_mask = ant; g->hold_ticks = hold; g->probe_ticks = ticks; g->flags = fl;
    if (hold > AP_AD_HOLD_MAX || ticks > AP_AD_TICKS_MAX || (ant & ~0xffu)) {
        g->status = 0xe0000005u;
        send_rsp(dev, CMD_AP_ARMDIAG, g->status, g, sizeof(*g));
        return;
    }
    timer_begin(0u);
    const uint32_t rvr = REG32(SYST_RVR) & 0x00ffffffu, tick_cyc = ((REG32(SYST_CSR) & 4u) && rvr) ? rvr + 1u : 624000u;
    const uint32_t base = get_live_dump_base(), rb = AP_RING_OLD_BASE, rl = AP_RING_OLD_LEN;
    g->base = base;
    g->ctl_found = REG32(L1C_RXDFE_DUMP_CTL); g->cnt_found = REG32(L1C_RXDFE_DUMP_CTL + 0x10u);
    g->wp_found = REG32(base + 0x5cu); g->nf_found = REG32(L1C_RF_CUR_NF);
    bw_slots_read(g->slot_found);
    if (!(fl & AP_AD_NOARM)) {
        if (!(fl & AP_AD_NOBW)) { (void)set_bw_code(4u); g->bw_written = 4u; }
        ph_dma_halt(base);
        const uint32_t c0 = cyc_now();
        if (hold) VTASK_DELAY(hold);
        g->hold_cyc = cyc_now() - c0;
        ph_dma_go(base, rb, rl, ant);
    }
    const uint32_t t0 = XTASK_GET_TICK();
    uint32_t in = 0u;
    for (;;) {
        const uint32_t wr = REG32(base + 0x5cu);
        if (wr >= rb && wr < rb + rl) { in = 1u; break; }
        if (XTASK_GET_TICK() - t0 >= AP_AD_WAIT) break;
        VTASK_DELAY(1);
    }
    g->start_ticks = in ? XTASK_GET_TICK() - t0 : 0xffffffffu;
    apk_diag_start(&g->d, rl >> 3, tick_cyc, 15360u);
    for (uint32_t k = 0; in && k <= ticks; k++) {
        const uint32_t wr = REG32(base + 0x5cu), c = cyc_now(), nf = REG32(L1C_RF_CUR_NF);
        const int inr = wr >= rb && wr < rb + rl;
        const uint32_t off = inr ? (wr - rb) >> 3 : 0u, cls = apk_diag_note(&g->d, inr, off, c, nf);
        int32_t *o = (cls == AP_DC_X2) ? g->corr_x2 : (cls == AP_DC_X1) ? g->corr_x1 : NULL;
        if (o && !o[0]) apk_diag_corr((const uint32_t *)(uintptr_t)rb, rl >> 3, off, AP_AD_CORR_N, o);
        if (k < ticks) VTASK_DELAY(1);
    }
    g->ctl_last = REG32(L1C_RXDFE_DUMP_CTL); g->cnt_last = REG32(L1C_RXDFE_DUMP_CTL + 0x10u);
    g->wp_last = REG32(base + 0x5cu); g->nf_last = REG32(L1C_RF_CUR_NF);
    bw_slots_read(g->slot_last);
    if (!(fl & AP_AD_NOARM)) ph_dma_stop(base);
    timer_end();
    g->verdict = apk_diag_verdict(&g->d, in);
    send_rsp(dev, CMD_AP_ARMDIAG, 0u, g, sizeof(*g));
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
static void hk_yield0(void *c) { (void)c; VTASK_DELAY(0); }   /* round 7: AP_PH_FLAG_YIELD0 (bench v5 row a times it) */
static uint32_t hk_tick(void *c) { (void)c; return XTASK_GET_TICK(); }
static uint32_t hk_cycles(void *c) { (void)c; return cyc_now(); }
static uint32_t hk_stop(void *c) { return ((ph_ctx_t *)c)->stoppable ? g_ph_stop : 0u; }

/* Round 4: the fast region (stream/ap_fast.h). Accessors for apk_mem_check on the real memory. */
static uint32_t hk_mrd(void *c, uint32_t i) { return ((volatile uint32_t *)c)[i]; }
static void hk_mwr(void *c, uint32_t i, uint32_t v) { ((volatile uint32_t *)c)[i] = v; }
static void hk_mwr8(void *c, uint32_t b, uint32_t v) { ((volatile uint8_t *)c)[b] = (uint8_t)v; }
static void hk_msync(void *c) { (void)c; dsb_isb(); }

/* Zero read + write-readback check of a candidate region; 0 or an AP_FAST_ST_* status (region zero again on 0). */
static uint32_t fast_check(apk_fast_t *f, apk_mem_res_t *r)
{
    const apk_mem_io_t m = { hk_mrd, hk_mwr, hk_mwr8, hk_msync, f };
    return apk_mem_check(&m, (uint32_t)(sizeof(apk_fast_t) >> 2), r);
}

/* Start of a stream/bench: a DTCM fast region must still read zero and pass the write check, else it is dropped
   (back to HOOK_RAM) and the caller refuses (stream) or flags it (bench). The table is rebuilt per command there. */
static uint32_t fast_begin(void)
{
    if (g_fast == G_FAST_RAM) return 0u;
    apk_mem_res_t r;
    g_lut_ok = 0u; g_a8_ok = 0u;
    uint32_t st = fast_check(g_fast, &r);
    if (st) g_fast = G_FAST_RAM;
    return st;
}

/* End of a stream/bench: leave a DTCM fast region zero, as found. */
static void fast_end(void)
{
    if (g_fast == G_FAST_RAM) return;
    zero_words(g_fast, sizeof(apk_fast_t));
    g_lut_ok = 0u; g_a8_ok = 0u;
}

/* CMD_AP_FAST: choose the fast region (stream/ap_fast.h). */
static HK_COLD void run_ap_fast(void *dev, uint32_t base, uint32_t ms)
{
    static ap_fast_t fr;
    apk_mem_res_t r;
    zero_words(&fr, sizeof(fr));
    zero_words(&r, sizeof(r));
    r.first_bad = 0xffffffffu;
    fr.magic = AP_FAST_MAGIC; fr.base = base; fr.bytes = (uint32_t)sizeof(apk_fast_t); fr.ms = ms;
    uint32_t st = apk_fast_range_ok(base, ms);
    if (!st && base == 0u) { fast_end(); g_fast = G_FAST_RAM; g_lut_ok = 0u; g_a8_ok = 0u; }
    else if (!st) {
        apk_fast_t *f = (apk_fast_t *)(uintptr_t)base;
        const apk_mem_io_t m = { hk_mrd, hk_mwr, hk_mwr8, hk_msync, f };
        const uint32_t itcm = apk_fast_is_itcm(base) ? 1u : 0u, words = (uint32_t)(sizeof(apk_fast_t) >> 2);
        if (itcm) map_itcm_fast_mpu();       /* R0 makes ITCM read-only: writes need R13/R14 first */
        if (f != g_fast && !itcm) {          /* a region in use is zeroed between commands; a new one is read twice */
            st = apk_mem_zero(&m, words, &r);
            if (!st && ms) VTASK_DELAY(ms);
        }
        if (!st) {
            timer_begin(0u);
            uint32_t c0 = cyc_now();
            /* ITCM first claim: noise expected (round 5), write-readback only; afterwards it is zero like DTCM */
            st = (itcm && f != g_fast) ? apk_mem_claim(&m, words, &r) : fast_check(f, &r);
            fr.check_cyc = cyc_now() - c0;
            timer_end();
        }
        if (!st) { g_fast = f; g_lut_ok = 0u; g_a8_ok = 0u; }
    }
    fr.status = st; fr.active = (g_fast == G_FAST_RAM) ? 0u : (uint32_t)(uintptr_t)g_fast;
    fr.words = r.words; fr.nonzero = r.nonzero; fr.rw_bad = r.rw_bad; fr.sub_bad = r.sub_bad;
    fr.first_bad = r.first_bad; fr.first_val = r.first_val; fr.first_exp = r.first_exp;
    send_rsp(dev, CMD_AP_FAST, st, &fr, sizeof(fr));
}

/* Reject a CMD_IQ_STREAM_PH: the trailer with an error status, no record, nothing written. */
static HK_COLD void ph_reject(void *dev, const uint32_t a[4], uint32_t mode, uint32_t status)
{
    ph_ctx_t cx = { &g_ring, dev, 0u };
    const apk_io_t io = { &cx, hk_track, hk_write, hk_sleep1, hk_tick, hk_cycles, hk_stop, NULL, NULL };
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
/* round 11: HK_COLD (minsize) for space: setup + the inlined per-record loop; the per-sample kernels are the noinline
   -Os apk_record_x / apk_chunk_x, unchanged */
static HK_COLD void run_iq_stream_ph(void *dev, const uint32_t a[4], uint32_t inl)
{
    ph_ring_t *r = &g_ring;
    ap_ph_end_t *e = &g_ph_end;
    const uint32_t chunks = a[0], ant_mask = a[1] ? a[1] : 0x04u, bw_code = a[2], flags = a[3];
    ph_ctx_t cx = { r, dev, inl ? 0u : 1u };
    const apk_io_t io = { &cx, hk_track, hk_write, hk_sleep1, hk_tick, hk_cycles, hk_stop, hk_yield0, &r->t };
    uint32_t base = 0u, steps = APK_TV_STEPS;
    const uint32_t *ring = g_tv;
    apk_cfg_t cf;

    zero_words(e, sizeof(*e));
    e->mode = inl; e->a0 = chunks; e->a1 = a[1]; e->a2 = bw_code; e->a3 = flags;
    e->cmds_dropped = g_ph_dropped;
    bw_slots_read(e->bw_found);
    e->rate_khz = apk_rate_khz(bw_code ? bw_code : 4u);   /* round 6: a2 = 0 writes bw 4 (live) */
    apk_cfg_init(&cf, chunks, ant_mask, flags, e->rate_khz, inl);
    /* round 8 step 2: YIELD0 only with ABS8-D2 until hardware proves other formats (r6: ABS8 + YIELD0 reset) */
    if (AP_PH_Y0_REFUSED(flags)) { e->reason = AP_PH_END_REJECT; apk_send_end(&io, e, 0u, AP_PH_ST_Y0_FMT); return; }
    { const uint32_t rvr = REG32(SYST_RVR) & 0x00ffffffu;                 /* round 8: cycles per tick (SysTick) */
      e->tick_cyc = ((REG32(SYST_CSR) & 4u) && rvr) ? rvr + 1u : 0u; }
    zero_words(&g_apk, sizeof(g_apk));
    zero_words(&g_sel, sizeof(g_sel));
    if (fast_begin() != 0u) { e->reason = AP_PH_END_REJECT; apk_send_end(&io, e, 0u, AP_PH_ST_FAST_BAD); return; }
    if (cf.abs8 && g_fast == G_FAST_RAM) { e->reason = AP_PH_END_REJECT; apk_send_end(&io, e, 0u, AP_PH_ST_ABS8_FAST); return; }
    timer_begin((flags & AP_PH_FLAG_DWT_UNLOCK) ? 1u : 0u);
    /* table: the folded const one in ITCM (lut == NULL), or the old 16 KiB RAM table with AP_PH_FLAG_LUT16 (A/B) */
    const int8_t *lut = NULL;
#ifndef AP_HOOK_FM
    if (!cf.abs8) { timer_end(); fast_end(); e->reason = AP_PH_END_REJECT; apk_send_end(&io, e, 0u, AP_PH_ST_FM_OFF); return; }
#endif
    if (cf.abs8) { tab_a8(); cf.a8 = g_fast->a8; }                       /* round 6: ABS8 / ABS8-D2 */
#ifdef AP_HOOK_FM
    else if (flags & AP_PH_FLAG_LUT16) { tab_lut(); lut = g_lut; }
#endif
    if (g_fast != G_FAST_RAM && !(flags & AP_PH_FLAG_DIRECT)) cf.ob = g_fast->ob;   /* build in TCM, burst-copy */
    uint32_t end_st = 0u;
    if (!cf.live) {
        apk_tv_gen(g_tv, APK_TV_STEPS);
    } else {
        base = get_live_dump_base();
        { const uint32_t bw = bw_code ? bw_code : 4u; (void)set_bw_code(bw); e->bw_written = bw; }   /* 3 or 4 */
        r->dump_base = base;
        apk_ring_sel(flags, &r->base, &r->len);                           /* round 13: G2 > RING_C > old */
        apk_nf_reset(&r->t);                                               /* round 12: a new NF -> rate map */
        if (flags & AP_PH_FLAG_ARM2) {                                     /* round 9: mute-lock arming */
            const int ar = ph_arm2(r, base, ant_mask, e, cx.stoppable, (flags & AP_PH_FLAG_ARM2_LONG) ? APK_ARM2_LONG : 0u,
                             cf.x2);
            if (ar != 0) { e->reason = (ar == -2) ? AP_PH_END_STOP : AP_PH_END_NOSTART; goto end_ph; }
        } else {
            ph_dma_arm(base, r->base, r->len, ant_mask);
        }
        if (ph_ring_start(r, e->rate_khz) != 0) {
            e->reason = AP_PH_END_NOSTART;
            goto end_ph;
        }
        /* round 8 step 1: the tracker's clock comes from SysTick (reload + 1 = cycles per 1 ms tick), not from the
           ring: r6 d2_old measured 30736 steps in 624381 cyc (a pointer glitch) and ran with cps256 5203 = 2x */
        if (e->tick_cyc) r->t.cps256 = (e->tick_cyc << 8) / e->rate_khz;
        if (cf.x2) { r->t.nf = REG32(L1C_RF_CUR_NF); apk_trk_adapt(&r->t, cf.x2m); }   /* round 11/12: AP_PH_FLAG_X2 */
        uint32_t cs = 0u, cc = ph_ring_measure(r, 2u * PH_CHUNK_SAMPLES, 30u, &cs);
        if (!e->tick_cyc && cc && cs >= 256u) r->t.cps256 = cc / (cs >> 8);
        e->meas_steps = cs; e->meas_cyc = cc;                              /* round 6: the step rate in use */
        ring = (const uint32_t *)(uintptr_t)r->base;
        steps = r->t.steps;
    }
    apk_run(&cf, &io, e, &g_apk, &g_sel, ring, steps, g_ph_buf, g_stage, lut);
    if (cf.live) { e->lap_est = r->t.lap_est; e->cps256 = r->t.cps256; e->trk_rejects = r->t.rejects; }
end_ph:
    if (cf.live) ph_dma_stop(base);
    timer_end();
    /* round 5: end-of-stream CRC of the 16 KiB table (catches anyone else writing the fast region during the stream) */
    if (lut && apk_crc32(g_lut, FMK_LUT_SIZE) != g_lut_crc) end_st = AP_PH_ST_TABLE_CRC;
    if (cf.a8 && apk_crc32(cf.a8, ABS8_FOLD_SIZE) != g_a8_crc) end_st = AP_PH_ST_TABLE_CRC;
    fast_end();
    apk_send_end(&io, e, cf.live, end_st);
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
static HK_COLD uint32_t bench_rd(uint32_t addr, uint32_t bytes, uint32_t kind)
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

static HK_COLD uint32_t bench_rd_best(uint32_t addr, uint32_t kind)
{
    uint32_t best = 0xffffffffu;
    for (uint32_t i = 0; i < 3u; i++) {
        uint32_t c = bench_rd(addr, AP_BENCH_RD_BYTES, kind);
        if (c < best) best = c;
    }
    return best;
}

/* Speed round: memory region of a pointer (ap_bench.h AP_KX_R_*) */
static HK_COLD uint32_t mem_region(const void *p)
{
    uint32_t a = (uint32_t)(uintptr_t)p >> 24;
    return (a == 0x61u) ? AP_KX_R_RAM : (a == 0x20u) ? AP_KX_R_DTCM : (a == 0x00u) ? AP_KX_R_ITCM
         : (a == 0x73u) ? AP_KX_R_SHARE : AP_KX_R_OTHER;
}

static HK_COLD uint32_t kx_layout(const int8_t *lut, const uint32_t *in, uint32_t qmask, const uint32_t *stg, const uint8_t *rec,
                          const apk_kc_t *kc)
{
    const uint32_t a8 = (kc && kc->a8) ? kc->abs8 : 0u;
#ifdef AP_HOOK_FM
    const void *tab = a8 ? (const void *)kc->a8 : lut ? (const void *)lut : (const void *)fmk_fold_tab;
#else
    const void *tab = a8 ? (const void *)kc->a8 : (const void *)lut;
#endif
    return ((lut && !a8) ? AP_KX_LUT16 : 0u) | (a8 ? AP_KX_ABS8 : 0u) | ((a8 == 2u) ? AP_KX_D2 : 0u)
         | ((kc && kc->ob) ? AP_KX_OB : 0u) | (mem_region(tab) << 4)
         | (mem_region(stg) << 8) | (mem_region(rec) << 12) | (mem_region(in) << 16) | ((qmask & 2u) ? AP_KX_Q2 : 0u);
}

/* One kernel matrix entry: one PH_CHUNK_SAMPLES record (staging + discriminator + quality) from `in`. */
static HK_COLD void bench_kx(ap_bench_t *b, const int8_t *lut, const uint32_t *in, uint32_t steps, uint32_t off,
                     uint32_t qmask, uint32_t *stg, uint8_t *rec, const apk_kc_t *kc)
{
    if (b->kx_n >= AP_BENCH_KX_N) return;
    zero_words(&g_apk, sizeof(g_apk));
    uint32_t c0 = cyc_now();
    apk_record_x(&g_apk, (ph_hdr_t *)(void *)rec, (int8_t *)(rec + sizeof(ph_hdr_t)), in, steps, off, 0u,
                 PH_CHUNK_SAMPLES, 0u, 0u, qmask, 0u, 0u, stg, lut, kc);
    uint32_t c = cyc_now() - c0;
    b->kx_id[b->kx_n] = kx_layout(lut, in, qmask, stg, rec, kc);
    b->kx_cyc[b->kx_n++] = c;
}

/*
 * Round 6 spinner (brief step 3): does DEV_WRITE hold the CPU or wait for DMA? A task one priority step from the
 * command task counts while it runs (2 ms windows, then VTASK_DELAY(1), so it never starves anyone). Idle window: we
 * sleep 20 ticks (its full rate); busy control: we spin 20 ticks (~0 if it is below us); then the DEV_WRITE sweep
 * 4..32 KiB x AP_BENCH_SW_REPS from HOOK_RAM. Counts during a write ~ idle rate x write cycles = the CPU was free.
 */
static volatile uint32_t g_spin_cnt, g_spin_run, g_spin_lim;
static void *g_spin_task;
static void spin_task(void *arg)
{
    (void)arg;
    for (;;) {
        if (g_spin_run) {
            uint32_t c = g_spin_cnt;
            const uint32_t t0 = cyc_now(), lim = g_spin_lim;
            while (cyc_now() - t0 < lim) { c++; g_spin_cnt = c; }
        }
        VTASK_DELAY(1);
    }
}

static HK_COLD void bench_spin(void *dev, ap_bench_t *b, uint32_t cpt)
{
    if (!g_spin_task) {
        struct kal_task_attr attr;
        attr.name = "odji_spin"; attr.stack_buf = NULL; attr.stack_size = 0x400u; attr.priority = AP_SPIN_PRIO;
        attr.flags = 0u; attr.entry = spin_task; attr.arg = NULL; attr.rsv[0] = 0u; attr.rsv[1] = 0u; attr.rsv[2] = 0u;
        (void)KAL_TASK_CREATE(&g_spin_task, &attr);
    }
    const uint32_t spin = g_spin_task ? 1u : 0u;
    uint32_t s0, c0;
    g_spin_lim = 2u * cpt;
    if (spin) {
        g_spin_run = 1u;
        VTASK_DELAY(2);
        s0 = g_spin_cnt; c0 = cyc_now();
        VTASK_DELAY(20);
        b->spin_idle_cnt = g_spin_cnt - s0; b->spin_idle_cyc = cyc_now() - c0;
        s0 = g_spin_cnt; c0 = cyc_now();
        while (cyc_now() - c0 < 20u * cpt) { }
        b->spin_busy_cnt = g_spin_cnt - s0; b->spin_busy_cyc = cyc_now() - c0;
    }
    b->sw_reps = AP_BENCH_SW_REPS;
    for (uint32_t i = 0; i < AP_BENCH_SW_N; i++) {
        const uint32_t sz = 4096u << i;
        b->sw_size[i] = sz;
        s0 = g_spin_cnt; c0 = cyc_now();
        for (uint32_t rep = 0; rep < AP_BENCH_SW_REPS; rep++) {
            uint32_t ca = cyc_now();
            if (usb_send_all(dev, g_stream_buf, sz) < 0) b->sw_fail[i]++;
            ca = cyc_now() - ca;
            if (ca > b->sw_max[i]) b->sw_max[i] = ca;
        }
        b->sw_cyc[i] = cyc_now() - c0; b->sw_spin[i] = g_spin_cnt - s0;
    }
    g_spin_run = 0u;
    b->spin_ok = spin;
}

/*
 * Round 7 bench v5 (margin plan step 2). (b) preemption meter: a task at prio 0x19 or 0x02 reads the cycle counter in
 * a tight loop for AP_PM_WINS windows of AP_PM_WIN_TICKS ticks (a 1-tick sleep after each, so it starves nobody
 * longer than the first YIELD0 safety period); every gap > AP_PM_THRESH cycles is time someone else (higher prio
 * or an ISR) took. 0x02 minus 0x19 = what the stock tasks between them need while a stream holds the CPU.
 */
#ifdef AP_BENCH_PM   /* round 12 (ITCM for the time model): the meter ran in rounds 7-8; -DAP_BENCH_PM builds it again */
static volatile uint32_t g_pm_run, g_pm_cyc, g_pm_pre, g_pm_pren, g_pm_max;
static void *g_pm_task[2];
static void pm_task(void *arg)
{
    const uint32_t me = (uint32_t)(uintptr_t)arg;
    for (;;) {
        if (g_pm_run == me) {
            uint32_t pre = 0u, n = 0u, mx = 0u, tot = 0u;
            for (uint32_t w = 0; w < AP_PM_WINS; w++) {
                const uint32_t t0 = XTASK_GET_TICK(), c0 = cyc_now();
                uint32_t prev = c0;
                while (XTASK_GET_TICK() - t0 < AP_PM_WIN_TICKS) {
                    const uint32_t c = cyc_now(), d = c - prev;
                    if (d > AP_PM_THRESH) { pre += d; n++; if (d > mx) mx = d; }
                    prev = c;
                }
                tot += prev - c0;
                VTASK_DELAY(1);
            }
            g_pm_cyc = tot; g_pm_pre = pre; g_pm_pren = n; g_pm_max = mx;
            __asm__ volatile("dmb sy" ::: "memory");
            g_pm_run = 0u;
        }
        VTASK_DELAY(1);
    }
}

static HK_COLD void bench_pm(ap_bench_t *b)
{
    b->pm_win_ticks = AP_PM_WIN_TICKS; b->pm_wins = AP_PM_WINS;
    for (uint32_t i = 0; i < 2u; i++) {
        const uint32_t prio = i ? AP_PM_PRIO_LO : AP_SPIN_PRIO;
        b->pm_prio[i] = prio;
        if (!g_pm_task[i]) {
            struct kal_task_attr attr;
            attr.name = i ? "odji_pm2" : "odji_pm19"; attr.stack_buf = NULL; attr.stack_size = 0x400u; attr.priority = prio;
            attr.flags = 0u; attr.entry = pm_task; attr.arg = (void *)(uintptr_t)(i + 1u);
            attr.rsv[0] = 0u; attr.rsv[1] = 0u; attr.rsv[2] = 0u;
            (void)KAL_TASK_CREATE(&g_pm_task[i], &attr);
            if (!g_pm_task[i]) continue;
        }
        g_pm_run = i + 1u;
        for (uint32_t k = 0; k < 4000u && g_pm_run; k++) VTASK_DELAY(1);
        if (g_pm_run) { g_pm_run = 0u; continue; }      /* never finished: pm_ok bit stays 0 */
        b->pm_ok |= 1u << i;
        b->pm_cyc[i] = g_pm_cyc; b->pm_pre_cyc[i] = g_pm_pre; b->pm_pre_n[i] = g_pm_pren; b->pm_pre_max[i] = g_pm_max;
    }
}
#endif

/* (d) B1: cycles for n LDM instructions of `regs` registers each (writeback), from addr */
static HK_COLD uint32_t bench_ldm(uint32_t addr, uint32_t n, uint32_t regs)
{
    const uint32_t *s = (const uint32_t *)(uintptr_t)addr;
    const uint32_t c0 = cyc_now();
    if (regs == 4u) {
        __asm__ volatile("1:\n\tldmia %[s]!, {r3, r4, r5, r6}\n\tsubs %[n], %[n], #1\n\tbne 1b\n\t"
                         : [s] "+r"(s), [n] "+r"(n) : : "r3", "r4", "r5", "r6", "cc", "memory");
    } else if (regs == 8u) {
        __asm__ volatile("1:\n\tldmia %[s]!, {r3, r4, r5, r6, r8, r9, r10, r12}\n\tsubs %[n], %[n], #1\n\tbne 1b\n\t"
                         : [s] "+r"(s), [n] "+r"(n) : : "r3", "r4", "r5", "r6", "r8", "r9", "r10", "r12", "cc", "memory");
    } else if (regs == 10u) {
        __asm__ volatile("1:\n\tldmia %[s]!, {r3, r4, r5, r6, r8, r9, r10, r11, r12, lr}\n\tsubs %[n], %[n], #1\n\tbne 1b\n\t"
                         : [s] "+r"(s), [n] "+r"(n) : : "r3", "r4", "r5", "r6", "r8", "r9", "r10", "r11", "r12", "lr",
                           "cc", "memory");
    } else {
        __asm__ volatile("1:\n\tldmia %[s]!, {r2, r3, r4, r5, r6, r8, r9, r10, r11, r12, lr}\n\tsubs %[n], %[n], #1\n\tbne 1b\n\t"
                         : [s] "+r"(s), [n] "+r"(n) : : "r2", "r3", "r4", "r5", "r6", "r8", "r9", "r10", "r11", "r12", "lr",
                           "cc", "memory");
    }
    return cyc_now() - c0;
}

/* (a) VTASK_DELAY(0) timing, (b) meter, (d) B1: before the reply header (no USB bytes) */
static HK_COLD void bench_v5_pre(ap_bench_t *b)
{
    uint32_t t = XTASK_GET_TICK(), c0 = cyc_now();
    b->y0_n = AP_Y0_N;
    for (uint32_t i = 0; i < AP_Y0_N; i++) {
        const uint32_t ca = cyc_now();
        VTASK_DELAY(0);
        const uint32_t d = cyc_now() - ca;
        if (d > b->y0_max) b->y0_max = d;
    }
    b->y0_cyc = cyc_now() - c0; b->y0_ticks = XTASK_GET_TICK() - t;
#ifdef AP_BENCH_PM
    bench_pm(b);                                   /* else pm_ok 0: the CLI prints "NOT RUN" */
#endif
    static const uint8_t regs[AP_B1_N] = { 4u, 8u, 10u, 11u };
    b->b1_n = AP_B1_INSNS;
    for (uint32_t i = 0; i < AP_B1_N; i++) {
        uint32_t best = 0xffffffffu;
        for (uint32_t r = 0; r < 3u; r++) { const uint32_t c = bench_ldm(AP_RING_OLD_BASE, AP_B1_INSNS, regs[i]); if (c < best) best = c; }
        b->b1_regs[i] = regs[i]; b->b1_cyc[i] = best;
    }
}

static HK_COLD uint32_t e1_size(uint32_t i) { static const uint16_t sz[4] = { 1024u, 1536u, 2048u, 3072u }; return sz[i & 3u]; }
static HK_COLD uint32_t e1_burn(uint32_t i) { return (i < 4u) ? 0u : (i < 8u) ? 100000u : 300000u; }

/* (c) E1: AP_E1_REPS DEV_WRITE calls per row, back to back or each after e1_burn cycles of PPB-only spinning */
static HK_COLD void bench_e1(void *dev, ap_bench_t *b)
{
    b->e1_n = AP_E1_REPS;
    for (uint32_t i = 0; i < AP_E1_N; i++) {
        const uint32_t sz = e1_size(i), burn = e1_burn(i);
        b->e1_size[i] = sz; b->e1_burn[i] = burn;
        for (uint32_t k = 0; k < AP_E1_REPS; k++) {
            if (burn) { const uint32_t cb = cyc_now(); while (cyc_now() - cb < burn) { } }
            const uint32_t n0 = g_dw_calls, ca = cyc_now();
            if (usb_send_all(dev, g_stream_buf, sz) < 0) b->e1_fail[i]++;
            const uint32_t d = cyc_now() - ca;
            b->e1_sum[i] += d; if (d > b->e1_max[i]) b->e1_max[i] = d;
            b->e1_calls[i] += g_dw_calls - n0;
        }
    }
}

/* CMD_AP_BENCH (G1). Reply framing: see stream/ap_bench.h. */
static HK_COLD void run_ap_bench(void *dev, uint32_t bflags, uint32_t ant_mask, uint32_t bw_code)
{
    ap_bench_t *b = &g_bench;
    uint32_t c0, t;
    if (!apk_bw_ok(bw_code)) { send_rsp(dev, CMD_AP_BENCH, AP_PH_ST_BAD_BW, NULL, 0u); return; }   /* 0, 3, 4 */
    zero_words(b, sizeof(*b));
#ifdef AP_HOOK_FM
    b->build = AP_BLD_FOLD;
#endif
    if (fast_begin() != 0u) b->status |= AP_BS_FAST_BAD;   /* dropped: the bench runs from HOOK_RAM */
    if (g_fast != G_FAST_RAM) {
        b->build |= AP_BLD_DTCM; b->dtcm_base = (uint32_t)(uintptr_t)g_fast; b->dtcm_bytes = (uint32_t)sizeof(apk_fast_t);
    }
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
#ifdef AP_HOOK_FM
    c0 = cyc_now(); fmk_lut_build(g_lut, APK_FULL_SCALE); b->lut_build_cyc = cyc_now() - c0;
    g_lut_ok = 1u; g_a8_ok = 0u; g_lut_crc = apk_crc32(g_lut, FMK_LUT_SIZE);
#endif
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
    /* speed round: kernel matrix, testvec input in HOOK_RAM (as slow as the ring) unless noted */
    {
#ifdef AP_HOOK_FM
        zero_words(&g_apk, sizeof(g_apk));
        c0 = cyc_now();
        apk_record(&g_apk, (ph_hdr_t *)(void *)g_stream_buf, (int8_t *)(g_stream_buf + 32u), g_tv, APK_TV_STEPS, 0u, 0u,
                   PH_CHUNK_SAMPLES, 0u, 0u, 1u, 0u, 0u, g_stage, g_lut);
        b->kern_ram_cyc = cyc_now() - c0;
        uint32_t *stg_ram = (uint32_t *)(((uintptr_t)g_stream_buf + 49152u + 7u) & ~(uintptr_t)7u);
        bench_kx(b, NULL,  g_tv, APK_TV_STEPS, 0u, 1u, g_stage, g_ph_buf, NULL);        /* the stream (folded table) */
        bench_kx(b, g_lut, g_tv, APK_TV_STEPS, 0u, 1u, g_stage, g_ph_buf, NULL);        /* the stream with AP_PH_FLAG_LUT16 */
        bench_kx(b, NULL,  g_tv, APK_TV_STEPS, 0u, 1u, stg_ram, g_stream_buf, NULL);    /* staging + record in HOOK_RAM */
        bench_kx(b, g_lut, g_tv, APK_TV_STEPS, 0u, 1u, stg_ram, g_stream_buf, NULL);
        /* input copied to the upper half of g_ph_buf (DTCM in the DTCM build): the cost without the slow read */
        uint32_t *tv2 = (uint32_t *)(void *)(g_ph_buf + 32768u);
        for (uint32_t i = 0; i < 2u * APK_TV_STEPS; i++) tv2[i] = g_tv[i];
        bench_kx(b, NULL,  tv2, APK_TV_STEPS, 0u, 1u, g_stage, g_ph_buf, NULL);
        bench_kx(b, g_lut, tv2, APK_TV_STEPS, 0u, 1u, g_stage, g_ph_buf, NULL);
#endif
        if (g_fast != G_FAST_RAM) {                                         /* round 6: TCM fast region */
            uint8_t *ob = g_fast->ob, *dst = g_ph_buf + sizeof(ph_hdr_t);
            const apk_kc_t ka = { g_fast->a8, NULL, 1u, NULL, NULL, 1u }, kao = { g_fast->a8, ob, 1u, NULL, NULL, 1u },
                           kdo = { g_fast->a8, ob, 2u, NULL, NULL, 1u };
#ifdef AP_HOOK_FM
            apk_kc_t kob;                    /* field by field: a mostly zero init calls __aeabi_memclr4 */
            kob.a8 = NULL; kob.ob = ob; kob.abs8 = 0u; kob.blk = NULL; kob.bctx = NULL;
            bench_kx(b, g_lut, g_tv, APK_TV_STEPS, 0u, 1u, g_stage, g_ph_buf, &kob);    /* LUT16, built in ob */
#endif
            c0 = cyc_now(); abs8_fold_build(g_fast->a8); b->a8_build_cyc = cyc_now() - c0;
            g_a8_ok = 1u; g_lut_ok = 0u; g_a8_crc = apk_crc32(g_fast->a8, ABS8_FOLD_SIZE);
            bench_kx(b, NULL, g_tv, APK_TV_STEPS, 0u, 1u, g_stage, g_ph_buf, &ka);      /* ABS8, direct stores */
            bench_kx(b, NULL, g_tv, APK_TV_STEPS, 0u, 1u, g_stage, g_ph_buf, &kao);     /* ABS8 + ob burst */
            bench_kx(b, NULL, g_tv, APK_TV_STEPS, 0u, 1u, g_stage, g_ph_buf, &kdo);     /* ABS8-D2 + ob burst */
            /* the copy alone: one record payload from ob into HOOK_RAM, LDM/STM8 vs STR vs STRB */
            b->cp_bytes = PH_CHUNK_SAMPLES;
            c0 = cyc_now();
            for (uint32_t o = 0; o < PH_CHUNK_SAMPLES; o += APK_BLK) apk_copy_out(dst + o, ob, APK_BLK);
            b->cp_burst_cyc = cyc_now() - c0;
            c0 = cyc_now();
            for (uint32_t o = 0; o < PH_CHUNK_SAMPLES; o += 4u)
                *(volatile uint32_t *)(void *)(dst + o) = *(const volatile uint32_t *)(const void *)(ob + (o & (APK_BLK - 1u)));
            b->cp_word_cyc = cyc_now() - c0;
            c0 = cyc_now();
            for (uint32_t o = 0; o < PH_CHUNK_SAMPLES; o++) ((volatile uint8_t *)dst)[o] = ((const volatile uint8_t *)ob)[o & (APK_BLK - 1u)];
            b->cp_byte_cyc = cyc_now() - c0;
        }
    }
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
#ifdef AP_HOOK_FM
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
                bench_kx(b, NULL, ring, rsteps, off, 1u, g_stage, g_ph_buf, NULL);     /* the live stream, one antenna */
                bench_kx(b, NULL, ring, rsteps, off, 3u, g_stage, g_ph_buf, NULL);     /* + quality of both (select) */
#endif
                if (g_a8_ok) {                                                   /* round 6: ABS8 on the live ring */
                    const apk_kc_t kao = { g_fast->a8, g_fast->ob, 1u, NULL, NULL, 1u },
                                   kdo = { g_fast->a8, g_fast->ob, 2u, NULL, NULL, 1u };
                    bench_kx(b, NULL, ring, rsteps, off, 1u, g_stage, g_ph_buf, &kao);
                    bench_kx(b, NULL, ring, rsteps, off, 1u, g_stage, g_ph_buf, &kdo);
                }
            }
        }
        ph_dma_stop(base);
    }
    /* DEV_WRITE timings: the bytes are real, so they are part of the reply */
    uint32_t dw_total = 0u;
    if (!(bflags & AP_BF_NO_DEVWRITE)) {
        for (uint32_t i = 0; i < AP_BENCH_DW_N; i++) dw_total += (1024u << i) * AP_BENCH_DW_REPS;
    }
    const uint32_t rec_n = (bflags & (AP_BF_NO_DEVWRITE | AP_BF_NO_REC)) ? 0u : AP_BENCH_REC_N;
#ifdef AP_HOOK_FM
    const uint32_t tcm = (g_fast != G_FAST_RAM) ? 1u : 0u, rl_n = rec_n ? (tcm ? AP_BENCH_RL_N : 2u) : 0u;
#else
    const uint32_t tcm = (g_fast != G_FAST_RAM) ? 1u : 0u, rl_n = (rec_n && tcm) ? AP_BENCH_RL_N : 0u;
#endif
    uint32_t sw_total = 0u, rl_bytes = 0u;
    if (!(bflags & AP_BF_NO_DEVWRITE)) {
        for (uint32_t i = 0; i < AP_BENCH_SW_N; i++) sw_total += (4096u << i) * AP_BENCH_SW_REPS;
    }
    for (uint32_t L = 0; L < rl_n; L++) {
#ifndef AP_HOOK_FM
        if (L < 2u) continue;                      /* step 0: no FM loops (rl_len 0, nothing on the wire) */
#endif
        b->rl_len[L] = (uint32_t)sizeof(ph_hdr_t) + ((L == 3u) ? PH_CHUNK_SAMPLES / 2u : PH_CHUNK_SAMPLES);
        rl_bytes += rec_n * b->rl_len[L];
    }
    bench_v5_pre(b);                               /* round 7 v5: (a) VTASK_DELAY(0), (b) meter, (d) B1; no USB bytes */
    uint32_t e1_total = 0u;
    if (!(bflags & AP_BF_NO_DEVWRITE)) {
        for (uint32_t i = 0; i < AP_E1_N; i++) e1_total += e1_size(i) * AP_E1_REPS;
    }
    for (uint32_t i = 0; i < (sizeof(g_stream_buf) >> 2); i++) ((volatile uint32_t *)g_stream_buf)[i] = 0x5a5a5a5au;
    struct odji_rsp hdr = { ODJI_MAGIC, CMD_AP_BENCH, 0u, dw_total + sw_total + e1_total + rl_bytes + (uint32_t)sizeof(*b) };
    if (usb_send_all(dev, (const uint8_t *)&hdr, sizeof(hdr)) < 0) { timer_end(); fast_end(); return; }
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
    if (sw_total) bench_spin(dev, b, b->tick_n ? b->tick_cyc / b->tick_n : 624000u);
    if (e1_total) bench_e1(dev, b);                /* round 7 v5 (c): E1 small writes, filler after the sweep */
    /* round 6 record loops: kernel + DEV_WRITE back to back as in apk_run; [0] folded table, direct stores (the v3
       loop), [1] LUT16 (+ ob with a TCM region), [2] ABS8 + ob, [3] ABS8-D2 + ob. Testvec records the CLI checks. */
    for (uint32_t L = 0; L < rl_n; L++) {
        apk_kc_t kc;                         /* field by field: a 20-byte zero init calls __aeabi_memclr4 */
        kc.a8 = NULL; kc.ob = NULL; kc.abs8 = 0u; kc.blk = NULL; kc.bctx = NULL;
        const int8_t *lt = NULL;
        if (!b->rl_len[L]) continue;
#ifdef AP_HOOK_FM
        if (L == 1u) { tab_lut(); lt = g_lut; }
#endif
        if (L >= 2u) { tab_a8(); kc.a8 = g_fast->a8; kc.abs8 = L - 1u; }
        if (L >= 1u && tcm) kc.ob = g_fast->ob;
        zero_words(&g_apk, sizeof(g_apk));
        b->rl_id[L] = kx_layout(lt, g_tv, 1u, g_stage, g_ph_buf, &kc);
        const uint32_t t0c = cyc_now();
        for (uint32_t k = 0; k < rec_n; k++) {
            uint8_t *rec = g_ph_buf + ((k & 1u) ? 32768u : 0u);
            const uint32_t ca = cyc_now();
            uint32_t by = apk_record_x(&g_apk, (ph_hdr_t *)(void *)rec, (int8_t *)(rec + sizeof(ph_hdr_t)), g_tv,
                                       APK_TV_STEPS, (k * PH_CHUNK_SAMPLES) % APK_TV_STEPS,
                                       (uint64_t)k * PH_CHUNK_SAMPLES, PH_CHUNK_SAMPLES, 0u, 0u, 1u, k, PH_HF_TESTVEC,
                                       g_stage, lt, &kc);
            const uint32_t cb = cyc_now();
            ((ph_hdr_t *)(void *)rec)->m7_cycles = cb - ca;
            if ((uint32_t)sizeof(ph_hdr_t) + by != b->rl_len[L]) { b->rl_fail[L]++; by = b->rl_len[L] - (uint32_t)sizeof(ph_hdr_t); }
            int rc = usb_send_all(dev, rec, b->rl_len[L]);
            const uint32_t cw = cyc_now() - cb;
            if (rc < 0) b->rl_fail[L]++;
            b->rl_kern[L] += cb - ca; b->rl_write[L] += cw;
            if (L == 0u && cw > b->rec_write_max) b->rec_write_max = cw;
        }
        b->rl_total[L] = cyc_now() - t0c;
    }
    b->rl_n = rl_n;
#ifdef AP_HOOK_FM
    const uint32_t L0 = 0u;
#else
    const uint32_t L0 = 2u;                        /* step 0: the first loop built */
#endif
    if (rl_n) {                                    /* v3 fields = the first loop */
        b->rec_n = rec_n; b->rec_len = b->rl_len[L0]; b->rec_kx_id = b->rl_id[L0];
        b->rec_total_cyc = b->rl_total[L0]; b->rec_kern_cyc = b->rl_kern[L0]; b->rec_write_cyc = b->rl_write[L0];
        b->rec_fail = b->rl_fail[L0];
    }
    timer_end();
    fast_end();
    usb_send_all(dev, (const uint8_t *)b, sizeof(*b));
}

static HK_COLD uint32_t probe_pass(const ap_probe_t *p, uint32_t *bh)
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
static HK_COLD void run_ap_probe(void *dev, uint32_t addr, uint32_t len, uint32_t ms)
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
static HK_COLD uint32_t run_iq_capture(uint32_t cfg, uint32_t len, uint32_t ant_mask, uint32_t sf_count,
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

/*
 * CMD_READ_MEM reply (round 5). A TCM source is never handed to DEV_WRITE: the CPU copies it (word loads, or bytes
 * when unaligned) into g_stream_buf (HOOK_RAM, the same memory the records use) 64 KiB at a time. Both incidents
 * died at the first 64 KiB DTCM read; whether the USB path reads TCM by DMA/AHBS is unknown, so the hook does not
 * depend on it. The ph worker is stopped before any command, so g_stream_buf is free here.
 */
static HK_COLD void mem_send(void *dev, uint32_t addr, uint32_t len)
{
    if (!apk_is_tcm(addr, len)) { send_rsp(dev, CMD_READ_MEM, 0u, (const void *)(uintptr_t)addr, len); return; }
    struct odji_rsp hdr = { ODJI_MAGIC, CMD_READ_MEM, 0u, len };
    if (usb_send_all(dev, (const uint8_t *)&hdr, sizeof(hdr)) < 0) return;
    for (uint32_t done = 0; done < len; ) {
        uint32_t n = len - done;
        if (n > sizeof(g_stream_buf)) n = sizeof(g_stream_buf);
        uint32_t src = addr + done;
        if (((src | n) & 3u) == 0u) {
            const volatile uint32_t *s = (const volatile uint32_t *)(uintptr_t)src;
            uint32_t *d = (uint32_t *)(void *)g_stream_buf;
            for (uint32_t i = 0; i < (n >> 2); i++) d[i] = s[i];
        } else {
            const volatile uint8_t *s = (const volatile uint8_t *)(uintptr_t)src;
            for (uint32_t i = 0; i < n; i++) g_stream_buf[i] = s[i];
        }
        if (usb_send_all(dev, g_stream_buf, n) < 0) return;
        done += n;
    }
}

static HK_COLD void odji_sdr_task(void *arg)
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
            /* round 5: only the physical TCM and the two plain-RAM windows unless a2 = AP_READ_FORCE
               (stream/ap_fast.h, host T9); TCM is copied by the CPU into HOOK_RAM first (mem_send) */
            uint32_t addr = req->a0;
            uint32_t len  = req->a1;
            if (len > IQ_DUMP_MAX) len = IQ_DUMP_MAX;
            uint32_t st = apk_read_ok(addr, len, req->a2);
            if (st) send_rsp(opened, CMD_READ_MEM, st, NULL, 0u);
            else mem_send(opened, addr, len);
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
        case CMD_AP_ARMDIAG: {
            run_ap_armdiag(opened, req->a0, req->a1, req->a2, req->a3);
            break;
        }
        case CMD_AP_FAST: {
            run_ap_fast(opened, req->a0, req->a1);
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
    g_fast = G_FAST_RAM;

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
