/*
 * sdr_rows_shm.h -- shared memory between the decoder (s2_sdr_daemon, writer) and sdr_plane_out (reader).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 *
 * The daemon is a static freestanding binary; sdr_plane_out is a bionic binary (it must dlopen libduml_hal.so).
 * They share one mmap(MAP_SHARED) file, default path SDR_ROWS_PATH. Single writer, any number of readers.
 * The file must be on tmpfs (on the goggles /tmp is tmpfs, 32 MiB; this file is 190160 B, + 2304 B of sdr_rows_ext_t since round 7). On ext4 (/data) the first
 * store to a page after writeback takes a page_mkwrite fault that waits for the journal: measured up to 230 ms on the
 * decoder thread (2026-12-08). The daemon refuses a non-tmpfs path unless it is given --allow-non-tmpfs.
 *
 * Field parity (field below): the decoder's field number, stored as is (lane A, cvbs_stream.c):
 *   SDR_FIELD_EVEN (0) = decoder field 0 = V sync in phase with H = NTSC field 1
 *   SDR_FIELD_ODD  (1) = decoder field 1 = V sync at mid-line     = NTSC field 2
 * EVEN/ODD name the frame-row parity when the two fields are woven: frame row = 2 * row + field (in lane A's row
 * numbering field 1 lies half a field line below field 0). They are not the broadcast names: broadcast practice
 * calls NTSC field 1 the "odd" field.
 *
 * Writer, per finished line (as soon as the decoder emits it, never batched per field):
 *   1. copy luma into rows[row]
 *   2. row_t_ns[row] = CLOCK_MONOTONIC now; row_sync_index[row] = sample index of the line's sync edge
 *   3. store-release row_seq[row] = ++write_seq_local
 *   4. store-release write_seq = write_seq_local
 *   5. if waiters != 0: futex(FUTEX_WAKE, &write_seq, INT_MAX)   (shared futex, not FUTEX_PRIVATE)
 * Reader: futex(FUTEX_WAIT, &write_seq, last_seen) with a short timeout, then copy every row whose row_seq changed
 * since its last pass (latest wins: older rows are simply overwritten, nothing is queued).
 * A row may be read while being rewritten (seqlock-free on purpose: a torn row lasts < 1 frame and costs no latency).
 */
#ifndef SDR_ROWS_SHM_H
#define SDR_ROWS_SHM_H

#include <stdint.h>

#define SDR_ROWS_PATH     "/tmp/odji_rows.shm"   /* tmpfs, see above (round 2; was /data/local/tmp/odji/rows.shm) */
#define SDR_ROWS_MAGIC    0x31574f52u     /* "ROW1" */
#define SDR_ROWS_VERSION  1u
#define SDR_ROWS_W        640u
#define SDR_ROWS_H_MAX    288u

#define SDR_FIELD_EVEN    0u
#define SDR_FIELD_ODD     1u

typedef struct {
    uint32_t magic;                        /* SDR_ROWS_MAGIC once the writer has initialised the file */
    uint32_t version;                      /* SDR_ROWS_VERSION */
    uint32_t w;                            /* SDR_ROWS_W */
    uint32_t h;                            /* active rows: 240 (NTSC) or 288 (PAL) */
    volatile uint32_t write_seq;           /* futex word, bumped after every row */
    volatile uint32_t waiters;             /* readers currently blocked in FUTEX_WAIT (advisory) */
    volatile uint32_t writer_pid;
    volatile uint32_t field;               /* SDR_FIELD_* of the most recent row (mapping in the header comment) */
    volatile uint32_t lines_total;         /* lines written since start */
    volatile uint32_t fields_total;        /* fields completed since start */
    volatile uint32_t gaps_total;          /* stream gaps seen by the writer */
    uint32_t ext_flags;                    /* round 7: SDR_ROWS_EXT_* (0 = nothing after this struct; was reserved0) */
    uint64_t reserved[4];
    volatile uint32_t row_seq[SDR_ROWS_H_MAX];
    volatile uint64_t row_t_ns[SDR_ROWS_H_MAX];
    volatile uint64_t row_sync_index[SDR_ROWS_H_MAX];
    uint8_t rows[SDR_ROWS_H_MAX][SDR_ROWS_W];
} sdr_rows_shm_t;

/* Round 7 (lane D): optional extension right after sdr_rows_shm_t in the same file (offset sizeof(sdr_rows_shm_t)).
 * sizeof(sdr_rows_shm_t) and every offset above are unchanged, so readers built before round 7 and their size checks
 * keep working with a new writer, and new readers with an old writer. A reader uses the extension only when
 * ext_flags has the bit AND the file is at least SDR_ROWS_FILE_BYTES long.
 *   row_hold_ns[row]: row_t_ns[row] - CLOCK_MONOTONIC reap time of the record that held the row's sync edge
 *   (how long the line waited in the A55 after its first sample arrived), 0 = unknown (the edge lies in no recent
 *   record, e.g. a flywheel line projected into a hole). Written before row_seq[row]. */
#define SDR_ROWS_EXT_HOLD 0x1u
typedef struct {
    volatile uint64_t row_hold_ns[SDR_ROWS_H_MAX];
} sdr_rows_ext_t;
#define SDR_ROWS_FILE_BYTES (sizeof(sdr_rows_shm_t) + sizeof(sdr_rows_ext_t))

/* 2026-12-12 (colour, brief stream/BRIEF-colour-port-2026-12-12.md): second extension right after sdr_rows_ext_t, at
 * offset SDR_ROWS_FILE_BYTES. Written only by a daemon run with colour=1, which then maps SDR_ROWS_FILE_BYTES_UV and sets
 * SDR_ROWS_EXT_UV; without colour the file and ext_flags are as before (the bit is cleared). A reader uses it only when
 * ext_flags has the bit AND the file is at least SDR_ROWS_FILE_BYTES_UV long; otherwise its chroma stays grey (128).
 *   uv[row]: 320 interleaved Cb,Cr pairs (NV12 order, Cb first; full-range BT.601, 128 = no colour), pair i covers luma
 *   pixels 2i and 2i + 1 of rows[row]. Written before row_seq[row], like the luma. */
#define SDR_ROWS_EXT_UV 0x2u
typedef struct {
    uint8_t uv[SDR_ROWS_H_MAX][SDR_ROWS_W];
} sdr_rows_ext_uv_t;
#define SDR_ROWS_FILE_BYTES_UV (SDR_ROWS_FILE_BYTES + sizeof(sdr_rows_ext_uv_t))

/* 2026-12-15 (issue #92 option 1): third extension right after the UV extension, at offset SDR_ROWS_FILE_BYTES_UV.
 * Written only by a daemon run with colour=1 AND chroma_async=1, where the chroma worker thread (a second core, off
 * --cpus) publishes the UV rows; the decoder thread then no longer copies uv with its luma. sizeof(sdr_rows_shm_t),
 * sdr_rows_ext_t and sdr_rows_ext_uv_t and every offset above are unchanged, so readers built before this keep working
 * (they read uv[row] keyed by row_seq[row] exactly as before; a uv row they catch before the worker has written it is
 * simply the previous frame's, latest wins). A reader uses uv_seq only when ext_flags has SDR_ROWS_EXT_UVSEQ AND the
 * file is at least SDR_ROWS_FILE_BYTES_UVSEQ long.
 *   uv_seq[row]: bumped (store-release) by the worker after it has stored uv[row] for that row, once per published
 *   row, monotonic per row. A reader that knows this extension can tell a fresh uv[row] (uv_seq[row] advanced with the
 *   row_seq[row] it just saw) from a stale one and fall back to grey or the previous frame otherwise. */
#define SDR_ROWS_EXT_UVSEQ 0x4u
typedef struct {
    volatile uint32_t uv_seq[SDR_ROWS_H_MAX];
} sdr_rows_ext_uvseq_t;
#define SDR_ROWS_FILE_BYTES_UVSEQ (SDR_ROWS_FILE_BYTES_UV + sizeof(sdr_rows_ext_uvseq_t))

#endif
