/* SPDX-License-Identifier: AGPL-3.0-or-later
 *
 * Offline bench for the per-row NTSC chroma render of issue #92 (live colour, candidate c1, PR #93).
 *
 * The algorithm is the one PR #93 ports from AnalG3N v9.1 (comb at +-half a subcarrier cycle, synchronous demod
 * against the burst-referenced LO, 7-tap boxcar, BT.601, 320 Cb,Cr pairs). AnalG3N is GPL-3.0-or-later; the code
 * here is a rewrite from reading PR #93, kept to the same arithmetic so its output can be compared byte for byte.
 * No device code: this builds and runs on a PC (x86-64 natively, aarch64 under qemu-user or on the A55 itself).
 */
#ifndef COLOUR_KERNEL_H
#define COLOUR_KERNEL_H
#include <stdint.h>

#define CK_W        640        /* luma pixels per row (CVBS_STREAM_W) */
#define CK_SPAN_MAX 2048       /* CVS_SPAN_MAX */
#define CK_RING     (1u << 20) /* prefix-sum ring (the daemon's CVS_MASK + 1 is a power of two as well) */
#define CK_MASK     (CK_RING - 1u)

typedef struct {
    /* geometry (set once per standard) */
    double   us, act0, actd, half, step, w_sc, Ln;
    int32_t  span;
    uint64_t sc_p, sc_q, base;
    /* per-line state the render reads (normally set by the burst PLL) */
    float    pll_c, pll_s, c_sat, ref_c, ref_s, c_inv_span, fsc_dphi;
    /* input: prefix sums of the sample codes, as the daemon keeps them */
    const uint32_t *pre;
    /* scratch */
    float    cx[CK_SPAN_MAX + 8];
    float    cu[CK_W + 8], cv[CK_W + 8];
    float    cd[CK_W + 8];
    uint8_t  uv[CK_W];
} ck_state_t;

/* per-section timing, filled by the instrumented variants (nanoseconds summed over calls) */
typedef struct { double gather, pixel, box; } ck_prof_t;

void ck_geometry(ck_state_t *st, uint32_t fs_hz);
void ck_render_ref(ck_state_t *st, double e);   /* same arithmetic as PR #93 colour_render, full rate */
void ck_render_half(ck_state_t *st, double e);  /* same arithmetic as PR #114 (CVS_HALF_CHROMA 1) */
void ck_render_fast(ck_state_t *st, double e);  /* this bench's restructured version (vectorisable / NEON) */
void ck_render_truth(ck_state_t *st, double e); /* double-precision yardstick */
void ck_render_ref_prof(ck_state_t *st, double e, ck_prof_t *p);
void ck_render_fast_prof(ck_state_t *st, double e, ck_prof_t *p);

#endif
