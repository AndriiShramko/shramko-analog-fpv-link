/*
 * ap_ph_parse.h -- byte-stream parser and checker for CMD_IQ_STREAM_PH records (stream_ph.h), libc-free.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane B). Used by s2_usb3_ctl.c `phstream` and by stream/ap_ph_kernel_test.c.
 *
 * Feed arbitrary pieces of the bulk-IN byte stream; records are found by PH_MAGIC (resync byte by byte),
 * checked for seq and sample_index continuity, counted by flag, and - when a testvec is configured - compared
 * byte for byte against the host computation of the same kernel. An odji_rsp with cmd == rsp_cmd (the reply to
 * the command that stopped the stream) ends parsing and sets rsp_found.
 */
#ifndef AP_PH_PARSE_H
#define AP_PH_PARSE_H

#include <stdint.h>
#include "stream_ph.h"
#include "ap_ph_kernel.h"

#define APP_ODJI_MAGIC 0x494a444fu
#define APP_BUF_CAP    (4u * 65536u)

typedef struct {
    /* configuration */
    const uint32_t *tv;      /* testvec words (APK_TV_STEPS steps) or 0 */
    const int8_t *lut;
    const uint8_t *a8f;      /* round 6: folded ABS8 table for ABS8 / ABS8-D2 testvec records (0 = not checked) */
    uint32_t tv_single;      /* 1: single-antenna stream, payload from ring word tv_word whatever the lane id */
    uint32_t tv_word;
    uint32_t rsp_cmd;        /* 0 = none */
    uint32_t *m7;            /* per-record m7_cycles (optional) */
    uint32_t *m7n;           /* per-record n (optional) */
    uint32_t m7_cap;
    /* round 12 step 3: per-record lag = receive time (now_us, set by the caller before app_feed) - record end index at
       lag_khz; lag[] optional (0 = off) */
    int64_t *lag;
    uint32_t lag_cap, lag_khz, lag_n;
    uint64_t now_us;
    /* state */
    uint8_t buf[APP_BUF_CAP];
    uint32_t len;
    uint32_t have_prev, exp_seq;
    uint64_t exp_idx;
    /* results */
    uint64_t records, payload, skipped, lost_steps, tv_checked, tv_mismatch;
    uint32_t seq_gaps, idx_gaps, f_gap, f_over, f_switch, f_testvec, lanes[3], m7_n, rsp_found, rsp_status;
    uint64_t first_idx, last_idx;
    /* round 2: lane B header bits and the CMD_IQ_STREAM_PH trailer (ap_bench.h) */
    uint32_t f_foreign, f_inline, end_found, end_status;
    ap_ph_end_t end;
} app_t;

/* round 12 step 3: lag statistics in us relative to the run's minimum: out[0..3] = p50, p90, p99, max (50 us bins,
   values >= 204.75 ms fall in the last bin; max is exact) */
static inline void app_lag_stats(const int64_t *v, uint32_t n, uint32_t out[4])
{
    static uint32_t hist[4096];
    out[0] = out[1] = out[2] = out[3] = 0u;
    if (!n) return;
    int64_t mn = v[0], mx = v[0];
    for (uint32_t i = 1; i < n; i++) { if (v[i] < mn) mn = v[i]; if (v[i] > mx) mx = v[i]; }
    for (uint32_t i = 0; i < 4096u; i++) hist[i] = 0u;
    for (uint32_t i = 0; i < n; i++) { const uint64_t b = (uint64_t)(v[i] - mn) / 50u; hist[b < 4095u ? b : 4095u]++; }
    static const uint32_t pc[3] = { 50u, 90u, 99u };
    for (uint32_t k = 0; k < 3u; k++) {
        const uint64_t want = ((uint64_t)n * pc[k] + 99u) / 100u;
        uint64_t c = 0u;
        uint32_t b = 0u;
        while (b < 4095u && (c += hist[b]) < want) b++;
        out[k] = b * 50u;
    }
    out[3] = (uint32_t)(mx - mn);
}

static inline uint32_t app_rd32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static inline void app_record(app_t *p, const uint8_t *r)
{
    const ph_hdr_t *h = (const ph_hdr_t *)(const void *)r;
    const int8_t *pay = (const int8_t *)(r + sizeof(ph_hdr_t));
    uint32_t n = h->n;
    const uint32_t d2 = (h->flags & AP_PH_HF_D2) ? 1u : 0u, nsteps = d2 ? 2u * n : n;   /* D2: index in ring steps */
    if (p->have_prev) {
        if (h->seq != p->exp_seq) p->seq_gaps++;
        if (h->sample_index != p->exp_idx) {
            p->idx_gaps++;
            if (h->sample_index > p->exp_idx) p->lost_steps += h->sample_index - p->exp_idx;
        }
    } else {
        p->first_idx = h->sample_index;
    }
    p->have_prev = 1u;
    p->exp_seq = h->seq + 1u;
    p->exp_idx = h->sample_index + nsteps;
    p->last_idx = h->sample_index + nsteps;
    if (p->lag && p->lag_khz && p->lag_n < p->lag_cap)
        p->lag[p->lag_n++] = (int64_t)p->now_us - (int64_t)((h->sample_index + nsteps) * 1000ull / p->lag_khz);
    p->records++;
    p->payload += n;
    if (h->flags & PH_HF_GAP) p->f_gap++;
    if (h->flags & PH_HF_OVERRUN) p->f_over++;
    if (h->flags & PH_HF_LANE_SWITCH) p->f_switch++;
    if (h->flags & PH_HF_TESTVEC) p->f_testvec++;
    if (h->flags & AP_PH_HF_FOREIGN) p->f_foreign++;
    if (h->flags & AP_PH_HF_INLINE) p->f_inline++;
    if (h->lane < 3u) p->lanes[h->lane]++;
    if (p->m7 && p->m7_n < p->m7_cap) {
        p->m7[p->m7_n] = h->m7_cycles;
        if (p->m7n) p->m7n[p->m7_n] = n;
        p->m7_n++;
    }
    if (p->tv && p->a8f && (h->flags & PH_HF_TESTVEC) && (h->flags & AP_PH_HF_ABS8)) {
        uint32_t w = p->tv_single ? p->tv_word : (h->lane & 1u);
        for (uint32_t k = 0; k < n; k++) {
            int8_t e = apk_tv_expect_a8(p->tv, h->sample_index + (d2 ? 2u * k : k), w, p->a8f, d2,
                                        (k == 0u && (h->flags & PH_HF_GAP)) ? 1u : 0u);
            if (pay[k] != e) p->tv_mismatch++;
        }
        p->tv_checked += n;
    } else if (p->tv && p->lut && (h->flags & PH_HF_TESTVEC) && !(h->flags & AP_PH_HF_ABS8)) {
        uint32_t mode = p->tv_single ? p->tv_word : (h->lane >= 2u ? 2u : h->lane);
        for (uint32_t k = 0; k < n; k++) {
            int8_t e = (k == 0u && (h->flags & PH_HF_GAP)) ? (int8_t)0
                     : apk_tv_expect(p->tv, h->sample_index + k, mode, p->lut);
            if (pay[k] != e) p->tv_mismatch++;
        }
        p->tv_checked += n;
    }
}

static inline void app_parse(app_t *p)
{
    uint32_t pos = 0;
    while (!p->rsp_found && p->len - pos >= 16u) {
        uint32_t m = app_rd32(p->buf + pos);
        if (m == APP_ODJI_MAGIC && app_rd32(p->buf + pos + 4u) == CMD_IQ_STREAM_PH &&
            app_rd32(p->buf + pos + 12u) <= 4096u) {                     /* the stream's trailer */
            uint32_t ln = app_rd32(p->buf + pos + 12u);
            if (p->len - pos < 16u + ln) break;
            p->end_found++;
            p->end_status = app_rd32(p->buf + pos + 8u);
            uint8_t *d = (uint8_t *)&p->end;
            for (uint32_t i = 0; i < (uint32_t)sizeof(p->end); i++) d[i] = (i < ln) ? p->buf[pos + 16u + i] : 0u;
            pos += 16u + ln;
            continue;
        }
        if (m == APP_ODJI_MAGIC && p->rsp_cmd && app_rd32(p->buf + pos + 4u) == p->rsp_cmd) {
            p->rsp_found = 1u;
            p->rsp_status = app_rd32(p->buf + pos + 8u);
            pos = p->len;
            break;
        }
        if (m != PH_MAGIC) { pos++; p->skipped++; continue; }
        if (p->len - pos < sizeof(ph_hdr_t)) break;
        uint32_t n = app_rd32(p->buf + pos + 16u);
        if (n > 65536u - sizeof(ph_hdr_t)) { pos++; p->skipped++; continue; }
        if (p->len - pos < sizeof(ph_hdr_t) + n) break;
        app_record(p, p->buf + pos);
        pos += (uint32_t)sizeof(ph_hdr_t) + n;
    }
    if (pos) {
        uint32_t rest = p->len - pos;
        for (uint32_t i = 0; i < rest; i++) p->buf[i] = p->buf[pos + i];
        p->len = rest;
    }
}

static inline void app_feed(app_t *p, const uint8_t *d, uint32_t n)
{
    while (n) {
        uint32_t room = APP_BUF_CAP - p->len;
        uint32_t take = n < room ? n : room;
        for (uint32_t i = 0; i < take; i++) p->buf[p->len + i] = d[i];
        p->len += take; d += take; n -= take;
        app_parse(p);
        if (p->len == APP_BUF_CAP) { p->skipped += p->len; p->len = 0; } /* unparseable: drop */
    }
}

#endif /* AP_PH_PARSE_H */
