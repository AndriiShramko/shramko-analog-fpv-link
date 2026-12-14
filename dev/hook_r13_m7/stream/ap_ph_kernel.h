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
#include "ap_abs8_kernel.h"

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
    uint32_t a8p[2];        /* round 6 ABS8-D2: last absolute phase per ring word (0 at start and after a gap) */
    uint32_t qn[2];         /* round 7: power samples summed into sp (for the amplitude floor of apk_qk) */
#if defined(ABS8_DCTRK) && !defined(ABS8_NO_PLAIN) && defined(__arm__)
#error "ABS8_DCTRK does not fit the 24 KiB hook ITCM with the plain ABS8 kernel (36 B over): add -DABS8_NO_PLAIN=1"
#endif
#ifdef ABS8_D2X
    abs8_hb_t hb;           /* opt-in ABS8_D2_HB: half-band history of the stream sent (zeroed with a8p) */
#ifdef ABS8_DCTRK
    abs8_dc_t dc;           /* opt-in ABS8_DCTRK: I/Q DC tracker of the ring word sent (kept across gaps; gate reset) */
    uint32_t dcl;           /* the ring word dc belongs to; a lane switch zeroes dc (abs8_dc_lane) */
#endif
#endif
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
    k->a8p[0] = 0u; k->a8p[1] = 0u;
#ifdef ABS8_D2X
    k->hb.a = 0; k->hb.b = 0; k->hb.ep = 0;
#ifdef ABS8_DCTRK
    k->dc.m = 0;                                    /* gate closed; the DC estimate itself is kept across a gap */
#endif
#endif
}

static inline void apk_q_clear(apk_t *k)
{
    k->sad[0] = 0u; k->sad[1] = 0u; k->sp[0] = 0u; k->sp[1] = 0u; k->qn[0] = 0u; k->qn[1] = 0u;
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

/* Round 11 (AP_PH_FLAG_X2): copy every other 8-byte ring step (decimate by 2, pick-one): nsteps steps out, 2 x nsteps
 * read. Same input words per output step as apk_stage (LDRD instead of an 8-word LDM). */
static inline void apk_stage2(uint32_t *dst, const uint32_t *src, uint32_t nsteps)
{
#if defined(APK_USE_LDM) && defined(__thumb2__)
    uint32_t n2 = nsteps >> 1;
    if (n2) {
        __asm__ volatile(
            "1:\n\t"
            "ldrd r3, r4, [%[s]], #16\n\t"
            "ldrd r5, r6, [%[s]], #16\n\t"
            "stmia %[d]!, {r3, r4, r5, r6}\n\t"
            "subs %[n], %[n], #1\n\t"
            "bne 1b\n\t"
            : [s] "+r"(src), [d] "+r"(dst), [n] "+r"(n2)
            :
            : "r3", "r4", "r5", "r6", "cc", "memory");
    }
    if (nsteps & 1u) { dst[0] = ((const volatile uint32_t *)src)[0]; dst[1] = ((const volatile uint32_t *)src)[1]; }
#else
    for (uint32_t i = 0; i < nsteps; i++) {
        dst[2u * i] = ((const volatile uint32_t *)src)[4u * i];
        dst[2u * i + 1u] = ((const volatile uint32_t *)src)[4u * i + 1u];
    }
#endif
}

/* Quality accumulation over a staged block for the ring words in wmask (bit0 = word 0, bit1 = word 1). */
static inline void apk_quality(apk_t *k, const uint32_t *stg, uint32_t n, uint32_t wmask)
{
    for (uint32_t w = 0; w < 2u; w++) {
        if (!(wmask & (1u << w))) continue;
        uint32_t sad = k->sad[w], sp = k->sp[w], qn = k->qn[w];
        for (uint32_t i = 0; i + 1u < n; i += APK_Q_STRIDE) {
            uint32_t a = stg[2u * i + w], b = stg[2u * i + 2u + w];
            uint32_t p0 = (uint32_t)FMK_SMUAD(a, a) >> 8, p1 = (uint32_t)FMK_SMUAD(b, b) >> 8;
            sad += (p1 > p0) ? (p1 - p0) : (p0 - p1);
            sp  += p0 + p1;
            qn  += 2u;
        }
        k->sad[w] = sad; k->sp[w] = sp; k->qn[w] = qn;
    }
}

/* Noise measure ~ 512 * mean|d|z|^2| / mean|z|^2 (pure noise ~ 256-512, clean carrier -> small). */
static inline uint32_t apk_q(uint32_t sad, uint32_t sp)
{
    if (sp == 0u) return 0xfffeu;
    uint32_t q = sad / ((sp >> 9) + 1u);
    return q > 0xfffeu ? 0xfffeu : q;
}

/*
 * Round 7 (brief step 4): q of ring word w with an amplitude floor. A lane without signal (near-zero samples) has
 * almost no |z|^2 fluctuation, so apk_q called it clean (q ~ 0) and SELECT sat on it for >= 100 ms (drone window 1:
 * lane0 28.9 % of records, 3.8 switches/s). Mean (|z|^2 >> 8) below APK_Q_FLOOR -> 0xfffe (worst).
 * Floor from the no-signal captures laneB-hw/antAB/ab_a.ph / ab_b.ph (ABS8, 400 records, no drone): 68.0 / 65.4 % of
 * the bytes are the 4 diagonal codes (|I|, |Q| < 16 LSB) -> Gaussian noise sigma ~12 LSB per component, mean |z|^2
 * ~290 (mean of |z|^2 >> 8 ~0.7). Floor 4 = mean |z|^2 1024 = rms |z| 32 LSB, ~8.5 dB above that noise.
 */
#ifndef APK_Q_FLOOR
#define APK_Q_FLOOR 4u
#endif
static inline uint32_t apk_qk(const apk_t *k, uint32_t w)
{
#ifndef APK_NEG_QFLOOR
    if (k->sp[w] < APK_Q_FLOOR * k->qn[w]) return 0xfffeu;         /* negative control: no floor (old apk_q) */
#endif
    return apk_q(k->sad[w], k->sp[w]);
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

/*
 * Round 6 (brief step 2): copy n output bytes from the zero-wait output block (ITCM) into the HOOK_RAM record with
 * LDM/STM bursts of 8 words (HOOK_RAM single stores cost ~8 cyc/byte, bursts are several times cheaper). dst and
 * src word-aligned for the burst part; the tail (and any misaligned call) goes word/byte-wise.
 */
static inline void apk_copy_out(uint8_t *dst, const uint8_t *src, uint32_t n)
{
#ifdef APK_NEG_OB
    n &= ~31u;                                         /* mutation: the tail of every block is lost */
#endif
    if (((((uintptr_t)dst) | ((uintptr_t)src)) & 3u) == 0u) {
#if defined(APK_USE_LDM) && defined(__thumb2__)
        uint32_t n32 = n >> 5;
        if (n32) {
            __asm__ volatile(
                "1:\n\t"
                "ldmia %[s]!, {r3, r4, r5, r6, r8, r9, r10, r12}\n\t"
                "stmia %[d]!, {r3, r4, r5, r6, r8, r9, r10, r12}\n\t"
                "subs %[n], %[n], #1\n\t"
                "bne 1b\n\t"
                : [s] "+r"(src), [d] "+r"(dst), [n] "+r"(n32)
                :
                : "r3", "r4", "r5", "r6", "r8", "r9", "r10", "r12", "cc", "memory");
            n &= 31u;
        }
#endif
        for (; n >= 4u; n -= 4u, dst += 4, src += 4)
            *(uint32_t *)(void *)dst = *(const uint32_t *)(const void *)src;
    }
    for (; n; n--) *dst++ = *src++;
}

/* Round 6 kernel choice of a chunk: abs8 0 = FM (fm_mrc_lut.h), 1 = ABS8, 2 = ABS8-D2 (folded table a8, 32 KiB);
   ob = zero-wait output block (APK_BLK bytes) or NULL (kernel stores go straight into the record). */
typedef struct {
    const uint8_t *a8;
    uint8_t       *ob;
    uint32_t       abs8;
    void         (*blk)(void *bctx);   /* round 8 step 3: called after every block when set (DEV_WRITE pieces) */
    void          *bctx;
    uint32_t       stride;             /* round 11 (AP_PH_FLAG_X2): 2 = every other ring step (decimate); 0 or 1 = all */
} apk_kc_t;

/*
 * n steps from ring offset off (steps; the range may wrap) -> out. qmask = words to measure. Returns the output
 * bytes (n, or n / 2 for ABS8-D2; n even there). Round 6: a block that crosses the ring end is staged in two parts,
 * so every block but the last has APK_BLK steps and every output block starts word-aligned.
 */
#ifndef APK_NOINLINE
#define APK_NOINLINE   /* the hook defines it as noinline: one copy of the chunk kernel in the 24 KiB ITCM */
#endif
static APK_NOINLINE uint32_t apk_chunk_x(apk_t *k, const uint32_t *ring, uint32_t ring_steps, uint32_t off, uint32_t n,
                                   uint32_t mode, uint32_t qmask, uint32_t *stg, uint8_t *out, const int8_t *lut,
                                   const apk_kc_t *kc)
{
    if (ring_steps == 0u) return 0u;
#ifndef APK_NEG_WRAP
    if (off >= ring_steps) off %= ring_steps;   /* a bad offset never indexes outside the ring */
#endif
    const uint32_t a8 = (kc && kc->a8) ? kc->abs8 : 0u;
    uint8_t *ob = kc ? kc->ob : (uint8_t *)0;
    uint32_t total = 0u;
    const uint32_t s2 = (kc && kc->stride == 2u && ring_steps >= 4u * APK_BLK) ? 1u : 0u;   /* round 11 */
    while (n) {
        uint32_t nb = n < APK_BLK ? n : APK_BLK;
        if (s2) {                                            /* 2 x nb ring steps; off + 2 n1 reaches the ring end */
            if (a8 == 2u && nb > 1u) nb &= ~1u;
            uint32_t n1 = (ring_steps - off + 1u) >> 1;
            if (n1 > nb) n1 = nb;
            apk_stage2(stg, ring + 2u * off, n1);
            if (n1 < nb) apk_stage2(stg + 2u * n1, ring + 2u * (off + 2u * n1 - ring_steps), nb - n1);
            off += 2u * nb;
            while (off >= ring_steps) off -= ring_steps;
        } else {
        uint32_t n1 = (nb > ring_steps - off) ? ring_steps - off : nb;
        if (n1 < nb && nb - n1 > ring_steps) nb = n1;        /* ring shorter than a block: no two-part staging */
        if (a8 == 2u && nb > 1u) nb &= ~1u;
        if (n1 > nb) n1 = nb;
        apk_stage(stg, ring + 2u * off, n1);
        if (n1 < nb) apk_stage(stg + 2u * n1, ring, nb - n1);
        off += nb;
        if (off >= ring_steps) off -= ring_steps;
        }
        if (qmask) apk_quality(k, stg, nb, qmask);
        uint8_t *dst = ob ? ob : out;
        uint32_t nbytes = nb;
        if (a8 == 0u) {
#ifndef APK_NO_FM
            apk_block(k, stg, nb, mode, (int8_t *)dst, lut);
#else
            (void)lut;          /* margin step 0: hook built without AP_HOOK_FM (FM rejected before the loop) */
#endif
        } else {
            const uint32_t w = mode & 1u;
#ifdef ABS8_D2X
#ifdef ABS8_DCTRK
            if (a8 == 2u) { abs8_dc_lane(&k->dc, &k->dcl, w);
                            abs8f_d2x_block(stg + w, 2u, nb, (int8_t *)dst, kc->a8, &k->a8p[w], &k->hb, &k->dc);
                            nbytes = nb >> 1; }
#else
            if (a8 == 2u) { abs8f_d2x_block(stg + w, 2u, nb, (int8_t *)dst, kc->a8, &k->a8p[w], &k->hb, 0);
                            nbytes = nb >> 1; }
#endif
#else
            if (a8 == 2u) { abs8f_d2_block(stg + w, 2u, nb, (int8_t *)dst, kc->a8, &k->a8p[w]); nbytes = nb >> 1; }
#endif
#ifdef ABS8_NO_PLAIN   /* opt-in: no plain ABS8 kernel (312 B of ITCM back); apk_run refuses such a stream.
                          Known, untested on hardware, host-side only: the hook's bench (s2_ap_hook.c bench_kx ABS8
                          rows and the ABS8 + ob record loop) still asks for plain ABS8 here; it gets 0 bytes, so its
                          ABS8 timings are of an empty kernel, and the ABS8 record loop counts rl_fail and sends the
                          record buffer with a stale payload. */
            else          { nbytes = 0u; }
#else
            else          { abs8f_block(stg + w, 2u, nb, dst, kc->a8); k->a8p[w] = dst[nb - 1u]; }
#endif
            k->a8p[w ^ 1u] = abs8f_code(stg[2u * (nb - 1u) + (w ^ 1u)], kc->a8);   /* the other lane kept in step */
        }
        if (ob) apk_copy_out(out, ob, nbytes);
        out += nbytes; total += nbytes; n -= nb;
        if (kc && kc->blk) kc->blk(kc->bctx);            /* round 8 step 3: one piece of the previous record */
    }
    return total;
}

static inline void apk_chunk(apk_t *k, const uint32_t *ring, uint32_t ring_steps, uint32_t off, uint32_t n,
                             uint32_t mode, uint32_t qmask, uint32_t *stg, int8_t *out, const int8_t *lut)
{
    (void)apk_chunk_x(k, ring, ring_steps, off, n, mode, qmask, stg, (uint8_t *)out, lut, (const apk_kc_t *)0);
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
    uint32_t keep;           /* round 8: steps of backlog kept after a skip (PH_CHUNK_SAMPLES; YIELD0: 2 chunks) */
    uint32_t seen;           /* round 8: largest backlog seen before a skip (trailer backlog_max_seen) */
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
    p->keep = PH_CHUNK_SAMPLES;
    p->seen = 0u;
}

/* Round 8 step 2 (YIELD0): skip once more than 3 chunks wait and keep 2, so a hole is ~1 chunk (1 ms) and the
 * reader stays <= 3 ms behind under a permanent backlog (old rule: skip at 4, keep 1 = 3 ms holes). Rings too short
 * for that (G2: backlog_max 19456) keep the old rule. */
#define APK_Y0_SKIP_CHUNKS 3u
/* round 12 step 3: k = APK_Y0_SKIP_CHUNKS, or 2 with AP_PH_FLAG_SKIP2 (skip at 2 chunks, keep 1) */
static inline void apk_pos_y0(apk_pos_t *p, uint32_t k)
{
#ifndef APK_NEG_Y0SKIP
    if (p->live && p->backlog_max >= k * PH_CHUNK_SAMPLES) {
        p->backlog_max = k * PH_CHUNK_SAMPLES;
        p->keep = (k - 1u) * PH_CHUNK_SAMPLES;
    }
#else
    (void)p; (void)k;
#endif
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
        if (backlog > p->seen) p->seen = (backlog > 0xffffffffull) ? 0xffffffffu : (uint32_t)backlog;
        if (backlog > p->backlog_max) {
            uint32_t back = (p->guard + p->keep) % p->steps;
            p->rd_idx = avail - p->keep;
            p->rd_off = (wr_off % p->steps + p->steps - back) % p->steps;
            *gap = 1u;
            backlog = p->keep;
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
static APK_NOINLINE uint32_t apk_record_x(apk_t *k, ph_hdr_t *h, int8_t *pay, const uint32_t *ring, uint32_t ring_steps,
                                    uint32_t off, uint64_t sample_index, uint32_t n, uint32_t mode, uint32_t lane_id,
                                    uint32_t qmask, uint32_t seq, uint32_t hflags, uint32_t *stg, const int8_t *lut,
                                    const apk_kc_t *kc)
{
    const uint32_t a8 = (kc && kc->a8) ? kc->abs8 : 0u;
    apk_q_clear(k);
    uint32_t bytes = apk_chunk_x(k, ring, ring_steps, off, n, mode, qmask, stg, (uint8_t *)pay, lut, kc);
    h->magic = PH_MAGIC;
    h->seq = seq;
    h->sample_index = sample_index;
    h->n = bytes;
    h->lane = (uint8_t)lane_id;
    h->flags = (uint8_t)(hflags | (a8 ? AP_PH_HF_ABS8 : 0u) | (a8 == 2u ? AP_PH_HF_D2 : 0u));
    h->codes_per_pi = (uint16_t)(a8 ? ABS8_CODES_PER_PI : PH_CODES_PER_PI);
    h->m7_cycles = 0u;
    h->q_a = (qmask & 1u) ? (uint16_t)apk_qk(k, 0u) : (uint16_t)0xffffu;
    h->q_b = (qmask & 2u) ? (uint16_t)apk_qk(k, 1u) : (uint16_t)0xffffu;
    return bytes;
}

static inline uint32_t apk_record(apk_t *k, ph_hdr_t *h, int8_t *pay, const uint32_t *ring, uint32_t ring_steps,
                                  uint32_t off, uint64_t sample_index, uint32_t n, uint32_t mode, uint32_t lane_id,
                                  uint32_t qmask, uint32_t seq, uint32_t hflags, uint32_t *stg, const int8_t *lut)
{
    return apk_record_x(k, h, pay, ring, ring_steps, off, sample_index, n, mode, lane_id, qmask, seq, hflags, stg, lut,
                        (const apk_kc_t *)0);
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
        return fmk_angle_sel(FMK_SMLAD(pb, b, FMK_SMUAD(pa, a)), FMK_SMLSDX(pb, b, FMK_SMUSDX(pa, a)), lut);
    }
    uint32_t pa = tv[2u * p + mode], a = tv[2u * c + mode];
    return fmk_angle_sel(FMK_SMUAD(pa, a), FMK_SMUSDX(pa, a), lut);
}

/* Round 6: expected ABS8 testvec byte (d2 0) at step idx, or the ABS8-D2 byte of the pair (idx, idx + 1), idx even;
   ft = folded table; p0 = 1: the previous phase is 0 (stream start or the first pair after a gap). */
static inline int8_t apk_tv_expect_a8(const uint32_t *tv, uint64_t idx, uint32_t word, const uint8_t *ft, uint32_t d2,
                                      uint32_t p0)
{
    uint32_t a = abs8f_code(tv[2u * (uint32_t)(idx & (APK_TV_STEPS - 1u)) + word], ft);
    if (!d2) return (int8_t)(uint8_t)a;
    uint32_t p = (p0 || idx == 0u) ? 0u : abs8f_code(tv[2u * (uint32_t)((idx - 1u) & (APK_TV_STEPS - 1u)) + word], ft);
    uint32_t b = abs8f_code(tv[2u * (uint32_t)((idx + 1u) & (APK_TV_STEPS - 1u)) + word], ft);
    return (int8_t)(((int32_t)(int8_t)(uint8_t)(a - p) + (int32_t)(int8_t)(uint8_t)(b - a)) >> 1);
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
#define APK_NF_N 4u
typedef struct {
    uint32_t steps, last_off, last_cyc, last_tick;
    uint32_t cps256, steps_per_tick, lap_est;
    uint64_t wr_idx;
    uint32_t rejects;        /* round 8: readings refused by the clock check (apk_trk_update) */
    /* round 11 / 12 (AP_PH_FLAG_X2, apk_trk_adapt): data below cls_end is classified, class x2 (0 = 1x, 1 = 2x); the
       newest flip lies in [flip_lo, flip_hi): below flip_lo the class is x2_lo, from flip_hi on it is x2. */
    uint32_t adapt, x2, x2_lo, flips, wins, x2_wins, resyncs;
    uint64_t cls_end, flip_lo, flip_hi, dec_out;
    /* round 12 (X2 v2): CUR_NF is the rate key. nf = CUR_NF at this reading (the caller sets it before
       apk_trk_update while `learn` is set). The map nf_v -> 1 ms window counts nf_c1 / nf_c2 survives apk_trk_start
       (the arm probe learns it); apk_nf_reset clears it. */
    uint32_t learn, nf, nf_last, margin, mixed, pend, nf_chg, nf_more;
    uint64_t pend_lo, pend_hi;
    uint32_t lw_nf, lw_cyc, lw_tick, lw_n, lw_dirty;
    uint64_t lw_idx;
    uint32_t nf_v[APK_NF_N], nf_c1[APK_NF_N], nf_c2[APK_NF_N];
    /* round 12 step 2 (AP_PH_FLAG_TM, apk_tm): open deficit tm_def (1x steps) since ring index tm_idx; decided stalls
       tm_q (1x steps, even) wait at ring index tm_qi for the reader; tm_n stalls decided, tm_sum their steps */
    uint32_t tm, tm_def, tm_hold, tm_chg, tm_q, tm_n, tm_sum;
    uint64_t tm_idx, tm_qi;
} apk_trk_t;

static inline void apk_trk_start(apk_trk_t *r, uint32_t steps, uint32_t off, uint32_t c, uint32_t t, uint32_t spt)
{
    r->steps = steps ? steps : 1u;
    r->last_off = off % r->steps; r->last_cyc = c; r->last_tick = t;
    r->cps256 = 0u; r->steps_per_tick = spt; r->lap_est = 0u;
    r->wr_idx = r->last_off;
    r->rejects = 0u;
    r->adapt = 0u; r->learn = 0u; r->lw_n = 0u; r->tm = 0u;
}

static inline void apk_nf_reset(apk_trk_t *r)
{
    for (uint32_t i = 0; i < APK_NF_N; i++) { r->nf_v[i] = 0u; r->nf_c1[i] = 0u; r->nf_c2[i] = 0u; }
    r->mixed = 0u; r->nf_more = 0u; r->lw_n = 0u;
}

/*
 * Round 12 (X2 v2; lb11: the round-11 pointer-rate windows of 0.25 ms were mostly "ambiguous" on the real pointer,
 * gaps 4181 in 15 s, while armdiag's 1 ms intervals class it cleanly: BAD x1 349 / x2 211 / stall 32, each NF one
 * rate). The rate key is CUR_NF:
 * - learning (learn = 1: the arm probe and the stream): a window runs from one reading to the first one >= 1 ms of
 *   cycles later (<= 3 ms), with the same NF at both ends and no stalled interval between its readings (an interval
 *   of >= 1920 expected steps that moved < 1/4 of them: stall or frozen reading; a half stall + 2x inside one
 *   interval still reads 1x: the 4:1 majority below absorbs it, armdiag saw x1 349 / x2 0 and x1 0 / x2 211). Its rate q = moved / expected x 1000 counts 1x (850..1150) or 2x (1700..2300) for that NF. An NF is
 *   known at >= APK_NF_KNOW windows of one class with the other <= 1/4 of it; `mixed` once both rates are known.
 * - classification (adapt = 1): data below cls_end has class x2. An NF change between two readings makes the data from
 *   cls_end (pend_lo) to the newest reading + margin (pend_hi) unsure; nothing more is classified while the new NF's
 *   rate is unknown. When it is known: another rate, or more than one change while unsure (an unlearned NF in
 *   between) = a flip: flip_lo = pend_lo, flip_hi = pend_hi, the reader finishes the old segment and skips the stretch
 *   (one GAP); the same rate after one change = no flip, no gap (GOOD: both NFs 1x). While `mixed`, cls_end lags the
 *   newest reading by `margin` steps (the DMA rate may change before CUR_NF does); otherwise it follows the reading.
 *   Residual risk (not measured): the first change into a never-seen 2x NF before `mixed` is set passes up to the
 *   lead of the rate over CUR_NF as 1x; margin covers |lead| <= margin / 2 ms at 2x on both sides afterwards.
 */
#define APK_NF_LWIN    15360u    /* learning window: >= 1 ms of cycles at 1x (armdiag's interval), <= 3 ms */
#define APK_NF_LMIN    2u        /* readings per window: 2 = any (a reader with no classified data reads once per
                                    tick: 4 deadlocked T13b); denser readings expose a stall inside (lw_dirty) */
#define APK_NF_KNOW    4u        /* windows of one class for a known rate (the other class <= 1/4 of it) */
#define APK_NF_SAT     200u      /* counts halve here */
#define APK_X2_MARGIN  15360u    /* default margin each side of a rate change: 0.5 ms at 2x (a3 bits 5-6 = 0) */

static inline uint32_t apk_nf_find(const apk_trk_t *r, uint32_t nf)   /* slot of nf, else the first free, else N */
{
    uint32_t k = 0u;
    while (k < APK_NF_N && (r->nf_c1[k] | r->nf_c2[k]) && r->nf_v[k] != nf) k++;
    return k;
}

/* rate class of nf: 0 unknown, 1 = 1x, 2 = 2x */
static inline uint32_t apk_nf_class(const apk_trk_t *r, uint32_t nf)
{
    const uint32_t k = apk_nf_find(r, nf);
    if (k >= APK_NF_N) return 0u;
    const uint32_t a = r->nf_c1[k], b = r->nf_c2[k];
    if (a >= APK_NF_KNOW && 4u * b <= a) return 1u;
    if (b >= APK_NF_KNOW && 4u * a <= b) return 2u;
    return 0u;
}

static APK_NOINLINE void apk_nf_count(apk_trk_t *r, uint32_t nf, uint32_t cl)
{
    const uint32_t k = apk_nf_find(r, nf);
    if (k >= APK_NF_N) { r->nf_more++; return; }
    r->nf_v[k] = nf;
    if (cl == 1u) r->nf_c1[k]++; else r->nf_c2[k]++;
    if (r->nf_c1[k] >= APK_NF_SAT || r->nf_c2[k] >= APK_NF_SAT) { r->nf_c1[k] >>= 1; r->nf_c2[k] >>= 1; }
    uint32_t m = 0u;
    for (uint32_t i = 0; i < APK_NF_N; i++) m |= 1u << apk_nf_class(r, r->nf_v[i]);
    if ((m & 6u) == 6u) r->mixed = 1u;                         /* sticky until apk_nf_reset */
}

/* One reading (after the index update): est = expected 1x steps of this interval (0 = unknown), d = steps moved. */
static APK_NOINLINE void apk_nf_learn(apk_trk_t *r, uint32_t c, uint32_t t, uint32_t est, uint32_t d)
{
    if (r->lw_n == 0u || r->nf != r->lw_nf) {
        r->lw_nf = r->nf; r->lw_idx = r->wr_idx; r->lw_cyc = c; r->lw_tick = t; r->lw_n = 1u; r->lw_dirty = 0u;
        return;
    }
    r->lw_n++;
    if (est >= 1920u && 4u * d < est) r->lw_dirty = 1u;
    const uint32_t dt = t - r->lw_tick, dc = c - r->lw_cyc;
    uint32_t ew;
    if (r->cps256 >= 256u && r->cps256 < (1u << 24) && dt < APK_CYC_TICKS)
        ew = (dc / r->cps256) * 256u + ((dc % r->cps256) * 256u) / r->cps256;
    else
        ew = (dt > 100000u ? 100000u : dt) * r->steps_per_tick;
    if (ew < APK_NF_LWIN) return;
    const uint64_t dw64 = r->wr_idx - r->lw_idx;
    if (!r->lw_dirty && r->lw_n >= APK_NF_LMIN && ew <= 3u * APK_NF_LWIN && ew <= (r->steps >> 2) && dw64 < 3ull * ew) {
        const uint32_t q = ((uint32_t)dw64 * 1000u) / ew;      /* dw < 3 ew <= 138240: no 32-bit overflow */
        const uint32_t cl = (q >= 850u && q <= 1150u) ? 1u : (q >= 1700u && q <= 2300u) ? 2u : 0u;
        if (cl) { apk_nf_count(r, r->nf, cl); r->wins++; r->x2_wins += cl >> 1; }
    }
    r->lw_idx = r->wr_idx; r->lw_cyc = c; r->lw_tick = t; r->lw_n = 1u; r->lw_dirty = 0u;
}

/* The far end of an unsure stretch also covers a frozen pointer reading (T13i): + 2 ticks at 1x = a 1-tick freeze of a
   2x writer (armdiag r_max 4.0). A freshness test (rate of the reading interval) let partly frozen intervals through
   (T13i 50697 steps misread), so the allowance is always added: ~1 ms of 2x data per rate change. */
static APK_NOINLINE void apk_trk_nf(apk_trk_t *r)
{
    const uint64_t P = r->wr_idx;
    if (r->nf != r->nf_last) {                                 /* CUR_NF changed since the previous reading */
        r->nf_chg++;
        if (!r->pend) r->pend_lo = r->cls_end;
        r->pend_hi = P + r->margin + 2u * r->steps_per_tick;
        r->pend++;
        r->nf_last = r->nf;
    }
    if (r->pend) {
        const uint32_t cl = apk_nf_class(r, r->nf);
        if (cl == 0u) return;                                  /* rate of this NF not known yet */
#ifndef APK_NEG_NFPEND
        if (cl - 1u != r->x2 || r->pend > 1u) {
#else
        if (cl - 1u != r->x2) {                                /* negative control: an unlearned NF in between ignored */
#endif
            r->flips++; r->x2_lo = r->x2; r->x2 = cl - 1u;
            r->flip_lo = r->pend_lo; r->flip_hi = r->pend_hi; r->cls_end = r->pend_hi;
        }
        r->pend = 0u;
    }
    const uint32_t lag = r->mixed ? r->margin : 0u;
    if (P > r->cls_end + lag) r->cls_end = P - lag;
}

/* margin: steps skipped each side of a rate change (apk_cfg_t.x2m) */
static inline void apk_trk_adapt(apk_trk_t *r, uint32_t margin)
{
    r->adapt = 1u; r->learn = 1u; r->x2 = 0u; r->x2_lo = 0u;
    r->flips = 0u; r->wins = 0u; r->x2_wins = 0u; r->resyncs = 0u; r->dec_out = 0u; r->nf_chg = 0u;
    r->cls_end = r->wr_idx; r->flip_lo = 0u; r->flip_hi = 0u;
#ifdef APK_NEG_NFMARGIN
    margin = 0u;                                               /* negative control: no margin at a rate change */
#endif
    r->margin = margin; r->pend = 1u; r->pend_lo = r->wr_idx; r->pend_hi = r->wr_idx; r->nf_last = r->nf;
    r->lw_n = 0u;
}

/* Round 8 step 1: slack of the clock check, in steps (DMA bursts are 4-8 steps; 4096 = 0.27 ms at 15.36 MS/s). */
#define APK_TRK_SLACK 4096u

/*
 * Round 12 step 2 (AP_PH_FLAG_TM): writer stalls into the index (the daemon's 28 ms "age" = ~1.85 % of wall time lost
 * in stalls). One accepted reading: est = expected steps of the interval at the current class rate, d = moved. Slow
 * (d < 7/8 est): the deficit grows (opened at the ring index of the first slow reading = where the writer stopped).
 * Fast (d > 9/8 est): a frozen reading catching up pays the deficit back. Nominal: an open deficit >= APK_TM_MIN is
 * a stall (queued for the reader at its index), a smaller one is clock noise (dropped). In adapt mode the deficit is
 * held at 0 for 1 ms of expected steps after each CUR_NF change (the rate may lead or trail CUR_NF there, and the
 * flip's skip already accounts for that stretch). Residual: the slow part of a stall's first interval below 1/8 of
 * it, and stalls inside that 1 ms, are not counted.
 */
#define APK_TM_MIN 1920u
#ifndef APK_COLD
#define APK_COLD
#endif
static APK_NOINLINE APK_COLD void apk_tm(apk_trk_t *r, uint32_t est, uint32_t d)
{
#ifdef APK_NEG_TM
    (void)r; (void)est; (void)d; return;                      /* negative control: no time model */
#endif
    if (!est || est >= (r->steps >> 1)) return;               /* no clock, or laps estimated */
    if (r->nf_chg != r->tm_chg) { r->tm_chg = r->nf_chg; r->tm_hold = r->steps_per_tick; }
    if (r->tm_hold) { r->tm_hold = (est >= r->tm_hold) ? 0u : r->tm_hold - est; r->tm_def = 0u; return; }
    const uint32_t s = r->adapt ? r->x2 : 0u;                 /* est and d at the class rate; the deficit in 1x */
    if (8u * d < 7u * est) {
        if (!r->tm_def) r->tm_idx = r->wr_idx;
        r->tm_def += (est - d) >> s;
    } else if (8u * d > 9u * est) {
        const uint32_t x = (d - est) >> s;
        r->tm_def = (r->tm_def > x) ? r->tm_def - x : 0u;
    } else {
        if (r->tm_def >= APK_TM_MIN) {
            if (!r->tm_q) r->tm_qi = r->tm_idx;
            r->tm_q += r->tm_def & ~1u; r->tm_n++; r->tm_sum += r->tm_def & ~1u;
        }
        r->tm_def = 0u;
    }
}

static APK_NOINLINE APK_COLD void apk_tm_start(apk_trk_t *r)
{
    r->tm = 1u; r->tm_def = 0u; r->tm_hold = 0u; r->tm_chg = r->nf_chg; r->tm_q = 0u; r->tm_n = 0u; r->tm_sum = 0u;
}

/* The record about to be read at ring index rd (n output steps, stride 1 << sh): a decided stall is added to *v (the
   sample index) where the reader reaches its ring index (*gap = 1); the reader waits (0) at an undecided one; a record
   that would cross it ends there. 64-bit values only compared and added (no 64-bit shifts in the hook). */
static APK_NOINLINE APK_COLD uint32_t apk_tm_plan(apk_trk_t *M, uint64_t rd, uint32_t n, uint32_t sh, uint64_t *v, uint32_t *gap)
{
    if (!n) return 0u;
    const uint64_t at = M->tm_q ? M->tm_qi : (M->tm_def >= APK_TM_MIN ? M->tm_idx : ~0ull);
    const uint64_t rem = (at > rd) ? at - rd : 0u;
    if (rem < (PH_MIN_CHUNK << sh)) {
        if (!M->tm_q) return 0u;
        *v += M->tm_q; M->tm_q = 0u; *gap = 1u;
    } else if (rem < (n << sh)) {
        n = (uint32_t)rem >> sh;
        if (((n + (uint32_t)sizeof(ph_hdr_t)) & 1023u) == 0u) n--;
    }
    return n;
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
#ifndef APK_NEG_TRK
    /* Round 8 step 1 (r6: stream_steps grew at 21.7 MS/s with lap_est 0, i.e. ~517 pointer readings in 20 s moved
     * the index by about a lap more than the clock allows; d2_old's start measure saw 30736 steps in 1.0 ms): a
     * reading further ahead than the clock says (a backward step reads as almost a lap) is refused, state kept.
     * A real jump is taken once the clock catches up with it (at most one lap time). */
    {
        uint32_t lim = have ? est + (est >> 3) + APK_TRK_SLACK + ((cyc_ok && dt < APK_CYC_TICKS) ? 0u : 2u * r->steps_per_tick)
                            : 2u * r->steps_per_tick + APK_TRK_SLACK;
        /* round 11: a 2x advance is data, not a glitch; review: 4x, a 2x writer catching up after a 1-tick pointer
           freeze reads 4.0 (armdiag r_max 4000 in BAD), and a 2x limit held the index for ~5 ticks (T13d-fz) */
        /* round 12 (recheck): a lap-sized glitch must not pass unchecked; round 12 review: dropping the 4x above a
           quarter lap refused real 2x data after a >= 3.32-tick reading interval until the ring wrapped (wr_idx one
           lap behind, no GAP), so the 4x limit is kept and capped at a lap minus the slack (a backward step of a few
           steps reads as almost a lap and stays refused at any interval) */
#ifdef APK_NEG_LIM4
        if (r->adapt && lim < (r->steps >> 2)) lim <<= 2;            /* negative control: the round-12 rule */
#else
        if (r->adapt) {
            lim = (lim < (r->steps >> 2)) ? lim << 2 : 0xffffffffu;
            if (lim > r->steps - APK_TRK_SLACK) lim = r->steps - APK_TRK_SLACK;
        }
#endif
        if (d > lim && lim < r->steps) { r->rejects++; return; }
    }
#endif
    const uint32_t est1 = have ? est : 0u;                       /* round 12: 1x expectation for apk_nf_learn */
    if (r->adapt && r->x2 && est < (r->steps >> 1)) est <<= 1;   /* round 11: laps at the 2x rate */
    if (have && est > d + (r->steps >> 1)) {
        uint32_t laps = (est - d + (r->steps >> 1)) / r->steps;
        r->wr_idx += (uint64_t)laps * r->steps;
        r->lap_est++;
    }
    r->wr_idx += d;
    r->last_off = off; r->last_cyc = c; r->last_tick = t;
    if (r->learn) apk_nf_learn(r, c, t, est1, d);
    if (r->adapt) apk_trk_nf(r);
    if (r->tm) apk_tm(r, have ? est : 0u, d);                    /* round 12 step 2 */
}

typedef struct {
    uint32_t chunks, pair, select, mode, lane_id, word, qmask, live;
    uint32_t hflags;                 /* ORed into every record: PH_HF_TESTVEC, AP_PH_HF_INLINE */
    uint32_t foreign_lo, foreign_hi; /* ring steps another producer also writes (lo == hi: none) */
    uint32_t dwell;                  /* selection dwell in steps: 100 ms at the stream rate */
    uint32_t max_ticks;              /* 0 = no limit */
    uint32_t abs8;                   /* round 6: 0 FM, 1 ABS8 (a3 0x2000), 2 ABS8-D2 (a3 0x4000) */
    const uint8_t *a8;               /* folded ABS8 table (set by the caller; abs8 needs it) */
    uint8_t *ob;                     /* zero-wait output block or NULL (set by the caller) */
    uint32_t safe;                   /* round 7: 0 = old yield rule; else AP_PH_FLAG_YIELD0 with this safety period */
    uint32_t piece;                  /* round 8 step 3: 0 = one write per record; else AP_PH_FLAG_PIECES piece bytes */
    uint32_t x2;                     /* round 11: AP_PH_FLAG_X2 on a live stream (needs apk_io_t.trk in adapt mode) */
    uint32_t x2m;                    /* round 12: margin steps each side of a rate change (a3 bits 5-6) */
    uint32_t tm;                     /* round 12 step 2: AP_PH_FLAG_TM on a live stream */
    uint32_t y0k;                    /* round 12 step 3: YIELD0 skip-ahead chunks (3, or 2 with AP_PH_FLAG_SKIP2) */
} apk_cfg_t;

#define APK_SAFE_DEFAULT 20u         /* round 7: YIELD0 safety period when a3 bits 24-31 are 0 */
#define APK_PIECE_MIN    1024u       /* round 8 step 3: piece size limits (a3 bits 20-22 = 2..4) */
#define APK_PIECE_MAX    2048u
#define APK_SLOT_BYTES   16384u      /* pieces: 3 record slots in the 64 KiB of bufs (a record is <= 32 + 15360 B) */

/*
 * Round 8 step 3: the next piece of a record with `left` bytes still to send, nominal piece p (1024..2048).
 * A tail < 512 B is merged when left <= 2048; a piece never leaves a remainder of k x 1024 bytes (it takes 32 B
 * less), and the last piece is never k x 1024, so every record still ends with a short packet. D2 7712 B ->
 * 1536 x 4 + 1568; ABS8/FM 15392 B -> 1536 x 9 + 1568. Every piece is 1..2048 B.
 */
static inline uint32_t apk_piece_len(uint32_t left, uint32_t p)
{
#ifdef APK_NEG_PIECE
    (void)p; return left;                                   /* negative control: the whole record in one call */
#else
    if (left <= p) return (left >= 1024u && (left & 1023u) == 0u) ? left - 32u : left;
    if (left <= APK_PIECE_MAX && left - p < 512u) return left;
    return ((left - p) & 1023u) == 0u ? p - 32u : p;
#endif
}

static inline uint32_t apk_piece_count(uint32_t left, uint32_t p)
{
    uint32_t c = 0u;
    while (left) { left -= apk_piece_len(left, p); c++; }
    return c;
}

/* Round 13 item 1: the dump ring for a3 (G2 > RING_C > old). The hook arms this ring and passes len / 8 steps. */
static inline void apk_ring_sel(uint32_t flags, uint32_t *base, uint32_t *len)
{
#ifdef APK_NEG_RINGC
    flags &= ~AP_PH_FLAG_RING_C;                              /* negative control: RING_C ignored */
#endif
    *base = (flags & AP_PH_FLAG_RING_G2) ? AP_RING_G2_BASE : (flags & AP_PH_FLAG_RING_C) ? AP_RING_C_BASE : AP_RING_OLD_BASE;
    *len  = (flags & AP_PH_FLAG_RING_G2) ? AP_RING_G2_LEN  : (flags & AP_PH_FLAG_RING_C) ? AP_RING_C_LEN  : AP_RING_OLD_LEN;
}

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
    c->abs8 = (flags & AP_PH_FLAG_ABS8_D2) ? 2u : (flags & AP_PH_FLAG_ABS8) ? 1u : 0u;
    c->a8 = (const uint8_t *)0; c->ob = (uint8_t *)0;
    c->mode = (c->pair && !c->select && !c->abs8 && (flags & PH_FLAG_MRC)) ? 2u : c->word;   /* no MRC in ABS8 */
    c->lane_id = c->pair ? c->mode : (((ant_mask & 0x0cu) == 0x08u) ? 1u : 0u);
    c->qmask = c->pair ? 3u : (1u << c->word);
    c->live = (flags & PH_FLAG_TESTVEC) ? 0u : 1u;
    c->hflags = (c->live ? 0u : PH_HF_TESTVEC) | (inl ? AP_PH_HF_INLINE : 0u);
    /* round 12 (recheck): not with RING_G2 (65536 steps: a 2x writer laps it in 2.1 ms, 1-tick readings ambiguous);
       round 13 review: not with RING_C either (159744 steps: a 2x lap is 5.2 ticks, lb11 had 5.1-tick readings) */
#ifndef APK_NEG_X2RC
    c->x2 = (c->live && (flags & AP_PH_FLAG_X2) && !(flags & (AP_PH_FLAG_RING_G2 | AP_PH_FLAG_RING_C))) ? 1u : 0u;
#else
    c->x2 = (c->live && (flags & AP_PH_FLAG_X2) && !(flags & AP_PH_FLAG_RING_G2)) ? 1u : 0u;   /* neg: X2 kept on C */
#endif
    { const uint32_t m = (flags >> AP_PH_X2M_SHIFT) & 3u; c->x2m = m ? (3840u << m) : APK_X2_MARGIN; }
    c->tm = (c->live && (flags & AP_PH_FLAG_TM)) ? 1u : 0u;
#ifndef APK_NEG_SKIP2
    c->y0k = (flags & AP_PH_FLAG_SKIP2) ? 2u : APK_Y0_SKIP_CHUNKS;
#else
    c->y0k = APK_Y0_SKIP_CHUNKS;                               /* negative control: the flag ignored */
#endif
    c->foreign_lo = 0u; c->foreign_hi = 0u;
#ifndef APK_NEG_FOREIGN
#ifndef APK_NEG_RINGC
    if (c->live && !(flags & (AP_PH_FLAG_RING_G2 | AP_PH_FLAG_RING_C)))   /* round 13: RING_C has no foreign window */
#else
    if (c->live && !(flags & AP_PH_FLAG_RING_G2))                          /* negative control: RING_C ignored */
#endif
        { c->foreign_lo = APK_OLD_FOREIGN_LO; c->foreign_hi = APK_OLD_FOREIGN_HI; }
#endif
    c->dwell = 100u * (rate_khz ? rate_khz : 15360u);
    c->max_ticks = inl ? AP_PH_INLINE_TICKS : 0u;
    c->safe = 0u;
    if (flags & AP_PH_FLAG_YIELD0) {
        const uint32_t t = (flags >> AP_PH_SAFE_SHIFT) & 0xffu;
        c->safe = t ? t : APK_SAFE_DEFAULT;
    }
    c->piece = 0u;
    if (flags & AP_PH_FLAG_PIECES) {                 /* a3 bits 20-22 x 512 B: 0 -> 1536; clamped to 1024..2048 */
        const uint32_t z = (flags >> AP_PH_PIECE_SHIFT) & 7u;
        c->piece = z ? z * 512u : AP_PH_PIECE_DEFAULT;
        if (c->piece < APK_PIECE_MIN) c->piece = APK_PIECE_MIN;
        if (c->piece > APK_PIECE_MAX) c->piece = APK_PIECE_MAX;
    }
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
    void (*yield0)(void *ctx);                                      /* round 7: zero-tick yield (NULL: none) */
    apk_trk_t *trk;                                                 /* round 11: the tracker behind track() or NULL */
} apk_io_t;

/* Round 11 (AP_PH_FLAG_X2): apk_plan with a read stride s (1 or 2) and a limit `avail` (ring steps the reader may
 * use: guard, classified data, old segment). Backlog limits count output steps, skips keep the 2x phase (even). */
static inline uint32_t apk_plan_x(apk_pos_t *p, uint64_t avail, uint32_t s, uint32_t *jump)
{
    uint64_t back = (avail > p->rd_idx) ? avail - p->rd_idx : 0u;
    if (s == 2u) back >>= 1;                                       /* output steps waiting */
    uint32_t n = PH_CHUNK_SAMPLES;
    *jump = 0u;
    if (back > p->seen) p->seen = (back > 0xffffffffull) ? 0xffffffffu : (uint32_t)back;
    if (back > p->backlog_max) {
        *jump = (uint32_t)(back - p->keep) << (s - 1u);
        back = p->keep;
    }
    if (back < PH_MIN_CHUNK) return 0u;
    if (back < n) n = (uint32_t)back;
    if (((n + (uint32_t)sizeof(ph_hdr_t)) & 1023u) == 0u) n--;
    return n;
}

/* Host test hook: simulated kernel time (the test's clock moves only through io calls). Empty in the hook. */
#ifndef APK_SIM_WORK
#define APK_SIM_WORK(ctx, n, s) ((void)0)
#endif

typedef struct {
    const apk_io_t *io;
    ap_ph_end_t *e;
    uint32_t live, last_sleep, run_recs, c_last;
} apk_rs_t;

static inline void apk_rs_init(apk_rs_t *s, const apk_io_t *io, ap_ph_end_t *e, uint32_t live)
{
    s->io = io; s->e = e; s->live = live; s->run_recs = 0u; s->last_sleep = io->tick(io->ctx);
    s->c_last = io->cycles(io->ctx);
}

/* Round 7: a time stamp; the interval since the previous one goes into wall_cyc (no 32-bit wrap problem). */
static inline uint32_t apk_cnow(apk_rs_t *s)
{
    const uint32_t c = s->io->cycles(s->io->ctx);
    s->e->wall_cyc += (uint32_t)(c - s->c_last);
    s->c_last = c;
    return c;
}

static inline void apk_slept(apk_rs_t *s, uint32_t c0, uint32_t forced)
{
    const uint32_t d = apk_cnow(s) - c0;
    if (forced) s->e->sleep_cyc_forced += d; else s->e->sleep_cyc_wait += d;
    if (d > s->e->sleep_cyc_max) s->e->sleep_cyc_max = d;
}

/* Round 7 (AP_PH_FLAG_YIELD0): let tasks of the same priority run without losing a tick. */
static inline void apk_yield0(apk_rs_t *s)
{
    const uint32_t c0 = apk_cnow(s);
    if (s->io->yield0) s->io->yield0(s->io->ctx);
    s->e->yield0s++;
    apk_slept(s, c0, 1u);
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
    const uint32_t c0 = apk_cnow(s);
    s->io->sleep1(s->io->ctx);
    apk_slept(s, c0, forced);
    s->e->sleeps++;
    if (forced) s->e->yields++;
    s->last_sleep = s->io->tick(s->io->ctx);
    s->run_recs = 0u;
}

/* Round 8 step 2: the YIELD0 safety sleep gives at least one whole tick away. VTASK_DELAY(1) ends at the next tick
 * edge, so one call is 0..1 tick: r6 D2 runs measured 0.56 tick (SAFE 10) and 0.28 tick (SAFE 20) per forced sleep,
 * and under a permanent backlog (ABS8: 747k cyc per 624k record, no data waits) those are the only windows of the
 * tasks below the worker. Sleep again until >= 63/64 of tick_cyc passed (unknown clock: until 2 tick edges). */
static inline void apk_sleep_full(apk_rs_t *s)
{
#ifdef APK_NEG_Y0FULL
    apk_sleep(s, 1u);                                  /* negative control: one VTASK_DELAY(1) (round 7) */
#else
    apk_run_note(s);
    const uint32_t c0 = apk_cnow(s), t0 = s->io->tick(s->io->ctx), need = s->e->tick_cyc - (s->e->tick_cyc >> 6);
    uint32_t k = 0u;
    do { s->io->sleep1(s->io->ctx); k++; }
    while (k < 3u && (s->e->tick_cyc ? (uint32_t)(s->io->cycles(s->io->ctx) - c0) < need
                                     : s->io->tick(s->io->ctx) - t0 < 2u));
    const uint32_t d = s->io->cycles(s->io->ctx) - c0;
    apk_slept(s, c0, 1u);
    if (s->e->forced_min_cyc == 0u || d < s->e->forced_min_cyc) s->e->forced_min_cyc = d;
    s->e->sleeps++;
    s->e->yields++;
    s->last_sleep = s->io->tick(s->io->ctx);
    s->run_recs = 0u;
#endif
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
        const uint32_t cw = apk_cnow(s);
        int n = s->io->write(s->io->ctx, src + sent, len - sent);
        const uint32_t dw = apk_cnow(s) - cw;
#ifndef APK_NEG_WCYC
        s->e->write_cyc_sum += dw;                         /* negative control: write cycles not summed */
#endif
        s->e->write_calls++;
        if (dw > s->e->write_cyc_max) s->e->write_cyc_max = dw;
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

/* The trailer: odji_rsp {AP_PH_ODJI_MAGIC, CMD_IQ_STREAM_PH, status, n} + the first n bytes of *e (n = 224, or 280
   with the round-9 arm block). */
static inline void apk_send_end(const apk_io_t *io, ap_ph_end_t *e, uint32_t live, uint32_t status)
{
    uint32_t buf[4u + sizeof(ap_ph_end_t) / 4u];
    apk_rs_t s;
    apk_rs_init(&s, io, e, live);
    /* round 9: the arm block (offset 224) goes out only when the ARM2 path ran; otherwise 224 B as in round 8 */
    const uint32_t n = e->arm_attempts ? (uint32_t)sizeof(ap_ph_end_t) : AP_PH_END_SIZE_R8;
    e->magic = AP_PH_END_MAGIC;
    e->size = n;
    if (status) e->reason = AP_PH_END_REJECT;
    buf[0] = AP_PH_ODJI_MAGIC; buf[1] = CMD_IQ_STREAM_PH; buf[2] = status; buf[3] = n;
    const uint32_t *src = (const uint32_t *)(const void *)e;
    for (uint32_t i = 0; i < n / 4u; i++) buf[4u + i] = src[i];
    (void)apk_send(&s, (const uint8_t *)buf, 16u + n);
}

/*
 * Round 9 (AP_PH_FLAG_ARM2, see ap_bench.h): the arming steps as a host-testable state machine; the hook supplies the
 * register accesses. halt = DUMP_CTL 0 + latch on; go = latch off, ring registers, DUMP_CTL on (ph_dma_arm's writes in
 * order); probe = a tracker run of `ticks` ticks from the current pointer (rejects + outside readings). Returns 0 =
 * the writer is in the ring (the stream goes on, even when every probe saw rejects: they are in the trailer),
 * -1 = it never came in (NOSTART), -2 = a stop request.
 */
#define APK_ARM2_TRIES   3u
#define APK_ARM2_GAP     2u     /* VTASK_DELAY(2): >= 1 whole tick with DUMP_CTL = 0 and the latch on */
#define APK_ARM2_HOLD    20u    /* stop held before a re-arm after a probe with rejects */
#define APK_ARM2_WAIT    200u   /* ticks per arm for the writer to come into the ring (3 arms: 600 > 507 ms cycle) */
#define APK_ARM2_PROBE   40u    /* tracker probe after a start (r8 bad state: ~470 rejects/s -> ~19 expected) */
#ifdef APK_NEG_ARM2WAIT
#undef APK_ARM2_TRIES
#undef APK_ARM2_WAIT
#define APK_ARM2_TRIES   1u     /* negative control: round 8's single 100-tick wait */
#define APK_ARM2_WAIT    100u
#endif

typedef struct {
    void *c;
    void (*halt)(void *c);
    void (*go)(void *c);
    int (*in_ring)(void *c);                                   /* 1: the write pointer is inside the ring */
    void (*sleep)(void *c, uint32_t ticks);                    /* VTASK_DELAY(ticks) */
    uint32_t (*tick)(void *c);
    uint32_t (*cycles)(void *c);
    uint32_t (*stop)(void *c);
    uint32_t (*probe)(void *c, uint32_t ticks, uint32_t *reads);
    void (*diag)(void *c, ap_ph_end_t *e, uint32_t after);     /* register reads into e: 0 found, 1 after an arm */
    uint32_t hold0;                                            /* round 10: first hold in ticks (0 = APK_ARM2_GAP) */
} apk_arm_io_t;

static inline int apk_arm2(const apk_arm_io_t *a, ap_ph_end_t *e)
{
#ifdef APK_NEG_LONG
    uint32_t hold = APK_ARM2_GAP;                              /* negative control: round 9 ignores the long hold */
#else
    uint32_t hold = a->hold0 ? a->hold0 : APK_ARM2_GAP;
#endif
    e->arm_start_ticks = 0xffffffffu;
    e->arm_hold_cyc = 0xffffffffu;
    a->diag(a->c, e, 0u);
    for (uint32_t k = 0; k < APK_ARM2_TRIES; k++) {
        e->arm_attempts = k + 1u;
        a->halt(a->c);
        const uint32_t c0 = a->cycles(a->c);
#ifndef APK_NEG_ARM2GAP
        a->sleep(a->c, hold);                                  /* B1: the stop holds across a whole tick */
#endif
        const uint32_t h = a->cycles(a->c) - c0;
        if (h < e->arm_hold_cyc) e->arm_hold_cyc = h;
        a->go(a->c);
        hold = APK_ARM2_GAP;
        const uint32_t t0 = a->tick(a->c);
        int in = 0;
        for (;;) {
            if (a->in_ring(a->c)) { in = 1; break; }
            if (a->stop(a->c)) { a->diag(a->c, e, 1u); return -2; }
            if (a->tick(a->c) - t0 >= APK_ARM2_WAIT) break;
            a->sleep(a->c, 1u);
        }
        if (!in) { a->diag(a->c, e, 1u); continue; }
        if (e->arm_start_ticks == 0xffffffffu) e->arm_start_ticks = a->tick(a->c) - t0;
        uint32_t reads = 0u;
        const uint32_t rej = a->probe(a->c, APK_ARM2_PROBE, &reads);
        e->arm_probe_rej[k] = rej;
        e->arm_probe_reads += reads;
        a->diag(a->c, e, 1u);
        if (rej == 0u || k + 1u == APK_ARM2_TRIES) return 0;
        hold = APK_ARM2_HOLD;
    }
    return -1;
}

/* Round 8 step 3 (AP_PH_FLAG_PIECES): the pending record (one behind) and its pieces. cyc = cycles spent in piece
   writes during the current record's kernel (taken out of its m7_cycles). */
typedef struct {
    apk_rs_t *s;
    const uint8_t *src;
    uint32_t len, sent, psz, every, cnt, cyc;
    int rc;
} apk_pc_t;

static APK_NOINLINE int apk_pc_send(apk_pc_t *pc)
{
    if (pc->rc || pc->sent >= pc->len) return pc->rc;
    const apk_io_t *io = pc->s->io;
    const uint32_t c0 = io->cycles(io->ctx), l = apk_piece_len(pc->len - pc->sent, pc->psz);
    pc->rc = apk_send(pc->s, pc->src + pc->sent, l);
    pc->sent += l;
    pc->s->e->piece_writes++;
    pc->cyc += io->cycles(io->ctx) - c0;
    return pc->rc;
}

static void apk_pc_blk(void *ctx)                   /* apk_kc_t.blk: one piece every `every` blocks */
{
    apk_pc_t *pc = (apk_pc_t *)ctx;
    if (++pc->cnt < pc->every) return;
    pc->cnt = 0u;
    (void)apk_pc_send(pc);
}

/* What is left of the pending record; then nothing is pending. 0 sent (or none), else apk_send's code. */
static inline int apk_pc_flush(apk_pc_t *pc)
{
    while (pc->rc == 0 && pc->sent < pc->len) (void)apk_pc_send(pc);
    pc->len = 0u; pc->sent = 0u;
    return pc->rc;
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
    if (cf->safe) apk_pos_y0(&pos, cf->y0k);                              /* round 8: skip-ahead, ~1 ms holes */
    steps = pos.steps;
    sel->dwell = cf->dwell;
    const uint64_t start_idx = pos.rd_idx;
    uint64_t first_v = 0u;                                                /* index of the first record sent */
    /* round 11 (AP_PH_FLAG_X2): T = the adapting tracker; vout = sample_index at 15.36 MS/s (ring steps / stride) */
    apk_trk_t *const T = (cf->x2 && io->trk && io->trk->adapt) ? io->trk : (apk_trk_t *)0;
    uint64_t vout = 0u;
    uint32_t seen = 0u;
    /* round 12 step 2 (AP_PH_FLAG_TM): M = the tracker with the time model; air = stall steps added (path without T) */
    apk_trk_t *const M = (cf->tm && io->trk) ? io->trk : (apk_trk_t *)0;
    if (M) apk_tm_start(M);
    uint32_t mode = cf->mode, lane_id = cf->lane_id, pend = 0u, first = 1u, bufsel = 0u;
    e->reason = AP_PH_END_DONE;
    e->safe_ticks = cf->safe;
    /* round 8 step 3: pieces of record k-1 go out between the blocks of record k; all of it before any sleep */
    apk_pc_t pc;                                      /* field by field: an aggregate init calls __aeabi_memclr4 */
    pc.s = &s; pc.src = (const uint8_t *)0; pc.len = 0u; pc.sent = 0u; pc.psz = cf->piece; pc.every = 1u;
    pc.cnt = 0u; pc.cyc = 0u; pc.rc = 0;
    uint32_t slot = 0u, dead = 0u;
    apk_kc_t kc = { cf->a8, cf->ob, cf->abs8, cf->piece ? apk_pc_blk : (void (*)(void *))0, &pc, 1u };
    if (cf->abs8 && !cf->a8) { e->reason = AP_PH_END_REJECT; return; }   /* the caller must give the table */
#ifdef ABS8_NO_PLAIN
    if (cf->abs8 == 1u) { e->reason = AP_PH_END_REJECT; return; }        /* opt-in build: ABS8-D2 only */
#endif
    for (;;) {
        if (cf->chunks && e->records >= cf->chunks) { e->reason = AP_PH_END_DONE; break; }
        if (io->stop(io->ctx)) { e->reason = AP_PH_END_STOP; break; }
        uint32_t now = io->tick(io->ctx);
        if (cf->max_ticks && now - t0 >= cf->max_ticks) { e->reason = AP_PH_END_TIME; break; }
#ifndef APK_NEG_NOYIELD
        if (!cf->safe && (s.run_recs >= APK_YIELD_RECS || now - s.last_sleep >= APK_YIELD_TICKS)) {
            if (apk_pc_flush(&pc)) { e->reason = AP_PH_END_SEND; dead = 1u; break; }
            apk_sleep(&s, 1u);
            continue;
        }
#endif
#ifndef APK_NEG_SAFE
        if (cf->safe && now - s.last_sleep >= cf->safe) {                 /* round 7/8: safety sleep */
            if (apk_pc_flush(&pc)) { e->reason = AP_PH_END_SEND; dead = 1u; break; }
            apk_sleep_full(&s);
            continue;
        }
#endif
        if (cf->live) {
            if (io->track(io->ctx, &wr_idx, &wr_off) != 0) {
                if (now - last_move > APK_STALL_TICKS) { e->reason = AP_PH_END_TRACK; break; }
                if (apk_pc_flush(&pc)) { e->reason = AP_PH_END_SEND; dead = 1u; break; }
                apk_sleep(&s, 0u);
                continue;
            }
            if (wr_idx != last_wr) { last_wr = wr_idx; last_move = now; }
        }
        uint32_t gap = 0u, n, stride = 1u;
        if (T) {
            /* round 11: read only classified data; finish the old segment of a flip with its stride, then skip
               [flip_lo, flip_hi) once (GAP) and go on with the new stride on even ring steps (fixed phase) */
            uint64_t lim = T->cls_end;
            stride = T->x2 + 1u;
            if (T->flips != seen) {
#ifndef APK_NEG_X2RESYNC
                if (T->flips - seen == 1u && pos.rd_idx + (T->x2 ? PH_MIN_CHUNK : 2u * PH_MIN_CHUNK) <= T->flip_lo) {
                    stride = T->x2_lo + 1u;                         /* round 12: class below flip_lo */
                    lim = T->flip_lo;
                } else {
                    if (T->flip_hi > pos.rd_idx) {
                        const uint64_t j = T->flip_hi - pos.rd_idx;
                        apk_advance(&pos, (uint32_t)j);
                        vout += (stride == 2u) ? j >> 1 : j;
                    }
                    if (stride == 2u && (pos.rd_idx & 1u)) apk_advance(&pos, 1u);
                    vout++;
                    seen = T->flips; T->resyncs++; gap = 1u;
                }
#else
                seen = T->flips;                                          /* negative control: no resync */
#endif
            }
            uint64_t av = (wr_idx > pos.guard) ? wr_idx - pos.guard : 0u;
            if (av > lim) av = lim;
            uint32_t jmp = 0u;
            n = apk_plan_x(&pos, av, stride, &jmp);
            if (jmp) { apk_advance(&pos, jmp); vout += (stride == 2u) ? jmp >> 1 : jmp; gap = 1u; }
#ifdef APK_X2_DEBUG
            if (jmp) printf("jmp %u stride %u tick %u cls_end-rd %lld wr-rd %lld\n", jmp, stride, now,
                            (long long)(T->cls_end - pos.rd_idx), (long long)(wr_idx - pos.rd_idx));
#endif
        } else {
            n = apk_plan(&pos, wr_idx, wr_off, &gap);
        }
        if (M) n = apk_tm_plan(M, pos.rd_idx, n, stride - 1u, &vout, &gap);   /* round 12 step 2 */
        if (gap) { pend |= PH_HF_GAP; apk_reset_prev(k); e->gaps++; }   /* latest wins: jumped, restart lanes */
        if (kc.abs8 == 2u && n) {          /* D2: pairs on even sample indexes, even n, record never k * 1024 bytes */
            /* round 12 review: without T the advance is already in rd_idx - start_idx (vout = even TM stalls only);
               counting it in vout too moved every later index +1 per odd backlog skip */
#ifdef APK_NEG_D2VOUT
            if ((T ? vout : pos.rd_idx - start_idx) & 1u) { apk_advance(&pos, stride); vout++; n--; apk_reset_prev(k); }
#else
            if ((T ? vout : pos.rd_idx - start_idx) & 1u) { apk_advance(&pos, stride); if (T) vout++; n--; apk_reset_prev(k); }
#endif
            n &= ~1u;
            if ((((n >> 1) + (uint32_t)sizeof(ph_hdr_t)) & 1023u) == 0u) n -= 2u;
        }
        if (n == 0u) {
            if (now - last_move > APK_STALL_TICKS) { e->reason = AP_PH_END_STALL; break; }
            if (apk_pc_flush(&pc)) { e->reason = AP_PH_END_SEND; dead = 1u; break; }
            apk_sleep(&s, 0u);
            continue;
        }
        const uint32_t rd_off = pos.rd_off;                                /* < steps (apk_pos_t invariant) */
        uint8_t *rec = bufs + (bufsel ? 32768u : 0u);
        bufsel ^= 1u;
        if (cf->piece) {
            /* Pieces: 3 slots, so a slot is rewritten only after a write from another slot (the old path's rule:
               a DEV_WRITE may still be in flight until the next one starts). Every block of this record may
               carry a piece of the pending one: one per `every` blocks, the rest after the kernel. */
#ifdef APK_NEG_SLOT2
            rec = bufs + (slot ? APK_SLOT_BYTES : 0u); slot ^= 1u;            /* negative control: 2 slots */
#else
            rec = bufs + slot * APK_SLOT_BYTES; slot = (slot == 2u) ? 0u : slot + 1u;
#endif
            const uint32_t left = apk_piece_count(pc.len - pc.sent, pc.psz), blocks = (n + APK_BLK - 1u) / APK_BLK;
            pc.every = (left && blocks / left) ? blocks / left : 1u;
            pc.cnt = 0u; pc.cyc = 0u;
        }
        ph_hdr_t *h = (ph_hdr_t *)(void *)rec;
        const uint32_t c0 = apk_cnow(&s);
        if (cf->select && first) {                                         /* initial lane from the first block */
            uint32_t nb = n < APK_BLK ? n : APK_BLK;
            if (nb > steps - rd_off) nb = steps - rd_off;
            apk_q_clear(k);
            apk_stage(stg, ring + 2u * rd_off, nb);
            apk_quality(k, stg, nb, 3u);
            mode = (apk_qk(k, 1u) < apk_qk(k, 0u)) ? 1u : 0u;
            lane_id = mode;
            sel->lane = mode;
            sel->last_switch = 0u;
        }
        first = 0u;
        const uint64_t vi = (T ? 0u : pos.rd_idx - start_idx) + vout;     /* sample_index (no T: vout = stalls) */
        kc.stride = stride;
        const uint32_t nbytes = apk_record_x(k, h, (int8_t *)(rec + sizeof(ph_hdr_t)), ring, steps, rd_off,
                                             vi, n, mode, lane_id, cf->qmask, e->records,
                                             pend | cf->hflags, stg, lut, &kc);
        APK_SIM_WORK(io->ctx, n, stride);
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
        h->m7_cycles = apk_cnow(&s) - c0 - pc.cyc;                        /* pieces of k-1 written in between */
        e->kern_cyc_sum += h->m7_cycles;
        pend = 0u;
        int rc;
        if (cf->piece) {                    /* the rest of record k-1, then record k waits for the next kernel */
            rc = apk_pc_flush(&pc);
            pc.src = rec; pc.len = (uint32_t)sizeof(ph_hdr_t) + nbytes; pc.sent = 0u;
        } else {
            rc = apk_send(&s, rec, (uint32_t)sizeof(ph_hdr_t) + nbytes);
        }
        if (rc != 0) { e->reason = (rc == -2) ? AP_PH_END_STOP : AP_PH_END_SEND; dead = 1u; break; }
        if (e->records == 0u) first_v = vi;
        apk_advance(&pos, n << (stride - 1u));
        if (T) { vout += n; if (stride == 2u) T->dec_out += n; }
        e->records++; e->samples += nbytes; s.run_recs++;
        e->payload_steps += n; e->stream_steps = vi + n - first_v;
#ifndef APK_NEG_NOYIELD
        if (cf->safe) apk_yield0(&s);                                     /* round 7: no tick lost per record */
#endif
        if (cf->select && apk_sel_update(sel, h->q_a, h->q_b, vi + n)) {
            mode = sel->lane;
            lane_id = mode;
            pend |= PH_HF_LANE_SWITCH;
            e->switches++;
        }
    }
    if (!dead && apk_pc_flush(&pc)) e->reason = AP_PH_END_SEND;           /* the trailer follows the last piece */
    apk_run_note(&s);
    (void)apk_cnow(&s);
    e->wall_ticks = io->tick(io->ctx) - t0;                               /* round 8: coverage time base */
    e->backlog_max_seen = pos.seen;
}

/*
 * Round 10 (CMD_AP_ARMDIAG, ap_bench.h): the raw write-pointer rate, one reading per tick, no clock check. Each
 * interval between two in-ring readings is classed by its rate against the nominal steps per tick: STALL, X1, X2
 * (the BAD state: 30.72 MS/s-equivalent), OTHER; intervals over 3 ticks are skipped (a 2x writer laps the old ring in
 * 8 ms, so longer gaps are ambiguous). CUR_NF at the end of each interval goes with its class (first two values).
 */
static inline void apk_diag_start(ap_diag_cnt_t *d, uint32_t steps, uint32_t tick_cyc, uint32_t spt)
{
    uint32_t *w = (uint32_t *)d;
    for (uint32_t i = 0; i < (uint32_t)(sizeof(*d) / 4u); i++) w[i] = 0u;
    d->steps = steps ? steps : 1u; d->tick_cyc = tick_cyc ? tick_cyc : 624000u; d->spt = spt ? spt : 15360u;
    d->r_min = 0xffffffffu;
}

static inline uint32_t apk_diag_note(ap_diag_cnt_t *d, int in_ring, uint32_t off, uint32_t cyc, uint32_t nf)
{
    if (!in_ring) { d->outs++; d->have = 0u; return AP_DC_NONE; }
    if (off >= d->steps) off %= d->steps;
    const uint32_t had = d->have, dc = cyc - d->last_cyc;
    const uint32_t dd = (off >= d->last_off) ? off - d->last_off : off + d->steps - d->last_off;
    d->have = 1u; d->last_off = off; d->last_cyc = cyc;
    if (!had || dc == 0u) return AP_DC_NONE;
    if (dc > 3u * d->tick_cyc) { d->longs++; return AP_DC_NONE; }
    /* 32-bit only (no 64-bit division in the hook): dc <= 3 ticks, so dc << 8 and dd x 1000 fit */
    const uint32_t cps256 = (d->tick_cyc << 8) / d->spt, ex = cps256 ? (dc << 8) / cps256 : 0u;
    const uint32_t r = ex ? (dd * 1000u) / ex : 0xffffffffu;
    uint32_t cls = AP_DC_OTHER;
    if (r < 100u) cls = AP_DC_STALL;
    else if (r >= 850u && r <= 1150u) cls = AP_DC_X1;
    else if (r >= 1700u && r <= 2300u) cls = AP_DC_X2;
    d->n++;
    if (cls == AP_DC_STALL) d->stall++; else if (cls == AP_DC_X1) d->x1++; else if (cls == AP_DC_X2) d->x2++; else d->other++;
    if (r < d->r_min) d->r_min = r;
    if (r > d->r_max) d->r_max = r;
    d->sum_steps += dd; d->sum_cyc += dc;
    if ((cls == AP_DC_X1 || cls == AP_DC_X2) && (d->last_cls == AP_DC_X1 || d->last_cls == AP_DC_X2) && cls != d->last_cls) d->flips++;
    if (cls == AP_DC_X1 || cls == AP_DC_X2) {
        d->last_cls = cls;
        uint32_t k = 0u;
        while (k < 2u && d->nf_val[k] != nf && (d->nf_x1[k] | d->nf_x2[k])) k++;
        if (k == 2u) d->nf_more++;
        else { d->nf_val[k] = nf; if (cls == AP_DC_X1) d->nf_x1[k]++; else d->nf_x2[k]++; }
    }
    return cls;
}

/* NOSTART: no writer in the ring, or it mostly stands still; BAD: >= 2 intervals at 2x; GOOD: >= 90 % at 1x. */
static inline uint32_t apk_diag_verdict(const ap_diag_cnt_t *d, uint32_t started)
{
    if (!started || d->n == 0u || 2u * d->stall > d->n || d->outs > d->n) return AP_AD_NOSTART;
#ifndef APK_NEG_DIAG
    if (d->x2 >= 2u) return AP_AD_BAD;
#endif
    if (10u * d->x1 >= 9u * d->n) return AP_AD_GOOD;
    return AP_AD_ODD;
}

/* Content of the n steps behind `end_off` (512 steps of margin to the writer): lane A I (low half of word 0).
   out = { n, lag-1 and lag-2 correlation x1000, even/odd power x1000 by absolute ring step }. 1x data: r1 high,
   even/odd ~1000; two sources interleaved step by step (16-byte samples): r1 low, r2 high, even/odd off 1000. */
static inline int32_t apk_r1000(int64_t num, int64_t den)   /* num x 1000 / den, den > 0, 32-bit division only */
{
    while (den >= (1 << 20) || num >= (1 << 21) || num <= -(1 << 21)) { num >>= 1; den >>= 1; }
    return den > 0 ? (int32_t)(num * 1000) / (int32_t)den : 0;
}

static inline void apk_diag_corr(const uint32_t *ring, uint32_t steps, uint32_t end_off, uint32_t n, int32_t out[4])
{
    if (n + 520u > steps) n = steps - 520u;
    uint32_t i = (end_off + 2u * steps - 512u - n - 2u) % steps;
    int64_t s0 = 0, s1 = 0, s2 = 0, pe = 0, po = 0;
    int32_t a0 = (int16_t)(ring[2u * i] & 0xffffu), a1;
    i = (i + 1u) % steps;
    a1 = (int16_t)(ring[2u * i] & 0xffffu);
    for (uint32_t k = 0; k < n; k++) {
        i = (i + 1u) % steps;
        const int32_t a2 = (int16_t)(ring[2u * i] & 0xffffu);
        s0 += (int64_t)a0 * a0; s1 += (int64_t)a0 * a1; s2 += (int64_t)a0 * a2;
        if (((i + steps - 2u) % steps) & 1u) po += (int64_t)a0 * a0; else pe += (int64_t)a0 * a0;
        a0 = a1; a1 = a2;
    }
    out[0] = (int32_t)n;
    out[1] = apk_r1000(s1, s0);
    out[2] = apk_r1000(s2, s0);
    out[3] = apk_r1000(pe, po);
}

#endif /* AP_PH_KERNEL_H */
