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
    while (n) {
        uint32_t nb = n < APK_BLK ? n : APK_BLK;
        uint32_t n1 = (nb > ring_steps - off) ? ring_steps - off : nb;
        if (n1 < nb && nb - n1 > ring_steps) nb = n1;        /* ring shorter than a block: no two-part staging */
        if (a8 == 2u && nb > 1u) nb &= ~1u;
        if (n1 > nb) n1 = nb;
        apk_stage(stg, ring + 2u * off, n1);
        if (n1 < nb) apk_stage(stg + 2u * n1, ring, nb - n1);
        off += nb;
        if (off >= ring_steps) off -= ring_steps;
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
            if (a8 == 2u) { abs8f_d2_block(stg + w, 2u, nb, (int8_t *)dst, kc->a8, &k->a8p[w]); nbytes = nb >> 1; }
            else          { abs8f_block(stg + w, 2u, nb, dst, kc->a8); k->a8p[w] = dst[nb - 1u]; }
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
static inline void apk_pos_y0(apk_pos_t *p)
{
#ifndef APK_NEG_Y0SKIP
    if (p->live && p->backlog_max >= APK_Y0_SKIP_CHUNKS * PH_CHUNK_SAMPLES) {
        p->backlog_max = APK_Y0_SKIP_CHUNKS * PH_CHUNK_SAMPLES;
        p->keep = (APK_Y0_SKIP_CHUNKS - 1u) * PH_CHUNK_SAMPLES;
    }
#else
    (void)p;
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
typedef struct {
    uint32_t steps, last_off, last_cyc, last_tick;
    uint32_t cps256, steps_per_tick, lap_est;
    uint64_t wr_idx;
    uint32_t rejects;        /* round 8: readings refused by the clock check (apk_trk_update) */
} apk_trk_t;

static inline void apk_trk_start(apk_trk_t *r, uint32_t steps, uint32_t off, uint32_t c, uint32_t t, uint32_t spt)
{
    r->steps = steps ? steps : 1u;
    r->last_off = off % r->steps; r->last_cyc = c; r->last_tick = t;
    r->cps256 = 0u; r->steps_per_tick = spt; r->lap_est = 0u;
    r->wr_idx = r->last_off;
    r->rejects = 0u;
}

/* Round 8 step 1: slack of the clock check, in steps (DMA bursts are 4-8 steps; 4096 = 0.27 ms at 15.36 MS/s). */
#define APK_TRK_SLACK 4096u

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
        const uint32_t lim = have ? est + (est >> 3) + APK_TRK_SLACK + ((cyc_ok && dt < APK_CYC_TICKS) ? 0u : 2u * r->steps_per_tick)
                                  : 2u * r->steps_per_tick + APK_TRK_SLACK;
        if (d > lim && lim < r->steps) { r->rejects++; return; }
    }
#endif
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
    uint32_t abs8;                   /* round 6: 0 FM, 1 ABS8 (a3 0x2000), 2 ABS8-D2 (a3 0x4000) */
    const uint8_t *a8;               /* folded ABS8 table (set by the caller; abs8 needs it) */
    uint8_t *ob;                     /* zero-wait output block or NULL (set by the caller) */
    uint32_t safe;                   /* round 7: 0 = old yield rule; else AP_PH_FLAG_YIELD0 with this safety period */
    uint32_t piece;                  /* round 8 step 3: 0 = one write per record; else AP_PH_FLAG_PIECES piece bytes */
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
    c->foreign_lo = 0u; c->foreign_hi = 0u;
#ifndef APK_NEG_FOREIGN
    if (c->live && !(flags & AP_PH_FLAG_RING_G2)) { c->foreign_lo = APK_OLD_FOREIGN_LO; c->foreign_hi = APK_OLD_FOREIGN_HI; }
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
} apk_io_t;

/* Host test hook: simulated kernel time (the test's clock moves only through io calls). Empty in the hook. */
#ifndef APK_SIM_WORK
#define APK_SIM_WORK(ctx, n) ((void)0)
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
} apk_arm_io_t;

static inline int apk_arm2(const apk_arm_io_t *a, ap_ph_end_t *e)
{
    uint32_t hold = APK_ARM2_GAP;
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
    if (cf->safe) apk_pos_y0(&pos);                                       /* round 8: skip-ahead, ~1 ms holes */
    steps = pos.steps;
    sel->dwell = cf->dwell;
    const uint64_t start_idx = pos.rd_idx;
    uint64_t first_idx = start_idx;                                       /* start of the first record sent */
    uint32_t mode = cf->mode, lane_id = cf->lane_id, pend = 0u, first = 1u, bufsel = 0u;
    e->reason = AP_PH_END_DONE;
    e->safe_ticks = cf->safe;
    /* round 8 step 3: pieces of record k-1 go out between the blocks of record k; all of it before any sleep */
    apk_pc_t pc;                                      /* field by field: an aggregate init calls __aeabi_memclr4 */
    pc.s = &s; pc.src = (const uint8_t *)0; pc.len = 0u; pc.sent = 0u; pc.psz = cf->piece; pc.every = 1u;
    pc.cnt = 0u; pc.cyc = 0u; pc.rc = 0;
    uint32_t slot = 0u, dead = 0u;
    const apk_kc_t kc = { cf->a8, cf->ob, cf->abs8, cf->piece ? apk_pc_blk : (void (*)(void *))0, &pc };
    if (cf->abs8 && !cf->a8) { e->reason = AP_PH_END_REJECT; return; }   /* the caller must give the table */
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
        uint32_t gap = 0u, n = apk_plan(&pos, wr_idx, wr_off, &gap);
        if (gap) { pend |= PH_HF_GAP; apk_reset_prev(k); e->gaps++; }   /* latest wins: jumped, restart lanes */
        if (kc.abs8 == 2u && n) {          /* D2: pairs on even sample indexes, even n, record never k * 1024 bytes */
            if ((pos.rd_idx - start_idx) & 1u) { apk_advance(&pos, 1u); n--; apk_reset_prev(k); }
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
        const uint32_t nbytes = apk_record_x(k, h, (int8_t *)(rec + sizeof(ph_hdr_t)), ring, steps, rd_off,
                                             pos.rd_idx - start_idx, n, mode, lane_id, cf->qmask, e->records,
                                             pend | cf->hflags, stg, lut, &kc);
        APK_SIM_WORK(io->ctx, n);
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
        if (e->records == 0u) first_idx = pos.rd_idx;
        apk_advance(&pos, n);
        e->records++; e->samples += nbytes; s.run_recs++;
        e->payload_steps += n; e->stream_steps = pos.rd_idx - first_idx;
#ifndef APK_NEG_NOYIELD
        if (cf->safe) apk_yield0(&s);                                     /* round 7: no tick lost per record */
#endif
        if (cf->select && apk_sel_update(sel, h->q_a, h->q_b, pos.rd_idx - start_idx)) {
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

#endif /* AP_PH_KERNEL_H */
