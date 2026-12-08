/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Cortex-M7 cost study of FM discriminator kernels (compile only, never run on the goggles).
 * old_s8_loop : the inner loop of run_iq_demod_s8 (s2_ap_hook.c:491-509) with fm_s8_ap.h
 * new_mrc_d2  : proposed MRC (2 antennas) + 2:1 decimation, SMUAD/SMUSDX, CLZ-normalised 64x64 LUT
 * new_1ant_d2 : same, one antenna (pair word 0 only), for comparison
 */
#include <stdint.h>
#include <arm_acle.h>
#include "fm_s8_ap.h"

/* ---- old: exact shape of s2_ap_hook.c:491-509 ---- */
uint32_t old_s8_loop(uint32_t ring_base, uint32_t rd_off, uint32_t ring_len, uint32_t word_off,
                     int8_t *dst, uint32_t max_samples, int invert, int32_t *st)
{
    int32_t pi = st[0], pq = st[1];
    int have_prev = st[2];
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
    st[0] = pi; st[1] = pq; st[2] = have_prev;
    return rd_off;
}

/* 64x64 first-quadrant table: tbl[(ad>>s)<<6 | (ac>>s)] = round(atan2(ac,ad)*127/pi), 0..64 */
extern const uint8_t atan_q64x64[4096];

static inline int32_t disc_q(int32_t dot, int32_t crs)
{
    uint32_t sd = (uint32_t)(dot >> 31), sc = (uint32_t)(crs >> 31);
    uint32_t ad = ((uint32_t)dot ^ sd) - sd;
    uint32_t ac = ((uint32_t)crs ^ sc) - sc;
    int32_t sh = 26 - (int32_t)__clz(ad | ac | 1u);
    sh = __usat(sh, 5);
    uint32_t ang = atan_q64x64[((ad >> sh) << 6) | (ac >> sh)];
    ang = sd ? 127u - ang : ang;
    return sc ? -(int32_t)ang : (int32_t)ang;
}

/* ring points at 4 words per output: [a0 b0 a1 b1] = two 8-byte steps of pair mask 0x0c.
 * No wrap check inside: the caller splits the chunk at the ring end. Output packed 4 bytes per STR. */
void new_mrc_d2(const uint32_t *restrict ring, uint32_t *restrict out, uint32_t nout4, uint32_t *st)
{
    uint32_t pa = st[0], pb = st[1];
    for (uint32_t k = 0; k < nout4; k++) {
        uint32_t pack = 0;
        for (int j = 0; j < 4; j++) {
            uint32_t a0 = ring[0], b0 = ring[1], a1 = ring[2], b1 = ring[3];
            ring += 4;
            int32_t dot = __smuad(pa, a0);
            dot = __smlad(pb, b0, dot);
            dot = __smlad(a0, a1, dot);
            dot = __smlad(b0, b1, dot);
            int32_t crs = __smusdx(pa, a0);
            crs = __smlsdx(pb, b0, crs);
            crs = __smlsdx(a0, a1, crs);
            crs = __smlsdx(b0, b1, crs);
            pa = a1; pb = b1;
            pack |= ((uint32_t)disc_q(dot, crs) & 0xffu) << (8 * j);
        }
        *out++ = pack;
    }
    st[0] = pa; st[1] = pb;
}

/* MAC-only variant: emit int8 (dot, cross) per output after a per-chunk shift; atan2 moves to the
 * E3T (one 64 KiB [dot][cross] LUT load per sample). 2 bytes per output -> 15.36 MB/s at 7.68 MS/s. */
void new_mrc_d2_cd(const uint32_t *restrict ring, uint32_t *restrict out, uint32_t nout2, uint32_t *st,
                   uint32_t sh)
{
    uint32_t pa = st[0], pb = st[1];
    for (uint32_t k = 0; k < nout2; k++) {
        uint32_t pack = 0;
        for (int j = 0; j < 2; j++) {
            uint32_t a0 = ring[0], b0 = ring[1], a1 = ring[2], b1 = ring[3];
            ring += 4;
            int32_t dot = __smuad(pa, a0);
            dot = __smlad(pb, b0, dot);
            dot = __smlad(a0, a1, dot);
            dot = __smlad(b0, b1, dot);
            int32_t crs = __smusdx(pa, a0);
            crs = __smlsdx(pb, b0, crs);
            crs = __smlsdx(a0, a1, crs);
            crs = __smlsdx(b0, b1, crs);
            pa = a1; pb = b1;
            uint32_t d8 = (uint32_t)__ssat(dot >> sh, 8) & 0xffu;
            uint32_t c8 = (uint32_t)__ssat(crs >> sh, 8) & 0xffu;
            pack |= (d8 | (c8 << 8)) << (16 * j);
        }
        *out++ = pack;
    }
    st[0] = pa; st[1] = pb;
}

void new_1ant_d2(const uint32_t *restrict ring, uint32_t *restrict out, uint32_t nout4, uint32_t *st)
{
    uint32_t pa = st[0];
    for (uint32_t k = 0; k < nout4; k++) {
        uint32_t pack = 0;
        for (int j = 0; j < 4; j++) {
            uint32_t a0 = ring[0], a1 = ring[2];
            ring += 4;
            int32_t dot = __smuad(pa, a0);
            dot = __smlad(a0, a1, dot);
            int32_t crs = __smusdx(pa, a0);
            crs = __smlsdx(a0, a1, crs);
            pa = a1;
            pack |= ((uint32_t)disc_q(dot, crs) & 0xffu) << (8 * j);
        }
        *out++ = pack;
    }
    st[0] = pa;
}
