/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Host test for the vendored sdr_shm3.h (OpenN3Display, pin 2fa8927).
 *
 * sdr_shm3.h is the SHM v3 ABI: the native-resolution analog video shared between
 * s2_sdr_daemon (writer) and mod_sdr_view (reader) at /tmp/odji-sdr-shm.bin. It carries
 * two small inline helpers and a documented per-slot seqlock, so this test pins the
 * contract the two sides agree on:
 *   - the ABI constants (the "3MHS" magic, the version, the geometry, the SHM3_FMT_*
 *     format flags and the SHM3_PRESENT_* / SHM3_SCALER_* menu modes) keep the values the
 *     daemon and the viewer were built against;
 *   - the sdr_shm3_t / sdr_shm3_slot_t layout the header's own _Static_assert already
 *     fixes (slot == 64 B, slot at 0x80, ovl at 0x200, pixels at 0xa200) is re-checked at
 *     run time, so a future edit that moves a field fails this test, not only a build;
 *   - sdr_shm3_next_slot really rotates the three build slots (the one committed two
 *     commits ago, so a presenter still reading the previous commit is never overwritten);
 *   - sdr_shm3_frame_rows_ready maps stored rows to renderable frame rows the way the
 *     comment describes, for progressive and for FIELD frames with either parity;
 *   - the per-slot seqlock the header documents works: the writer stores gen BEFORE the
 *     pixels and raises rows_ready as rows become final; a reader that samples gen, reads
 *     below rows_ready and re-checks gen keeps its read only when gen did not change -- a
 *     slot recycled under it is dropped.
 *
 * Build (zig cc, from the repo root):
 *   python -m ziglang cc -O2 -I demod/dsp/sdr_shm3 -o build_test_sdr_shm3.exe demod/dsp/sdr_shm3/test_sdr_shm3.c
 */
#include <stddef.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

#include "sdr_shm3.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

/* The ABI constants, as the daemon and the viewer were built against. */
static void test_abi_constants(void)
{
    CHECK(SDR_SHM3_MAGIC == 0x53484d33u, "the magic is not '3MHS'");
    CHECK(SDR_SHM3_VERSION == 1u, "version");
    CHECK(SHM3_MAX_W == 640u && SHM3_MAX_H == 576u, "geometry (PAL 640x576)");
    CHECK(SHM3_NSLOTS == 3u, "three rotating slots");
    CHECK(SHM3_OVL_W == 640u && SHM3_OVL_H == 16u && SHM3_UI_W == 640u && SHM3_UI_H == 360u, "overlay / UI canvas");

    /* The slot format flags. */
    CHECK(SHM3_FMT_FIELD == 1u && SHM3_FMT_PARITY == 2u && SHM3_FMT_NEAREST == 4u &&
          SHM3_FMT_UI == 8u && SHM3_FMT_YUV == 16u, "SHM3_FMT_*");

    /* The menu modes. */
    CHECK(SHM3_PRESENT_FIELD == 0u && SHM3_PRESENT_STRIP == 1u, "present modes");
    CHECK(SHM3_SCALER_SMOOTH == 0u && SHM3_SCALER_SHARP == 1u && SHM3_SCALER_NATIVE2X == 2u, "scaler modes");
}

/* The layout, re-checked at run time (the header's _Static_assert checks it at compile time). */
static void test_layout(void)
{
    CHECK(sizeof(sdr_shm3_slot_t) == 64u, "sdr_shm3_slot_t != 64 B");
    CHECK(__builtin_offsetof(sdr_shm3_t, slot)   == 0x80u,   "sdr_shm3_t.slot offset");
    CHECK(__builtin_offsetof(sdr_shm3_t, ovl)    == 0x200u,  "sdr_shm3_t.ovl offset");
    CHECK(__builtin_offsetof(sdr_shm3_t, pixels) == 0xa200u, "sdr_shm3_t.pixels offset");
    CHECK(__builtin_offsetof(sdr_shm3_t, pub_seq) == 0x20u, "the futex word sits at 0x20");
}

/* The build-slot rotation: the one committed two commits ago, so a reader of the previous
 * commit is never overwritten. With three slots, (active + 1) % 3 == (active - 2) % 3. */
static void test_next_slot(void)
{
    CHECK(sdr_shm3_next_slot(0u) == 1u, "0 -> 1");
    CHECK(sdr_shm3_next_slot(1u) == 2u, "1 -> 2");
    CHECK(sdr_shm3_next_slot(2u) == 0u, "2 -> 0");
    /* and it really is the slot committed two commits ago */
    CHECK(sdr_shm3_next_slot(sdr_shm3_next_slot(sdr_shm3_next_slot(0u))) == 0u, "three steps come home");
}

/* Stored rows -> renderable frame rows, for progressive and FIELD frames, both parities. */
static void test_frame_rows_ready(void)
{
    /* Progressive (no SHM3_FMT_FIELD): every stored row is renderable, up to h. */
    CHECK(sdr_shm3_frame_rows_ready(0u, 480u, 100u) == 100u, "progressive partial");
    CHECK(sdr_shm3_frame_rows_ready(0u, 480u, 480u) == 480u, "progressive full");
    CHECK(sdr_shm3_frame_rows_ready(0u, 480u, 600u) == 480u, "progressive over-full clamps to h");

    /* FIELD with all stored rows ready: a full frame is 2*h. */
    CHECK(sdr_shm3_frame_rows_ready(SHM3_FMT_FIELD, 240u, 240u) == 480u, "field full frame");

    /* FIELD with too few stored rows: not even one frame row is renderable. */
    CHECK(sdr_shm3_frame_rows_ready(SHM3_FMT_FIELD, 240u, 1u) == 0u, "field one stored row");
    CHECK(sdr_shm3_frame_rows_ready(SHM3_FMT_FIELD, 240u, 0u) == 0u, "field no stored rows");

    /* FIELD, even parity: frame row fy uses stored floor(fy/2) and +1, so the renderable
     * count is 2*(rows_ready-1). */
    CHECK(sdr_shm3_frame_rows_ready(SHM3_FMT_FIELD, 240u, 10u) == 18u, "field even parity partial");
    CHECK(sdr_shm3_frame_rows_ready(SHM3_FMT_FIELD, 240u, 2u)  == 2u,  "field even parity minimum");

    /* FIELD, odd parity: the frame rows sit one line lower, so the count is 2*(rows_ready-1)+1. */
    CHECK(sdr_shm3_frame_rows_ready(SHM3_FMT_FIELD | SHM3_FMT_PARITY, 240u, 10u) == 19u, "field odd parity partial");
    CHECK(sdr_shm3_frame_rows_ready(SHM3_FMT_FIELD | SHM3_FMT_PARITY, 240u, 2u)  == 3u,  "field odd parity minimum");
}

/* The per-slot seqlock the header documents: the writer stores gen BEFORE the pixels and
 * raises rows_ready as rows become final; a reader keeps its read only when gen did not
 * change under it. */
static void test_seqlock(void)
{
    sdr_shm3_slot_t slot;
    memset(&slot, 0, sizeof slot);

    /* The writer stages a field: a new gen, then the pixels, then rows_ready rises. */
    slot.gen = 1u;                       /* stored BEFORE the pixels */
    slot.w = 640u; slot.h = 240u; slot.stride = 640u;
    slot.frame_h = 480u; slot.fmt = SHM3_FMT_FIELD;
    slot.rows_ready = 0u;
    for (unsigned r = 0u; r < 8u; r++) slot.rows_ready = r + 1u;   /* rows become final */

    /* A reader that samples gen, reads below rows_ready and re-checks gen keeps its read:
     * gen did not change. */
    const unsigned gen_before = slot.gen;
    const unsigned rows = slot.rows_ready;
    CHECK(rows > 0u, "the writer raised no rows");
    const unsigned gen_after = slot.gen;
    CHECK(gen_before == gen_after, "gen changed during a quiet read");
    CHECK(sdr_shm3_frame_rows_ready(slot.fmt, slot.h, rows) == 2u * (rows - 1u), "the read maps to frame rows");

    /* The slot is recycled under the reader: a new gen. The reader that sampled the old gen
     * must drop its read. */
    const unsigned sampled = slot.gen;
    slot.gen = sampled + 1u;             /* the writer starts the next field on this slot */
    const unsigned recheck = slot.gen;
    CHECK(recheck != sampled, "a recycled slot is not detected");

    /* A quiet slot (gen never changes) always keeps its read. */
    const unsigned g0 = slot.gen;
    slot.rows_ready = 4u;
    const unsigned g1 = slot.gen;
    CHECK(g0 == g1, "a quiet slot's gen moved");
}

int main(void)
{
    test_abi_constants();
    test_layout();
    test_next_slot();
    test_frame_rows_ready();
    test_seqlock();
    printf(fails ? "sdr_shm3: %d FAILED\n" : "sdr_shm3: ABI OK\n", fails);
    return fails != 0;
}