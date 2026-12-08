/*
 * daemon_cvbs_stub.c -- TEST STUB of the cvbs_stream.h API for lane D builds made before lane A's decoder exists.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane D, 2026-12-08). Own code.
 *
 * NOT FOR THE FINAL BUILD. s2_sdr_daemon links stream/cvbs_stream.c (lane A) instead; when this stub is linked the
 * daemon reports decoder=stub in analog.status and in its summary line (weak symbol cvbs_stream_impl_name).
 *
 * What it does: a crude sync slicer (40 samples under -30 codes = H edge, 300 = V), a free-running line counter
 * and a 640-pixel nearest-sample luma map. Just enough to drive the record parser, the shm writer and the timing
 * statistics with plausible line rates. Its state is a static (one instance), so it fits any cvbs_stream_t.
 */
#include "cvbs_stream.h"

const char cvbs_stream_impl_name[] = "stub";

#define STUB_TH        (-30)   /* codes: sync tip ~ -50, blanking ~ -11, white ~ +52 */
#define STUB_H_RUN     40u
#define STUB_V_RUN     300u
#define STUB_LINE      976u    /* nominal NTSC line at 15.36 MS/s */
#define STUB_MIN_LINE  700u    /* edges closer than this are half-line pulses */
#define STUB_ACT0      161u    /* sync edge -> first active sample (~10.5 us) */
#define STUB_ACTN      808u    /* active samples (~52.6 us) */
#define STUB_ROW0      17      /* lines from V detection to row 0 */

static struct {
    cvbs_line_fn cb;
    void *ctx;
    uint64_t next_index, sync_index;
    uint32_t have, below, pos, flags_next;
    int32_t line, field, vseen;
    int8_t buf[1280];
    uint8_t luma[CVBS_STREAM_W];
    cvbs_stream_stats_t s;
} S;

static void stub_emit(uint32_t len)
{
    int32_t row = S.vseen ? S.line - STUB_ROW0 : (int32_t)((uint32_t)S.line % 240u);
    uint32_t fl = S.flags_next | (S.vseen ? 0u : CVBS_LF_FLYWHEEL) | (len > 1279u ? CVBS_LF_NOISY : 0u);
    if (row >= 0 && row < 240) {
        for (uint32_t x = 0; x < CVBS_STREAM_W; x++) {
            uint32_t k = STUB_ACT0 + (x * STUB_ACTN) / CVBS_STREAM_W;
            int32_t v = k < len && k < 1280u ? S.buf[k] : 0;
            int32_t y = ((v + 11) * 255) / 64;
            S.luma[x] = (uint8_t)(y < 0 ? 0 : y > 255 ? 255 : y);
        }
        S.cb(S.ctx, row, S.field, S.luma, S.sync_index, fl);
        S.s.lines_out++;
        if (fl & CVBS_LF_NOISY) S.s.lines_noisy++;
        S.flags_next = 0u;
    }
    S.line++;
    if (S.line > 270) { S.line = 0; S.field ^= 1; S.s.vsync_missed_flywheel++; S.s.fields++; }
}

void cvbs_stream_init(cvbs_stream_t *st, uint32_t fs_hz, cvbs_line_fn cb, void *ctx)
{
    (void)st;
    uint8_t *p = (uint8_t *)&S;
    for (uint32_t i = 0; i < sizeof(S); i++) p[i] = 0;
    S.cb = cb; S.ctx = ctx;
    S.s.line_samples = (float)fs_hz / 15734.264f;
}

void cvbs_stream_lane_switch(cvbs_stream_t *st) { (void)st; S.below = 0u; }

void cvbs_stream_feed(cvbs_stream_t *st, const int8_t *ph, uint32_t n, uint64_t sample_index)
{
    (void)st;
    if (S.have && sample_index != S.next_index) {          /* gap: coast the line counter across it */
        uint64_t jump = sample_index > S.next_index ? sample_index - S.next_index : 0u;
        uint64_t adv = ((uint64_t)S.pos + jump) / STUB_LINE;
        S.line += (int32_t)(adv > 1000u ? 1000u : adv);
        while (S.line > 270) { S.line -= 271; S.field ^= 1; }
        S.sync_index += adv * STUB_LINE;
        S.pos = (uint32_t)(((uint64_t)S.pos + jump) % STUB_LINE);
        S.below = 0u;
        S.flags_next |= CVBS_LF_AFTER_GAP;
        S.s.gaps++;
    }
    if (!S.have) { S.sync_index = sample_index; S.have = 1u; }
    for (uint32_t k = 0; k < n; k++) {
        int32_t v = ph[k];
        if (S.pos < 1280u) S.buf[S.pos] = (int8_t)v;
        S.pos++;
        if (v < STUB_TH) {
            S.below++;
            if (S.below == STUB_H_RUN && S.pos - STUB_H_RUN >= STUB_MIN_LINE) {
                uint32_t len = S.pos - STUB_H_RUN;
                stub_emit(len);
                S.sync_index += len;
                for (uint32_t j = 0; j < STUB_H_RUN; j++) S.buf[j] = (int8_t)STUB_TH;
                S.pos = STUB_H_RUN;
            } else if (S.below == STUB_V_RUN && (S.line > 200 || !S.vseen)) {
                S.line = 0; S.field ^= 1; S.vseen = 1; S.s.vsync_seen++; S.s.fields++;
            }
        } else {
            S.below = 0u;
        }
        if (S.pos >= 1279u + STUB_H_RUN) {                  /* no edge: flywheel one nominal line */
            stub_emit(1280u);
            S.sync_index += STUB_LINE;
            S.pos -= STUB_LINE;
        }
    }
    S.next_index = sample_index + n;
    S.s.samples += n;
    S.s.locked = (uint32_t)S.vseen;
}

void cvbs_stream_get_stats(const cvbs_stream_t *st, cvbs_stream_stats_t *out)
{
    (void)st;
    const uint8_t *src = (const uint8_t *)&S.s;
    uint8_t *dst = (uint8_t *)out;
    for (uint32_t i = 0; i < sizeof(*out); i++) dst[i] = src[i];   /* no memcpy in the freestanding daemon */
}
