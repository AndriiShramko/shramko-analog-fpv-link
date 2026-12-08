/*
 * ap_ph_kernel.h -- chunk kernel of CMD_IQ_STREAM_PH, shared by the Sparrow2 AP hook (Cortex-M7) and host tests.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane B, 2026-12-08).
 *
 * Per chunk: the ring range is copied in APK_BLK-step blocks into a small staging buffer (on the M7 with LDM/STM
 * bursts: the ring is uncached and single loads cap at ~4 M/s), then fm_mrc_lut.h fmk_one_block() (or
 * fmk_mrc_block()) runs on the staged words. Both antennas keep their own discriminator state, so a lane switch
 * at a chunk boundary still yields the true phase step of the new lane. The noise measure is the mean absolute
 * step of |z|^2 between adjacent samples over a 1/APK_Q_STRIDE subset, relative to the mean |z|^2 (an FM carrier
 * has a constant envelope; noise makes it fluctuate). No I/Q decimation anywhere.
 */
#ifndef AP_PH_KERNEL_H
#define AP_PH_KERNEL_H

#include <stdint.h>
#include "fm_mrc_lut.h"
#include "stream_ph.h"
#include "ap_bench.h"

#define APK_BLK          256u      /* ring steps per staging block: 2 KiB of staging */
#define APK_Q_STRIDE     16u       /* quality probe: one adjacent pair every 16 steps */
#define APK_DWELL_STEPS  1536000u  /* minimum dwell between lane switches: 100 ms at 15.36 MS/s */
#define APK_TV_STEPS     4096u     /* PH_FLAG_TESTVEC vector: 4096 steps x [a, b] words = 32 KiB */
#define APK_TV_SEED      0x2545f491u
#define APK_FULL_SCALE   32768     /* fmk_lut_build full scale: 127 codes == pi (PH_CODES_PER_PI) */

typedef struct {
    fmk_state_t st[2];      /* per ring word (antenna) */
    fmk_state_t mrc;        /* PH_FLAG_MRC experiment */
    uint32_t sad[2], sp[2]; /* quality accumulators of the current chunk */
} apk_t;

typedef struct {
    uint32_t lane;          /* ring word currently sent */
    uint32_t primed;
    uint32_t qs[2];         /* smoothed q << 4, IIR 1/8 per record (records are 1920-15360 steps, so the IIR time
                               constant is 8 records, not a fixed time; the dwell below is in steps) */
    uint64_t last_switch;   /* sample index of the last switch (or of the stream start) */
    uint32_t dwell;         /* minimum steps between switches; 0 = APK_DWELL_STEPS (100 ms at 15.36 MS/s) */
} apk_sel_t;

static inline void apk_reset_prev(apk_t *k)
{
    k->st[0].have_prev = 0u; k->st[1].have_prev = 0u; k->mrc.have_prev = 0u;
}

static inline void apk_q_clear(apk_t *k)
{
    k->sad[0] = 0u; k->sad[1] = 0u; k->sp[0] = 0u; k->sp[1] = 0u;
}

/* Copy nsteps 8-byte ring steps from src to dst (both 8-byte aligned). */
static inline void apk_stage(uint32_t *dst, const uint32_t *src, uint32_t nsteps)
{
#if defined(APK_USE_LDM) && defined(__thumb2__)
    uint32_t n4 = nsteps >> 2;
    if (n4) {
        __asm__ volatile(
            "1:\n\t"
            "ldmia %[s]!, {r3, r4, r5, r6, r8, r9, r10, r12}\n\t"
            "stmia %[d]!, {r3, r4, r5, r6, r8, r9, r10, r12}\n\t"
            "subs %[n], %[n], #1\n\t"
            "bne 1b\n\t"
            : [s] "+r"(src), [d] "+r"(dst), [n] "+r"(n4)
            :
            : "r3", "r4", "r5", "r6", "r8", "r9", "r10", "r12", "cc", "memory");
    }
    for (uint32_t i = 0; i < ((nsteps & 3u) << 1); i++) dst[i] = ((const volatile uint32_t *)src)[i];
#else
    for (uint32_t i = 0; i < (nsteps << 1); i++) dst[i] = ((const volatile uint32_t *)src)[i];
#endif
}

/* Quality accumulation over a staged block for the ring words in wmask (bit0 = word 0, bit1 = word 1). */
static inline void apk_quality(apk_t *k, const uint32_t *stg, uint32_t n, uint32_t wmask)
{
    for (uint32_t w = 0; w < 2u; w++) {
        if (!(wmask & (1u << w))) continue;
        uint32_t sad = k->sad[w], sp = k->sp[w];
        for (uint32_t i = 0; i + 1u < n; i += APK_Q_STRIDE) {
            uint32_t a = stg[2u * i + w], b = stg[2u * i + 2u + w];
            uint32_t p0 = (uint32_t)FMK_SMUAD(a, a) >> 8, p1 = (uint32_t)FMK_SMUAD(b, b) >> 8;
            sad += (p1 > p0) ? (p1 - p0) : (p0 - p1);
            sp  += p0 + p1;
        }
        k->sad[w] = sad; k->sp[w] = sp;
    }
}

/* Noise measure ~ 512 * mean|d|z|^2| / mean|z|^2 (pure noise ~ 256-512, clean carrier -> small). */
static inline uint32_t apk_q(uint32_t sad, uint32_t sp)
{
    if (sp == 0u) return 0xfffeu;
    uint32_t q = sad / ((sp >> 9) + 1u);
    return q > 0xfffeu ? 0xfffeu : q;
}

/* Discriminator over one staged block. mode 0/1 = ring word, 2 = MRC of both. */
static inline void apk_block(apk_t *k, const uint32_t *stg, uint32_t n, uint32_t mode, int8_t *out,
                             const int8_t *lut)
{
    const uint32_t la = stg[2u * (n - 1u)], lb = stg[2u * (n - 1u) + 1u];
    if (mode == 2u) {
        fmk_mrc_block(&k->mrc, stg, n, out, lut);
    } else {
        fmk_one_block(&k->st[mode], stg + mode, n, 2u, out, lut);
#ifndef APK_NEG_CONTROL
        k->mrc.pa = la; k->mrc.pb = lb; k->mrc.have_prev = 1u;
#endif
    }
#ifndef APK_NEG_CONTROL
    /* keep the lanes not sent in step, so a switch at the next chunk starts from the true previous sample */
    if (mode != 0u) { k->st[0].pa = la; k->st[0].have_prev = 1u; }
    if (mode != 1u) { k->st[1].pa = lb; k->st[1].have_prev = 1u; }
#else
    (void)la; (void)lb;
#endif
}

/* n steps from ring offset off (steps; the range may wrap) -> out[n]. qmask = words to measure. */
static inline void apk_chunk(apk_t *k, const uint32_t *ring, uint32_t ring_steps, uint32_t off, uint32_t n,
                             uint32_t mode, uint32_t qmask, uint32_t *stg, int8_t *out, const int8_t *lut)
{
    if (ring_steps == 0u) return;
#ifndef APK_NEG_WRAP
    if (off >= ring_steps) off %= ring_steps;   /* a bad offset never indexes outside the ring */
#endif
    while (n) {
        uint32_t nb = n < APK_BLK ? n : APK_BLK;
        if (nb > ring_steps - off) nb = ring_steps - off;
        apk_stage(stg, ring + 2u * off, nb);
        if (qmask) apk_quality(k, stg, nb, qmask);
        apk_block(k, stg, nb, mode, out, lut);
        out += nb; n -= nb; off += nb;
        if (off >= ring_steps) off = 0u;
    }
}

/*
 * Read position and per-record bookkeeping of the stream, shared by the hook loop and the host test, so the
 * ring arithmetic the hook runs is the arithmetic the test checks. rd_off is always < steps, also when a record
 * is longer than the ring (PH_FLAG_TESTVEC: 4096-step vector, 15360-sample records).
 */
#ifndef PH_MIN_CHUNK
#define PH_MIN_CHUNK 1920u   /* do not send records shorter than 1/8 subframe unless the stream ends */
#endif

typedef struct {
    uint64_t rd_idx;         /* producer index of the next sample to send (testvec: from 0) */
    uint32_t rd_off;         /* its ring offset in steps, always < steps */
    uint32_t steps;          /* ring length in steps (> 0) */
    uint32_t live;           /* 1: follow a producer (backlog, latest wins); 0: testvec, always a full chunk */
    uint32_t backlog_max;    /* live: steps waiting above which the reader jumps to the newest chunk */
    uint32_t guard;          /* live: steps kept behind the reported write pointer (posted data may lag it) */
} apk_pos_t;

#ifndef APK_WR_GUARD
#define APK_WR_GUARD 64u
#endif

static inline void apk_pos_init(apk_pos_t *p, uint32_t steps, uint32_t live, uint64_t wr_idx, uint32_t wr_off)
{
    p->steps = steps ? steps : 1u;
    p->live = live;
#ifdef APK_NEG_GUARD
    p->guard = 0u;                                    /* negative control: read up to the pointer (old code) */
#else
    p->guard = live ? APK_WR_GUARD : 0u;
#endif
    p->rd_idx = live ? wr_idx : 0u;
    p->rd_off = live ? wr_off % p->steps : 0u;
    /* old ring (245760 steps): 4 chunks = 4 ms; G2 (65536 steps): 19456 steps (1.27 ms) */
    uint32_t bm = (p->steps >= 4u * PH_CHUNK_SAMPLES) ? p->steps - 3u * PH_CHUNK_SAMPLES : p->steps >> 2;
    if (bm > 4u * PH_CHUNK_SAMPLES) bm = 4u * PH_CHUNK_SAMPLES;
    p->backlog_max = bm;
}

/*
 * Size of the next record. Live: wr_idx / wr_off = producer position; a backlog above backlog_max jumps to the
 * newest PH_CHUNK_SAMPLES (latest wins; *gap = 1, the caller sets PH_HF_GAP and restarts the lanes); returns 0
 * while fewer than PH_MIN_CHUNK samples wait. Header + payload is never a multiple of 1024 bytes, so every
 * record ends with a short USB packet.
 */
static inline uint32_t apk_plan(apk_pos_t *p, uint64_t wr_idx, uint32_t wr_off, uint32_t *gap)
{
    uint32_t n = PH_CHUNK_SAMPLES;
    *gap = 0u;
    if (p->live) {
        uint64_t avail = (wr_idx > p->guard) ? wr_idx - p->guard : 0u;
        uint64_t backlog = (avail > p->rd_idx) ? avail - p->rd_idx : 0u;
        if (backlog > p->backlog_max) {
            uint32_t back = (p->guard + PH_CHUNK_SAMPLES) % p->steps;
            p->rd_idx = avail - PH_CHUNK_SAMPLES;
            p->rd_off = (wr_off % p->steps + p->steps - back) % p->steps;
            *gap = 1u;
            backlog = PH_CHUNK_SAMPLES;
        }
        if (backlog < PH_MIN_CHUNK) return 0u;
        if (backlog < n) n = (uint32_t)backlog;
    }
    if (((n + (uint32_t)sizeof(ph_hdr_t)) & 1023u) == 0u) n--;
    return n;
}

/* After a record of n samples was sent. */
static inline void apk_advance(apk_pos_t *p, uint32_t n)
{
    p->rd_idx += n;
#ifdef APK_NEG_WRAP
    p->rd_off += n;                                   /* the old single-subtraction wrap (negative control) */
    if (p->rd_off >= p->steps) p->rd_off -= p->steps;
#else
    p->rd_off = (p->rd_off + n % p->steps) % p->steps;
#endif
}

/* Selection after a chunk ending at sample index idx_end. Returns 1 if the next chunk must use the other lane. */
static inline uint32_t apk_sel_update(apk_sel_t *s, uint32_t qa, uint32_t qb, uint64_t idx_end)
{
    uint32_t q0 = qa << 4, q1 = qb << 4;
    if (!s->primed) { s->qs[0] = q0; s->qs[1] = q1; s->primed = 1u; }
    else {
        s->qs[0] = s->qs[0] - (s->qs[0] >> 3) + (q0 >> 3);
        s->qs[1] = s->qs[1] - (s->qs[1] >> 3) + (q1 >> 3);
    }
    uint32_t cur = s->lane, oth = cur ^ 1u;
    uint64_t dwell = s->dwell ? s->dwell : APK_DWELL_STEPS;
    if (idx_end - s->last_switch >= dwell && s->qs[oth] * 4u < s->qs[cur] * 3u) {
        s->lane = oth;
        s->last_switch = idx_end;
        return 1u;
    }
    return 0u;
}

/*
 * One record: header + payload. The caller supplies the ring position and the stream state and fills
 * m7_cycles afterwards. mode: 0/1 ring word, 2 MRC. lane_id goes into the header. Returns n.
 */
static inline uint32_t apk_record(apk_t *k, ph_hdr_t *h, int8_t *pay, const uint32_t *ring, uint32_t ring_steps,
                                  uint32_t off, uint64_t sample_index, uint32_t n, uint32_t mode, uint32_t lane_id,
                                  uint32_t qmask, uint32_t seq, uint32_t hflags, uint32_t *stg, const int8_t *lut)
{
    apk_q_clear(k);
    apk_chunk(k, ring, ring_steps, off, n, mode, qmask, stg, pay, lut);
    h->magic = PH_MAGIC;
    h->seq = seq;
    h->sample_index = sample_index;
    h->n = n;
    h->lane = (uint8_t)lane_id;
    h->flags = (uint8_t)hflags;
    h->codes_per_pi = (uint16_t)PH_CODES_PER_PI;
    h->m7_cycles = 0u;
    h->q_a = (qmask & 1u) ? (uint16_t)apk_q(k->sad[0], k->sp[0]) : (uint16_t)0xffffu;
    h->q_b = (qmask & 2u) ? (uint16_t)apk_q(k->sad[1], k->sp[1]) : (uint16_t)0xffffu;
    return n;
}

/* PH_FLAG_TESTVEC vector: xorshift32 I/Q in the 12-bit range, word 0 full amplitude, word 1 half. */
static inline void apk_tv_gen(uint32_t *tv, uint32_t nsteps)
{
    uint32_t x = APK_TV_SEED;
    for (uint32_t k = 0; k < nsteps; k++) {
        for (uint32_t w = 0; w < 2u; w++) {
            x ^= x << 13; x ^= x >> 17; x ^= x << 5;
            int32_t i = (int32_t)(x & 0xfffu) - 2048, q = (int32_t)((x >> 12) & 0xfffu) - 2048;
            if (w) { i >>= 1; q >>= 1; }
            tv[2u * k + w] = (uint32_t)(uint16_t)(int16_t)i | ((uint32_t)(uint16_t)(int16_t)q << 16);
        }
    }
}

/* Expected output of the stream at absolute index idx (testvec, steady state): mode 0/1 word, 2 MRC. */
static inline int8_t apk_tv_expect(const uint32_t *tv, uint64_t idx, uint32_t mode, const int8_t *lut)
{
    if (idx == 0u) return 0;
    uint32_t c = (uint32_t)(idx & (APK_TV_STEPS - 1u)), p = (uint32_t)((idx - 1u) & (APK_TV_STEPS - 1u));
    if (mode == 2u) {
        uint32_t pa = tv[2u * p], pb = tv[2u * p + 1u], a = tv[2u * c], b = tv[2u * c + 1u];
        return fmk_angle(FMK_SMLAD(pb, b, FMK_SMUAD(pa, a)), FMK_SMLSDX(pb, b, FMK_SMUSDX(pa, a)), lut);
    }
    uint32_t pa = tv[2u * p + mode], a = tv[2u * c + mode];
    return fmk_angle(FMK_SMUAD(pa, a), FMK_SMUSDX(pa, a), lut);
}

/* ======================= round 2: the stream driver, shared by the hook and the host test =======================
 * apk_run() is the whole CMD_IQ_STREAM_PH record loop. The hook gives it the device through apk_io_t (ring pointer,
 * DEV_WRITE, VTASK_DELAY, ticks, cycles, stop flag); the host test gives it a simulated producer, clock and USB.
 * What it guarantees (stream/ap_ph_kernel_test.c T5 checks each):
 *  - at most APK_YIELD_RECS records or APK_YIELD_TICKS ticks of work between two sleeps, so the command task (same
 *    priority) always gets the CPU and can post a stop, even when the kernel is slower than real time;
 *  - a stop request ends the stream at the next record boundary, never inside a record (the wire stays aligned);
 *  - a producer that does not move, a pointer outside the ring or a dead pipe end it within APK_STALL_TICKS /
 *    APK_SEND_FAILS ticks; cfg.max_ticks bounds the whole stream (inline mode).
 */
#define APK_STALL_TICKS    500u
#define APK_SEND_FAILS     500u
#define APK_YIELD_RECS     4u
#define APK_YIELD_TICKS    2u
#define APK_CYC_TICKS      2000u                 /* lap estimate from cycles only below this (32-bit counter wraps) */
#define APK_OLD_FOREIGN_LO (0x28000u / 8u)       /* old ring: steps another DMA producer also writes */
#define APK_OLD_FOREIGN_HI (0xa0000u / 8u)

/* a2 of CMD_IQ_STREAM_PH / CMD_AP_BENCH: 0 keep, 3 (7.68 MS/s), 4 (15.36 MS/s); anything else is rejected. */
static inline uint32_t apk_bw_ok(uint32_t bw)
{
#ifdef APK_NEG_BW
    (void)bw; return 1u;                               /* negative control: the old code never rejected a2 */
#else
    return bw == 0u || bw == 3u || bw == 4u;
#endif
}

static inline uint32_t apk_rate_khz(uint32_t bw) { return (bw == 3u) ? 7680u : 15360u; }
static inline uint32_t apk_inline_ok(uint32_t chunks) { return chunks >= 1u && chunks <= AP_PH_INLINE_MAX; }

/* Producer tracker: absolute index from pointer deltas. Laps missed while the reader was away are estimated from
 * the measured cycles (cps256 = cycles per 256 steps) while the 32-bit cycle counter cannot have wrapped, otherwise
 * from ticks at the nominal rate; each estimate that adds laps counts in lap_est. */
typedef struct {
    uint32_t steps, last_off, last_cyc, last_tick;
    uint32_t cps256, steps_per_tick, lap_est;
    uint64_t wr_idx;
} apk_trk_t;

static inline void apk_trk_start(apk_trk_t *r, uint32_t steps, uint32_t off, uint32_t c, uint32_t t, uint32_t spt)
{
    r->steps = steps ? steps : 1u;
    r->last_off = off % r->steps; r->last_cyc = c; r->last_tick = t;
    r->cps256 = 0u; r->steps_per_tick = spt; r->lap_est = 0u;
    r->wr_idx = r->last_off;
}

static inline void apk_trk_update(apk_trk_t *r, uint32_t off, uint32_t c, uint32_t t)
{
    if (off >= r->steps) off %= r->steps;
    uint32_t d = (off >= r->last_off) ? (off - r->last_off) : (off + r->steps - r->last_off);
    uint32_t dt = t - r->last_tick, est = 0u, have = 0u;
    uint32_t cyc_ok = r->cps256 >= 256u && r->cps256 < (1u << 24);
#ifdef APK_NEG_LAPS
    if (dt >= 1000u) { if (dt > 200000u) dt = 200000u; est = dt * r->steps_per_tick; have = 1u; }   /* old order */
    else if (cyc_ok) {
#else
    if (cyc_ok && dt < APK_CYC_TICKS) {
#endif
        uint32_t dc = c - r->last_cyc;
        est = (dc / r->cps256) * 256u + ((dc % r->cps256) * 256u) / r->cps256; have = 1u;
    } else if (dt >= 2u) {
        if (dt > 200000u) dt = 200000u;
        est = dt * r->steps_per_tick; have = 1u;
    }
    if (have && est > d + (r->steps >> 1)) {
        uint32_t laps = (est - d + (r->steps >> 1)) / r->steps;
        r->wr_idx += (uint64_t)laps * r->steps;
        r->lap_est++;
    }
    r->wr_idx += d;
    r->last_off = off; r->last_cyc = c; r->last_tick = t;
}

typedef struct {
    uint32_t chunks, pair, select, mode, lane_id, word, qmask, live;
    uint32_t hflags;                 /* ORed into every record: PH_HF_TESTVEC, AP_PH_HF_INLINE */
    uint32_t foreign_lo, foreign_hi; /* ring steps another producer also writes (lo == hi: none) */
    uint32_t dwell;                  /* selection dwell in steps: 100 ms at the stream rate */
    uint32_t max_ticks;              /* 0 = no limit */
} apk_cfg_t;

/* The request -> stream configuration (same rules for every caller). rate_khz = steps per ms in use. */
static inline void apk_cfg_init(apk_cfg_t *c, uint32_t chunks, uint32_t ant_mask, uint32_t flags, uint32_t rate_khz,
                                uint32_t inl)
{
    if (ant_mask == 0u) ant_mask = 0x04u;
    uint32_t m4 = ant_mask & 0x0fu;
    c->chunks = chunks;
    c->pair = (m4 & (m4 - 1u)) ? 1u : 0u;                 /* two chains: [Ia,Qa,Ib,Qb] per step */
    c->word = (flags & AP_PH_FLAG_WORD1) ? 1u : 0u;
    c->select = (c->pair && (flags & PH_FLAG_SELECT)) ? 1u : 0u;
    c->mode = (c->pair && !c->select && (flags & PH_FLAG_MRC)) ? 2u : c->word;
    c->lane_id = c->pair ? c->mode : (((ant_mask & 0x0cu) == 0x08u) ? 1u : 0u);
    c->qmask = c->pair ? 3u : (1u << c->word);
    c->live = (flags & PH_FLAG_TESTVEC) ? 0u : 1u;
    c->hflags = (c->live ? 0u : PH_HF_TESTVEC) | (inl ? AP_PH_HF_INLINE : 0u);
    c->foreign_lo = 0u; c->foreign_hi = 0u;
#ifndef APK_NEG_FOREIGN
    if (c->live && !(flags & AP_PH_FLAG_RING_G2)) { c->foreign_lo = APK_OLD_FOREIGN_LO; c->foreign_hi = APK_OLD_FOREIGN_HI; }
#endif
    c->dwell = 100u * (rate_khz ? rate_khz : 15360u);
    c->max_ticks = inl ? AP_PH_INLINE_TICKS : 0u;
}

/* Does [off, off + n) on a ring of `steps` (n <= steps, off < steps) touch [lo, hi)? */
static inline uint32_t apk_overlap(uint32_t off, uint32_t n, uint32_t steps, uint32_t lo, uint32_t hi)
{
    if (hi <= lo || n == 0u) return 0u;
    uint32_t e = off + n;
    if (off < hi && e > lo) return 1u;
    return (e > steps && e - steps > lo) ? 1u : 0u;
}

typedef struct {
    void *ctx;
    int (*track)(void *ctx, uint64_t *wr_idx, uint32_t *wr_off);  /* live: 0 ok, else pointer outside the ring */
    int (*write)(void *ctx, const uint8_t *src, uint32_t len);      /* one write: bytes taken (> 0) or <= 0 */
    void (*sleep1)(void *ctx);                                      /* give the CPU away for one tick */
    uint32_t (*tick)(void *ctx);
    uint32_t (*cycles)(void *ctx);
    uint32_t (*stop)(void *ctx);                                    /* 1: a new command waits for the pipe */
} apk_io_t;

typedef struct {
    const apk_io_t *io;
    ap_ph_end_t *e;
    uint32_t live, last_sleep, run_recs;
} apk_rs_t;

static inline void apk_rs_init(apk_rs_t *s, const apk_io_t *io, ap_ph_end_t *e, uint32_t live)
{
    s->io = io; s->e = e; s->live = live; s->run_recs = 0u; s->last_sleep = io->tick(io->ctx);
}

static inline void apk_run_note(apk_rs_t *s)
{
    uint32_t run = s->io->tick(s->io->ctx) - s->last_sleep;
    if (run > s->e->max_run_ticks) s->e->max_run_ticks = run;
    if (s->run_recs > s->e->max_run_recs) s->e->max_run_recs = s->run_recs;
}

static inline void apk_sleep(apk_rs_t *s, uint32_t forced)
{
    apk_run_note(s);
    s->io->sleep1(s->io->ctx);
    s->e->sleeps++;
    if (forced) s->e->yields++;
    s->last_sleep = s->io->tick(s->io->ctx);
    s->run_recs = 0u;
}

/* One record (or the trailer), as many writes as it takes. Never cut by a stop request; gives up after
 * APK_SEND_FAILS failed writes in a row, one tick apart. 0 sent, -1 host gone. */
static inline int apk_send(apk_rs_t *s, const uint8_t *src, uint32_t len)
{
    uint32_t sent = 0u, fails = 0u;
    while (sent < len) {
#ifdef APK_NEG_MIDSTOP
        if (s->io->stop(s->io->ctx)) return -2;           /* negative control: the old mid-record stop */
#endif
        int n = s->io->write(s->io->ctx, src + sent, len - sent);
        if (n > 0) {
            uint32_t u = (uint32_t)n, left = len - sent;
            sent += (u < left) ? u : left;
            fails = 0u;
            continue;
        }
        if (++fails > APK_SEND_FAILS) return -1;
        s->e->send_retries++;
        apk_sleep(s, 0u);
        if (s->live) { uint64_t w; uint32_t o; (void)s->io->track(s->io->ctx, &w, &o); }   /* keep laps counted */
    }
    return 0;
}

/* The trailer: odji_rsp {AP_PH_ODJI_MAGIC, CMD_IQ_STREAM_PH, status, sizeof(ap_ph_end_t)} + a copy of *e. */
static inline void apk_send_end(const apk_io_t *io, ap_ph_end_t *e, uint32_t live, uint32_t status)
{
    uint32_t buf[4u + sizeof(ap_ph_end_t) / 4u];
    apk_rs_t s;
    apk_rs_init(&s, io, e, live);
    e->magic = AP_PH_END_MAGIC;
    e->size = (uint32_t)sizeof(ap_ph_end_t);
    if (status) e->reason = AP_PH_END_REJECT;
    buf[0] = AP_PH_ODJI_MAGIC; buf[1] = CMD_IQ_STREAM_PH; buf[2] = status; buf[3] = (uint32_t)sizeof(ap_ph_end_t);
    const uint32_t *src = (const uint32_t *)(const void *)e;
    for (uint32_t i = 0; i < (uint32_t)(sizeof(ap_ph_end_t) / 4u); i++) buf[4u + i] = src[i];
    (void)apk_send(&s, (const uint8_t *)buf, (uint32_t)sizeof(buf));
}

/*
 * The record loop. ring/steps: the DMA ring (live) or the test vector; bufs: 2 x 32 KiB record buffers;
 * k, sel: zeroed by the caller. Fills e (reason, counters); the caller sends the trailer with apk_send_end().
 */
static inline void apk_run(const apk_cfg_t *cf, const apk_io_t *io, ap_ph_end_t *e, apk_t *k, apk_sel_t *sel,
                           const uint32_t *ring, uint32_t steps, uint8_t *bufs, uint32_t *stg, const int8_t *lut)
{
    apk_rs_t s;
    apk_pos_t pos;
    uint64_t wr_idx = 0u, last_wr;
    uint32_t wr_off = 0u;
    apk_rs_init(&s, io, e, cf->live);
    const uint32_t t0 = s.last_sleep;
    uint32_t last_move = t0;
    if (cf->live) (void)io->track(io->ctx, &wr_idx, &wr_off);
    last_wr = wr_idx;
    apk_pos_init(&pos, steps, cf->live, wr_idx, wr_off);
    steps = pos.steps;
    sel->dwell = cf->dwell;
    const uint64_t start_idx = pos.rd_idx;
    uint32_t mode = cf->mode, lane_id = cf->lane_id, pend = 0u, first = 1u, bufsel = 0u;
    e->reason = AP_PH_END_DONE;
    for (;;) {
        if (cf->chunks && e->records >= cf->chunks) { e->reason = AP_PH_END_DONE; break; }
        if (io->stop(io->ctx)) { e->reason = AP_PH_END_STOP; break; }
        uint32_t now = io->tick(io->ctx);
        if (cf->max_ticks && now - t0 >= cf->max_ticks) { e->reason = AP_PH_END_TIME; break; }
#ifndef APK_NEG_NOYIELD
        if (s.run_recs >= APK_YIELD_RECS || now - s.last_sleep >= APK_YIELD_TICKS) { apk_sleep(&s, 1u); continue; }
#endif
        if (cf->live) {
            if (io->track(io->ctx, &wr_idx, &wr_off) != 0) {
                if (now - last_move > APK_STALL_TICKS) { e->reason = AP_PH_END_TRACK; break; }
                apk_sleep(&s, 0u);
                continue;
            }
            if (wr_idx != last_wr) { last_wr = wr_idx; last_move = now; }
        }
        uint32_t gap = 0u, n = apk_plan(&pos, wr_idx, wr_off, &gap);
        if (gap) { pend |= PH_HF_GAP; apk_reset_prev(k); e->gaps++; }   /* latest wins: jumped, restart lanes */
        if (n == 0u) {
            if (now - last_move > APK_STALL_TICKS) { e->reason = AP_PH_END_STALL; break; }
            apk_sleep(&s, 0u);
            continue;
        }
        const uint32_t rd_off = pos.rd_off;                                /* < steps (apk_pos_t invariant) */
        uint8_t *rec = bufs + (bufsel ? 32768u : 0u);
        bufsel ^= 1u;
        ph_hdr_t *h = (ph_hdr_t *)(void *)rec;
        uint32_t c0 = io->cycles(io->ctx);
        if (cf->select && first) {                                         /* initial lane from the first block */
            uint32_t nb = n < APK_BLK ? n : APK_BLK;
            if (nb > steps - rd_off) nb = steps - rd_off;
            apk_q_clear(k);
            apk_stage(stg, ring + 2u * rd_off, nb);
            apk_quality(k, stg, nb, 3u);
            mode = (apk_q(k->sad[1], k->sp[1]) < apk_q(k->sad[0], k->sp[0])) ? 1u : 0u;
            lane_id = mode;
            sel->lane = mode;
            sel->last_switch = 0u;
        }
        first = 0u;
        apk_record(k, h, (int8_t *)(rec + sizeof(ph_hdr_t)), ring, steps, rd_off, pos.rd_idx - start_idx, n, mode,
                   lane_id, cf->qmask, e->records, pend | cf->hflags, stg, lut);
#ifndef APK_NEG_QFIELD
        if (!cf->pair && lane_id != cf->word) { uint16_t q = h->q_a; h->q_a = h->q_b; h->q_b = q; }  /* q of its antenna */
#endif
        if (apk_overlap(rd_off, n, steps, cf->foreign_lo, cf->foreign_hi)) { h->flags |= AP_PH_HF_FOREIGN; e->foreign++; }
        if (cf->live) {
            if (io->track(io->ctx, &wr_idx, &wr_off) == 0 && wr_idx != last_wr) {
                last_wr = wr_idx; last_move = io->tick(io->ctx);
            }
            if (pos.rd_idx + steps < wr_idx + PH_CHUNK_SAMPLES) { h->flags |= PH_HF_OVERRUN; e->overruns++; }
        }
        h->m7_cycles = io->cycles(io->ctx) - c0;
        pend = 0u;
        int rc = apk_send(&s, rec, (uint32_t)sizeof(ph_hdr_t) + n);
        if (rc != 0) { e->reason = (rc == -2) ? AP_PH_END_STOP : AP_PH_END_SEND; break; }
        apk_advance(&pos, n);
        e->records++; e->samples += n; s.run_recs++;
        if (cf->select && apk_sel_update(sel, h->q_a, h->q_b, pos.rd_idx - start_idx)) {
            mode = sel->lane;
            lane_id = mode;
            pend |= PH_HF_LANE_SWITCH;
            e->switches++;
        }
    }
    apk_run_note(&s);
}

#endif /* AP_PH_KERNEL_H */
