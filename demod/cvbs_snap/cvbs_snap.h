/* SPDX-License-Identifier: AGPL-3.0-or-later
 * cvbs_snap.h — sync-locked snapshot decoder for analog FPV FM-CVBS (NTSC / PAL)
 *
 * Why: the Sparrow2 RXDFE ring is read in non-continuous snapshots (USB ~20 MB/s
 * vs 122.88 MB/s raw at 15.36 MSPS), so a free-running flywheel demodulator never
 * holds lock across buffers.  This decoder treats every snapshot on its own:
 *   1. FM discriminator + click clamp,
 *   2. ~1 us sync slicer with levels measured from the pulses themselves,
 *   3. H / equalizing / broad pulse classification, sample rate auto-detect,
 *   4. every H pulse placed by its line number from the V-sync broad pulse,
 *   5. lines written into a persistent field, so consecutive snapshots
 *      (each ~170 of 262 lines) build one complete, stable picture.
 * Freestanding C99: no libc, no libm.
 */
#ifndef ODJI_CVBS_SNAP_H
#define ODJI_CVBS_SNAP_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CVBS_SNAP_W        640
#define CVBS_SNAP_H_MAX    288
#define CVBS_SNAP_MAX_N    262144   /* complex samples per snapshot */
#define CVBS_SNAP_LANE_MRC 2u       /* lane value: post-detection combine of lanes 0+1 (power-weighted) */
#define CVBS_SNAP_LANE_DIV 3u       /* diversity: MRC of lanes 0+1, or the better lane alone when the other is
                                       clearly noisier (quality ratio > 1.6), chosen per snapshot */

typedef struct {
    uint8_t  luma[CVBS_SNAP_H_MAX * CVBS_SNAP_W];   /* persistent field, 8-bit luma */
    uint32_t row_seq[CVBS_SNAP_H_MAX];               /* snapshot seq that last wrote each row */
    int      out_h;          /* 240 NTSC, 288 PAL */
    int      is_pal;
    int      despike;        /* 1 = run the AnalG3N 3-tap median despiker ahead of the click clamp
                                (issue #72, default 0 = off, decode path bit-identical to before) */
    int      noclamp;        /* 1 = skip the click clamp (hold-last-good); the despiker then runs alone.
                                Used by the issue #72 step-1 three-way analysis (clamp / despiker / both). */
    uint32_t seq;            /* snapshots processed */
    uint32_t last_good_seq;  /* last snapshot that wrote >= 1 line */
    /* last snapshot diagnostics */
    uint32_t fs;             /* detected sample rate, Hz */
    uint32_t n_h, n_eq, n_broad;
    uint32_t lines_written;
    uint32_t lines_rejected; /* lines dropped by the per-line quality gate */
    uint32_t lane_a_weight_pm; /* share of lane 0 in the picture: 1000 lane 0, 0 lane 1, 500 both (MRC) */
    float lane_q_a, lane_q_b;  /* DIV: lane quality (lower is better) of the last snapshot */
    int32_t ln_frac_x1000;     /* field parity: common fractional line number removed before row rounding */
    uint32_t clicks_pm;      /* FM clicks per mille */
    float    line_samples;   /* measured samples per line */
    float    tip, blank;     /* discriminator levels, rad/sample */
    int      vref;           /* 1 = V-sync found in snapshot */
    uint32_t prof_us[8];     /* stage timings when cvbs_snap_clock_us is set */
} cvbs_snap_t;

/* Optional microsecond clock for stage profiling (NULL = off). */
extern uint64_t (*cvbs_snap_clock_us)(void);

void cvbs_snap_init(cvbs_snap_t *st);

/* Decode one time-contiguous snapshot of int16 I/Q.
 *   iq      : interleaved int16, `stride` int16 values per complex sample step
 *   lane    : which I/Q pair inside the stride (0 or 1), or CVBS_SNAP_LANE_MRC
 *             (stride 4 only): both antennas combined after detection,
 *             d = arg(a[k+1]·conj(a[k]) + b[k+1]·conj(b[k])).  Needs no phase
 *             alignment between the antennas and weights each by its own power,
 *             so a fading antenna stops producing clicks.
 *   n       : number of complex steps
 *   fs_hint : 0 = auto (7.68 / 15.36 / 30.72 MSPS), else sample rate in Hz
 * Returns number of field lines written (0 = nothing usable). */
int cvbs_snap_decode_i16(cvbs_snap_t *st, const int16_t *iq, uint32_t n,
                         uint32_t stride, uint32_t lane, uint32_t fs_hint);

/* Longest time-contiguous run of valid I/Q in an unrolled ring dump.
 *   buf / nbytes : ring dump already rotated oldest-first (rotation = rot_off bytes)
 *   pair         : 0 = single lane [I,Q,0,0] expected, 1 = both lanes carry data
 *   bad_lo/bad_hi: physical ring byte window owned by another DMA producer
 *                  (Sparrow2 G3: 0x28000..0xA0000), excluded; pass 0,0 to disable
 * Returns run length in bytes (multiple of 4 KiB), *out_start = byte offset in buf. */
uint32_t cvbs_snap_find_run(const uint8_t *buf, uint32_t nbytes, uint32_t rot_off,
                            int pair, uint32_t bad_lo, uint32_t bad_hi,
                            uint32_t *out_start);

/* Scale the persistent field into a 640x360 ARGB canvas (linear vertical). */
void cvbs_snap_blit_640x360(const cvbs_snap_t *st, uint32_t *dst_argb, int dst_stride_px);

#ifdef __cplusplus
}
#endif

#endif /* ODJI_CVBS_SNAP_H */
