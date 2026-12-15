/*
 * cvbs_stream.h -- streaming NTSC/PAL decoder from FM phase increments (stream_ph.h payload) to luma lines.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link. Clean-room; ideas credited in cvbs_stream.c (SDRangel ATV demod, sigutils tvproc,
 * SDR++ atv_decoder: free-running line counter, per-line V detection on half-line windows, H flywheel).
 *
 * Contract (the implementer may add fields to cvbs_stream_t but must keep these functions and semantics):
 * - Freestanding: no libc, no malloc, no floats in hot loops if a fixed-point path is faster on Cortex-A55.
 *   It is linked into s2_sdr_daemon (-nostdlib -ffreestanding). NEON intrinsics are allowed under __aarch64__.
 * - Input: int8 phase increments, PH_CODES_PER_PI codes == pi, at fs_hz (15.36 MS/s normally), fed in chunks of
 *   any size. sample_index is the absolute index of ph[0]; a jump means lost data (keep counting lines across it).
 * - Output: the callback is called once per decoded active line, as soon as that line's last sample has arrived
 *   (plus the luma filter delay). Never batch per field: per-line output is the whole point.
 * - A missing or damaged vertical sync must not drop a field: lines keep their row numbers from the flywheel.
 * - lane switches (PH_HF_LANE_SWITCH) are signalled with cvbs_stream_lane_switch(): reset per-line level history.
 */
#ifndef CVBS_STREAM_H
#define CVBS_STREAM_H

#include <stdint.h>

#define CVBS_STREAM_W      640
#define CVBS_STREAM_H_MAX  288

/* flags passed to the line callback */
#define CVBS_LF_FLYWHEEL   0x1u  /* row number came from the line counter, no V sync seen this field yet */
#define CVBS_LF_AFTER_GAP  0x2u  /* first lines after a stream gap */
#define CVBS_LF_NOISY      0x4u  /* FM clicks or a bad sync in this line: caller may keep the older row instead */

/* Line callback.
 * field: 0 = the field whose vertical sync (first broad pulse) starts in phase with H, at the start of a line
 *            (NTSC field 1, PAL field 1);
 *        1 = the field whose vertical sync starts at mid-line (NTSC field 2, PAL field 2).
 *   Field 1 row r starts half a field line later after its own vertical sync than field 0 row r, so on the screen it
 *   lies one frame line LOWER: in the interleaved frame, field 0 row r is frame line 2r and field 1 row r is frame
 *   line 2r + 1 (field 0 is the top field). A consumer that names its fields EVEN/ODD (sdr_rows_shm.h) must map by
 *   this definition, not by the number.
 * row:   0 .. 239 (NTSC) / 0 .. 287 (PAL), the active line within its field. In standard line numbers (NTSC line 4 and
 *        PAL line 1 start the first broad pulse of field 0): NTSC rows 0..239 are lines 21..260 (field 0) and 284..523
 *        (field 1); PAL rows 0..287 are lines 23..310 and 336..623.
 * luma:  CVBS_STREAM_W pixels, valid only during the call.
 * sync_index: the sample_index (same counter as cvbs_stream_feed) of this line's falling H sync edge, rounded.
 * flags: CVBS_LF_* above. */
typedef void (*cvbs_line_fn)(void *ctx, int row, int field, const uint8_t *luma, uint64_t sync_index, uint32_t flags);

typedef struct cvbs_stream cvbs_stream_t;   /* defined in cvbs_stream_impl.h by the implementer, fixed size */

#include "cvbs_stream_impl.h"

void cvbs_stream_init(cvbs_stream_t *st, uint32_t fs_hz, cvbs_line_fn cb, void *ctx);
void cvbs_stream_feed(cvbs_stream_t *st, const int8_t *ph, uint32_t n, uint64_t sample_index);
void cvbs_stream_lane_switch(cvbs_stream_t *st);

/* counters for logs and tests.
 * samples: NOT a count of samples fed; it is the sample_index the decoder expects next (index of the last sample fed
 *          + 1), 0 before the first feed. It equals the count only for a stream that started at index 0 with no gap.
 * gaps:    sample_index jumps (forward gaps and restarts). A backwards jump, or a forward jump longer than 2 frames
 *          (CVS_RESTART_FRAMES), restarts acquisition (H, V and levels measured again, at O(1) cost). */
typedef struct {
    uint64_t samples, lines_out, fields, vsync_seen, vsync_missed_flywheel, gaps, lines_noisy;
    uint32_t locked;          /* 1 = H and V locked */
    uint32_t is_pal;
    float    line_samples;    /* measured samples per line */
    /* round 4 (drone window 1), appended: callers must be rebuilt */
    float    line_samples_mean;  /* slow mean of the PLL's L over confident lines since the last H lock (fs / it =
                                    line rate: 15625 PAL, 15734 NTSC) */
    uint64_t hlocks;          /* H (re)locks */
    uint64_t vdrop;           /* re-locks out of line phase with the projection: V phase dropped */
    uint64_t vrelocks;        /* V phase changed while V was locked (a V that disagreed was adopted) */
    uint64_t std_switches;    /* PAL/NTSC switched from the tracked line length */
    uint64_t unplaced;        /* lines decoded while V was unlocked (not delivered) */
    /* round 5 (A1, honest counters), appended: callers must be rebuilt. fields / lines_out count the field clock and
       every delivered row; these count only what carried picture:
       - a locked field is a field (V locked, one field index) in which >= CVS_LOCKED_FIELD_H (20) decoded lines had
         their own measured H edge (fresh, not coasted on the flywheel); counted when the 20th such line arrives;
       - a flywheel line is a decoded line (H tracking) whose H edge was not found, so it was placed on the PLL
         prediction (lines skipped across record holes are not decoded and not counted);
       - a locked row is an active row delivered by the callback inside a locked field (lines_out counts all rows;
         PAL full picture = 14400 rows/s). */
    uint64_t locked_fields;
    uint64_t flywheel_lines;
    uint64_t locked_rows;
    /* round 7 (lane D), appended: relevels = slicer re-taken after a level jump (CVS_R7_RELEVEL); vfalse = disagreeing
       V runs rejected by the pattern rule (CVS_R7_VPAT); hlost = H losses (16 or 48 missing edges), hlost_gap = of
       them the ones whose miss run began within 3 lines after a hole; acq_lines = line periods spent re-acquiring H
       (from each loss to the next lock) */
    uint64_t relevels, vfalse, hlost, hlost_gap, acq_lines;
} cvbs_stream_stats_t;
#define CVBS_STATS_HAS_R7 1
#define CVBS_STATS_HAS_LOCKED_FIELDS 1   /* daemon_stream.h prints dec_locked_fields from stats.locked_fields */
void cvbs_stream_get_stats(const cvbs_stream_t *st, cvbs_stream_stats_t *out);

/* Chroma on a second core (2026-12-15, issue #92 option 1). With cvbs_stream_chroma_async != 0 the per-pixel chroma
 * demodulation is deferred: the decoder thread copies each finished line's raw samples and LO/rotation state into a
 * small lock-free single-producer/single-consumer ring and moves on (the luma path and the line callback are not
 * touched). The worker thread — the daemon runs it on a core outside --cpus — calls this to run the pending jobs and
 * hand each finished row's UV to on_uv (uv = CVBS_STREAM_W bytes, valid only during the call). Returns how many jobs
 * ran; on_uv == NULL runs and discards (a stall check). With the flag 0 (the default) the demodulation runs inline in
 * the decoder thread byte for byte and this function has nothing to do. */
uint32_t cvbs_stream_chroma_drain(void (*on_uv)(void *ctx, int32_t row, const uint8_t *uv), void *ctx);

#endif
