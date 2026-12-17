/*
 * ap_fast.h -- lane B round 4 (2026-12-09): the hook's zero-wait "fast region" and its write-readback check.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link. Shared by s2_ap_hook.c, s2_usb3_ctl.c and stream/ap_ph_kernel_test.c (T8).
 *
 * Why: hardware round 2 (stream/FINDINGS-hw-2026-12-09.md) linked the atan2 table, the staging buffer and (in one
 * build) the records at 0x200c0000. That address is past the physical DTCM: the lead's 12:46 dumps have data up to
 * 0x2009ffff (640 KiB) and only zeros above, and a read-zero region is exactly what missing memory looks like. Writes
 * there are dropped and reads give 0: the staged I/Q was all zero, so every output code was 0 (host T8a: an all-zero
 * payload gives exactly the hardware's 979199 / 489599 testvec mismatches, with either table), and the records
 * built there were zeros on the wire (0 records found). A read-only probe cannot tell unused memory from no memory,
 * so the fast region is now chosen at run time (CMD_AP_FAST) and checked by writing before every use.
 *
 * CMD_AP_FAST (19): a0 = base (0 = back to HOOK_RAM, the default), a1 = ms between the two zero reads (<= 2000).
 *   The region is sizeof(apk_fast_t) bytes from base, 8-byte aligned, inside 0x20000000..0x200fffff (M7 DTCM; the
 *   check refuses the part with no memory, so 0x200c0000 may be given to prove that). The hook reads it twice
 *   a1 ms apart (all zero both times, else AP_FAST_ST_USED, nothing written), then writes two address-dependent
 *   patterns over all of it (all writes, DSB, then all reads: catches dropped writes, aliasing and stuck bits even
 *   with the store buffer), sub-word writes, and zero again. Pass: the stream and the bench use it from now on.
 *   Every CMD_IQ_STREAM_PH / CMD_AP_BENCH repeats the zero + write check at its start (refused with
 *   AP_PH_ST_FAST_BAD / bench status AP_BS_FAST_BAD and the fast region dropped if it fails) and zeroes the region
 *   at its end, so stock firmware never finds our bytes there between commands.
 *   Reply: odji_rsp {ODJI_MAGIC, 19, status, sizeof(ap_fast_t)} + ap_fast_t.
 */
#ifndef AP_FAST_H
#define AP_FAST_H

#include <stdint.h>
#include "ap_ph_kernel.h"

#define CMD_AP_FAST         19u
#define AP_FAST_MAGIC       0x54534146u  /* "FAST" */
/* Round 5 (incidents 1 and 2, FINDINGS "Lane B hardware round 3/3b"): the TCMs are 640 KiB physical each (ITCM
 * 0x00000000..0x0009ffff, DTCM 0x20000000..0x2009ffff; the 1 MB in ITCMCR/DTCMCR and MPU R0/R1 is only the
 * interface). Both incidents came after a `fast 200c0000` (stores past the physical DTCM end) in the same M7 boot,
 * incident 2 also after reads past the physical ITCM end. Nothing from the host may touch the part with no memory. */
#define AP_DTCM_PHYS_END    0x200a0000u
#define AP_ITCM_PHYS_END    0x000a0000u
#define AP_FAST_LO          0x20000000u  /* allowed window: the physical M7 DTCM (MPU R1, RW, XN) */
#define AP_FAST_HI          AP_DTCM_PHYS_END
#define AP_FAST_MS_MAX      500u         /* VTASK_DELAY between the two zero reads (a sleep, never a busy wait) */
/* CMD_READ_MEM (4) windows without a2 = AP_READ_FORCE: the physical TCM (ITCM from 0x10000, as asked by the lead;
 * 0..0xffff is the stock vector table/boot code) and the two plain-RAM windows the lead reads (HOOK_RAM / LK SRAM =
 * MPU R4, SHARERAM = R12). Everything else (MMIO with read side effects, TCM past 640 KiB) needs the force word. */
#define AP_READ_FORCE       0x45435246u  /* "FRCE" in a2 */
#define AP_READ_ST_RANGE    0xe000000cu  /* refused: reply len 0 */
#define AP_RD_WIN_N         4u
static const uint32_t ap_rd_win[AP_RD_WIN_N][2] = {
    { 0x00010000u, AP_ITCM_PHYS_END }, { 0x20000000u, AP_DTCM_PHYS_END },
    { 0x61000000u, 0x61200000u },      { 0x73000000u, 0x73400000u },
};

/* 0 or AP_READ_ST_RANGE: [addr, addr + len) must lie inside one window (no wrap), unless forced. */
static inline uint32_t apk_read_ok(uint32_t addr, uint32_t len, uint32_t force)
{
#ifdef APK_NEG_READRANGE
    (void)addr; (void)len; (void)force; return 0u;      /* mutation: the round-4 READ_MEM (no check) */
#else
    if (force == AP_READ_FORCE) return 0u;
    uint64_t end = (uint64_t)addr + len;
    for (uint32_t i = 0; i < AP_RD_WIN_N; i++)
        if (addr >= ap_rd_win[i][0] && end <= ap_rd_win[i][1]) return 0u;
    return AP_READ_ST_RANGE;
#endif
}

/* 1 if [addr, addr + len) touches TCM (the hook copies such sources through HOOK_RAM so DEV_WRITE never reads TCM). */
static inline int apk_is_tcm(uint32_t addr, uint32_t len)
{
    uint64_t end = (uint64_t)addr + len;
    return (addr < 0x01000000u) || (end > 0x20000000u && addr < 0x21000000u);
}
#define AP_FAST_ST_RANGE    0xe0000005u  /* base outside the window, misaligned, or a1 too large */
#define AP_FAST_ST_USED     0xe000000au  /* not all zero at one of the two reads: someone uses it, nothing written */
#define AP_FAST_ST_RW       0xe000000bu  /* write-readback failed: no memory there, aliased, stuck bits, sub-word */
#define AP_PH_ST_FAST_BAD   0xe0000009u  /* CMD_IQ_STREAM_PH: the fast region failed its check; no record sent */
#define AP_BS_FAST_BAD      0x10u        /* ap_bench_t.status: same for the bench (it then runs from HOOK_RAM) */

/* What the kernel needs at zero wait: the LDM staging, the lane state (round 5) and the 16 KiB atan2 table
   (AP_PH_FLAG_LUT16 / bench). Staging and state first: at the ITCM base 0x57000 they sit in the cross-boot-proven
   page 0x57000..0x57fff, the table after them in 0x58000.. (stream/ap_STATUS.md round 5 step 1). */
typedef struct {
    uint32_t  stage[2u * APK_BLK];
    apk_t     apk;
    apk_sel_t sel;
    union {                          /* round 6: one table per stream; building one invalidates the other */
        int8_t  lut[FMK_LUT_SIZE];   /* 16 KiB LUT16 */
        uint8_t a8[ABS8_FOLD_SIZE];  /* 32 KiB folded ABS8 table (stream/ap_abs8_kernel.h) */
    };
    uint8_t   ob[APK_BLK];           /* round 6: zero-wait output block, burst-copied into the HOOK_RAM record */
} apk_fast_t;
/* The HOOK_RAM default region (no CMD_AP_FAST) only holds the head + LUT16 (the proven .bss range has no room for
   more): no a8, no ob there. ABS8 therefore needs a TCM fast region; without one the stream is refused. At the ITCM
   base 0x57000 the full region ends at 0x57000 + sizeof(apk_fast_t) = 0x5f958 < AP_FAST_ITCM_HI (R14 end). */
#define APK_FAST_RAM_BYTES  ((uint32_t)(__builtin_offsetof(apk_fast_t, lut) + FMK_LUT_SIZE))
#define AP_PH_ST_ABS8_FAST  0xe000000eu  /* CMD_IQ_STREAM_PH: ABS8 asked without a TCM fast region (`fast 57000`) */

/* Round 5: ITCM window for the fast region. 0x57000..0x57fff proven unused (cross-boot), 0x58000..0x5ffff strong
 * one-boot evidence (power-up noise stats; stock code cannot write ITCM: MPU R0 is read-only). The hook maps it RW, XN,
 * normal non-cacheable (R1's attributes) with two MPU regions above R0 (higher number wins): R13 0x57000 4 KiB and
 * R14 0x58000 32 KiB; our code 0x51000..0x56fff stays under R0 (RX). */
#define AP_FAST_ITCM_LO     0x00057000u
#define AP_FAST_ITCM_HI     0x00060000u
#define AP_ITCM_R13_RBAR    (0x00057000u | 0x10u | 13u)
#define AP_ITCM_R13_RASR    0x13080017u  /* XN, AP=3, TEX=1 C=0 B=0, SIZE=11 (4 KiB), EN */
#define AP_ITCM_R14_RBAR    (0x00058000u | 0x10u | 14u)
#define AP_ITCM_R14_RASR    0x1308001du  /* same, SIZE=14 (32 KiB) */
#define AP_PH_ST_TABLE_CRC  0xe000000du  /* CMD_IQ_STREAM_PH trailer: the 16 KiB table changed during the stream */

static inline int apk_fast_is_itcm(uint32_t base) { return base >= AP_FAST_ITCM_LO && base < AP_FAST_ITCM_HI; }

/* CRC-32 (IEEE, reflected, bitwise: no table) of the LUT16 table, at build and at the end of every stream. */
static inline uint32_t apk_crc32(const void *p, uint32_t n)
{
    const volatile uint8_t *b = (const volatile uint8_t *)p;
    uint32_t c = 0xffffffffu;
    for (uint32_t i = 0; i < n; i++) {
        c ^= b[i];
        for (uint32_t k = 0; k < 8u; k++) c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1u)));
    }
    return ~c;
}

typedef struct {
    uint32_t magic, status, base, bytes;      /* request; bytes = sizeof(apk_fast_t) */
    uint32_t active;                          /* fast region in use after this command (0 = HOOK_RAM) */
    uint32_t words, nonzero, rw_bad, sub_bad; /* apk_mem_res_t */
    uint32_t first_bad, first_val, first_exp; /* word index, value read, value expected (0xffffffff = none) */
    uint32_t ms, check_cyc;                   /* delay between the zero reads; cycles of the write check */
} ap_fast_t;

/* Memory access for the check: the hook passes volatile accessors, the host test passes memory models. */
typedef struct {
    uint32_t (*rd)(void *c, uint32_t i);              /* word i */
    void     (*wr)(void *c, uint32_t i, uint32_t v);  /* word i */
    void     (*wr8)(void *c, uint32_t b, uint32_t v); /* byte b */
    void     (*sync)(void *c);                        /* after a write pass (DSB on the M7) */
    void     *c;
} apk_mem_io_t;

typedef struct {
    uint32_t words, nonzero, rw_bad, sub_bad, first_bad, first_val, first_exp;
} apk_mem_res_t;

static inline uint32_t apk_mem_pat(uint32_t i, uint32_t pass)
{
    uint32_t x = i * 0x9e3779b9u + 0x7f4a7c15u;
    return pass ? ~x : x;
}

static inline void apk_mem_bad(apk_mem_res_t *r, uint32_t *cnt, uint32_t i, uint32_t v, uint32_t e)
{
    if (r->first_bad == 0xffffffffu) { r->first_bad = i; r->first_val = v; r->first_exp = e; }
    (*cnt)++;
}

/* Zero read only (the second read of CMD_AP_FAST and the start of every command): 0 or AP_FAST_ST_USED. */
static inline uint32_t apk_mem_zero(const apk_mem_io_t *m, uint32_t words, apk_mem_res_t *r)
{
    for (uint32_t i = 0; i < words; i++) {
        uint32_t v = m->rd(m->c, i);
        if (v) apk_mem_bad(r, &r->nonzero, i, v, 0u);
    }
    return r->nonzero ? AP_FAST_ST_USED : 0u;
}

static inline uint32_t apk_mem_rw(const apk_mem_io_t *m, uint32_t words, apk_mem_res_t *r);

/* Full check of `words` words: all zero, then write-readback, sub-word writes, zero again. Returns 0 or a status.
   Never writes into a region that does not read all zero. On success the region is zero again. */
static inline uint32_t apk_mem_check(const apk_mem_io_t *m, uint32_t words, apk_mem_res_t *r)
{
    r->words = words; r->nonzero = 0u; r->rw_bad = 0u; r->sub_bad = 0u;
    r->first_bad = 0xffffffffu; r->first_val = 0u; r->first_exp = 0u;
    if (words < 4u) return AP_FAST_ST_RANGE;
    if (apk_mem_zero(m, words, r)) return AP_FAST_ST_USED;
    return apk_mem_rw(m, words, r);
}

/* Round 5: first claim of the ITCM window. It holds power-up noise (never written: step 1 evidence), not zeros, so
   the zero precondition is skipped once; the write-readback still runs and leaves the region zero, so every later
   stream/bench start (apk_mem_check) finds zeros again. */
static inline uint32_t apk_mem_claim(const apk_mem_io_t *m, uint32_t words, apk_mem_res_t *r)
{
#ifdef APK_NEG_CLAIM
    return apk_mem_check(m, words, r);      /* mutation: the round-4 rule (all zero first) refuses noise */
#else
    r->words = words; r->nonzero = 0u; r->rw_bad = 0u; r->sub_bad = 0u;
    r->first_bad = 0xffffffffu; r->first_val = 0u; r->first_exp = 0u;
    if (words < 4u) return AP_FAST_ST_RANGE;
    return apk_mem_rw(m, words, r);
#endif
}

/* The write part of the check: two address-dependent patterns, sub-word bytes, zero again. 0 or AP_FAST_ST_RW. */
static inline uint32_t apk_mem_rw(const apk_mem_io_t *m, uint32_t words, apk_mem_res_t *r)
{
#ifndef APK_NEG_MEMCHK
    for (uint32_t pass = 0; pass < 2u; pass++) {
        for (uint32_t i = 0; i < words; i++) m->wr(m->c, i, apk_mem_pat(i, pass));
        if (m->sync) m->sync(m->c);
        for (uint32_t i = 0; i < words; i++) {
            uint32_t v = m->rd(m->c, i), e = apk_mem_pat(i, pass);
            if (v != e) apk_mem_bad(r, &r->rw_bad, i, v, e);
        }
    }
    /* sub-word: bytes over zeroed words (the output and the table are byte stores; TCM ECC without RMW breaks them) */
    for (uint32_t i = 0; i < 4u; i++) m->wr(m->c, i, 0u);
    for (uint32_t b = 0; b < 16u; b++) m->wr8(m->c, b, 0xa0u + b);
    if (m->sync) m->sync(m->c);
    for (uint32_t i = 0; i < 4u; i++) {
        uint32_t e = 0u;
        for (uint32_t k = 0; k < 4u; k++) e |= (0xa0u + 4u * i + k) << (8u * k);
        uint32_t v = m->rd(m->c, i);
        if (v != e) apk_mem_bad(r, &r->sub_bad, i, v, e);
    }
    for (uint32_t i = 0; i < words; i++) m->wr(m->c, i, 0u);
    if (m->sync) m->sync(m->c);
    for (uint32_t i = 0; i < words; i++) {
        uint32_t v = m->rd(m->c, i);
        if (v) apk_mem_bad(r, &r->rw_bad, i, v, 0u);
    }
#endif
    return (r->rw_bad || r->sub_bad) ? AP_FAST_ST_RW : 0u;
}

/* CMD_AP_FAST request check: 0 or AP_FAST_ST_RANGE (base 0 = HOOK_RAM is always fine). */
static inline uint32_t apk_fast_range_ok(uint32_t base, uint32_t ms)
{
    if (ms > AP_FAST_MS_MAX) return AP_FAST_ST_RANGE;
    if (base == 0u) return 0u;
    if (base & 7u) return AP_FAST_ST_RANGE;
    if (apk_fast_is_itcm(base)) return base <= AP_FAST_ITCM_HI - (uint32_t)sizeof(apk_fast_t) ? 0u : AP_FAST_ST_RANGE;
    if (base < AP_FAST_LO || base > AP_FAST_HI - (uint32_t)sizeof(apk_fast_t)) return AP_FAST_ST_RANGE;
    return 0u;
}

#endif /* AP_FAST_H */
