/*
 * ap_ph_kernel_test.c -- host test of the CMD_IQ_STREAM_PH chunk kernel (stream/ap_ph_kernel.h).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane B).
 *
 * 1. Bit-exact: the testvec stream (ring of 4096 steps, odd chunk sizes, wrap, forced lane switches, MRC) through
 *    apk_record() equals fmk_one_block() / fmk_mrc_block() run once over each lane's whole linear sequence.
 * 2. Parser: the same records as a byte stream through ap_ph_parse.h with the testvec check: 0 mismatches,
 *    and exactly 1 mismatch after one payload byte is flipped.
 * 3. Selection on a synthetic FM carrier with two antennas whose noise swaps every 300 ms, through a G2-sized ring
 *    (65536 steps): dwell >= 100 ms between switches, share of chunks on the cleaner antenna, bit-exact against
 *    per-lane references across every switch.
 * Build with -DAPK_NEG_CONTROL to break the lane hand-off; tests 1 and 3 must then fail.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "ap_ph_kernel.h"
#include "ap_ph_parse.h"
#include "ap_bench.h"

static int8_t g_lut[FMK_LUT_SIZE];
static uint32_t g_tv[2u * APK_TV_STEPS];
static uint32_t g_stg[2u * APK_BLK];
static app_t g_app;

static uint32_t pack(int32_t i, int32_t q) { return (uint32_t)(uint16_t)(int16_t)i | ((uint32_t)(uint16_t)(int16_t)q << 16); }

/* ---- test 1 + 2 ---- */
static int test_bitexact(void)
{
    const uint32_t N = 200000u;
    uint32_t *lin[2];
    int8_t *ref[3], *dev = malloc(N);
    for (int w = 0; w < 2; w++) {
        lin[w] = malloc(N * 4u);
        for (uint32_t k = 0; k < N; k++) lin[w][k] = g_tv[2u * (k % APK_TV_STEPS) + (uint32_t)w];
    }
    uint32_t *pair = malloc(N * 8u);
    for (uint32_t k = 0; k < N; k++) { pair[2u * k] = lin[0][k]; pair[2u * k + 1u] = lin[1][k]; }
    for (int m = 0; m < 3; m++) {
        fmk_state_t st = {0, 0, 0};
        ref[m] = malloc(N);
        if (m == 2) fmk_mrc_block(&st, pair, N, ref[m], g_lut);
        else fmk_one_block(&st, lin[m], N, 1u, ref[m], g_lut);
    }
    /* stream: odd chunk sizes, the lane changes every 3rd chunk (0 -> 1 -> 2 -> 0 ...) */
    static const uint32_t sizes[] = { 15360u, 1u, 4097u, 15359u, 255u, 257u, 1000u, 3u, 8191u, 15360u, 4u, 777u };
    uint8_t *bytes = malloc(N + 64u * 1024u);
    uint32_t nbytes = 0, off = 0, seq = 0;
    uint64_t idx = 0;
    uint32_t mode = 0, chunk_no = 0, switches = 0;
    apk_t k;
    memset(&k, 0, sizeof(k));
    uint64_t mism = 0, per_mode[3] = {0, 0, 0};
    while (idx < N) {
        uint32_t n = sizes[chunk_no % (sizeof(sizes) / sizeof(sizes[0]))];
        if (n > N - idx) n = (uint32_t)(N - idx);
        if (chunk_no && chunk_no % 3u == 0u) { mode = (mode + 1u) % 3u; switches++; }
        ph_hdr_t *h = (ph_hdr_t *)(bytes + nbytes);
        int8_t *pay = (int8_t *)(bytes + nbytes + 32u);
        apk_record(&k, h, pay, g_tv, APK_TV_STEPS, off, idx, n, mode, mode, 3u, seq,
                   PH_HF_TESTVEC | (chunk_no % 3u == 0u && chunk_no ? PH_HF_LANE_SWITCH : 0u), g_stg, g_lut);
        for (uint32_t i = 0; i < n; i++) {
            dev[idx + i] = pay[i];
            if (pay[i] != ref[mode][idx + i]) mism++;
        }
        per_mode[mode] += n;
        nbytes += 32u + n;
        idx += n; off = (off + n) % APK_TV_STEPS; seq++; chunk_no++;
    }
    printf("T1 bit-exact: %llu samples, %u records, %u lane changes (word0 %llu, word1 %llu, mrc %llu): "
           "mismatches vs fmk_one_block/fmk_mrc_block = %llu\n", (unsigned long long)N, seq, switches,
           (unsigned long long)per_mode[0], (unsigned long long)per_mode[1], (unsigned long long)per_mode[2],
           (unsigned long long)mism);

    /* parser over the byte stream, fed in 1000-byte pieces, with a junk prefix to exercise resync */
    memset(&g_app, 0, sizeof(g_app));
    g_app.tv = g_tv; g_app.lut = g_lut;
    static const uint8_t junk[7] = { 1, 2, 3, 0x50, 0x48, 0x53, 9 };
    app_feed(&g_app, junk, sizeof(junk));
    for (uint32_t p = 0; p < nbytes; p += 1000u) app_feed(&g_app, bytes + p, nbytes - p < 1000u ? nbytes - p : 1000u);
    printf("T2 parser: records %llu (sent %u), skipped %llu, seq gaps %u, idx gaps %u, testvec checked %llu, "
           "mismatches %llu\n", (unsigned long long)g_app.records, seq, (unsigned long long)g_app.skipped,
           g_app.seq_gaps, g_app.idx_gaps, (unsigned long long)g_app.tv_checked, (unsigned long long)g_app.tv_mismatch);
    int ok = (mism == 0 && g_app.records == seq && g_app.tv_mismatch == 0 && g_app.seq_gaps == 0 &&
              g_app.idx_gaps == 0 && g_app.tv_checked == N);
    bytes[32u + 15360u + 32u + 0u] ^= 0x01u; /* flip payload[0] of the second record */
    memset(&g_app, 0, sizeof(g_app));
    g_app.tv = g_tv; g_app.lut = g_lut;
    app_feed(&g_app, bytes, nbytes);
    printf("T2 parser control: one flipped payload byte -> mismatches %llu (expect 1)\n",
           (unsigned long long)g_app.tv_mismatch);
    ok = ok && g_app.tv_mismatch == 1u;
    (void)dev;
    return ok;
}

/* ---- test 3: selection on synthetic FM ---- */
static uint32_t g_rng = 12345u;
static double urand(void) { g_rng = g_rng * 1664525u + 1013904223u; return ((g_rng >> 8) + 0.5) / 16777216.0; }
static double grand(void) { double s = 0; for (int i = 0; i < 4; i++) s += urand(); return (s - 2.0) * 1.7320508; }

static int test_select(void)
{
    const uint32_t RING = AP_RING_G2_LEN / 8u, CH = PH_CHUNK_SAMPLES;
    const uint32_t chunks = 1200u;              /* 1.2 s */
    const uint32_t swap_chunks = 300u;          /* noise swaps every 300 ms */
    uint32_t *ring = malloc(RING * 8u);
    int8_t out[PH_CHUNK_SAMPLES], ref0[PH_CHUNK_SAMPLES], ref1[PH_CHUNK_SAMPLES];
    uint32_t a0[PH_CHUNK_SAMPLES], a1[PH_CHUNK_SAMPLES];
    fmk_state_t rs0 = {0, 0, 0}, rs1 = {0, 0, 0};
    apk_t k; apk_sel_t sel; ph_hdr_t h;
    memset(&k, 0, sizeof(k)); memset(&sel, 0, sizeof(sel));
    double ph = 0.0;
    uint32_t wr = 0, rd = 0, lane = 0;
    uint64_t idx = 0, last_sw = 0, mism = 0;
    uint32_t switches = 0, min_dwell_ok = 1, on_better = 0, judged = 0;
    uint32_t qsum[2][2] = {{0, 0}, {0, 0}}, qcnt[2] = {0, 0};
    for (uint32_t c = 0; c < chunks; c++) {
        uint32_t phase = (c / swap_chunks) & 1u;            /* 0: A clean, 1: B clean */
        double sa = phase ? 300.0 : 30.0, sb = phase ? 30.0 : 300.0;
        for (uint32_t i = 0; i < CH; i++) {               /* NTSC-like phase steps: sync -1.25, ramp -0.27..1.3 */
            uint32_t pos = (uint32_t)((idx + i) % 976u);
            double inc = pos < 72u ? -1.25 : -0.27 + 1.57 * (double)(pos - 72u) / 904.0;
            ph += inc;
            double ci = 1000.0 * cos(ph), cq = 1000.0 * sin(ph);
            int32_t ia = (int32_t)lrint(ci + sa * grand()), qa = (int32_t)lrint(cq + sa * grand());
            int32_t ib = (int32_t)lrint(ci + sb * grand()), qb = (int32_t)lrint(cq + sb * grand());
            if (ia > 2047) ia = 2047; if (ia < -2048) ia = -2048; if (qa > 2047) qa = 2047; if (qa < -2048) qa = -2048;
            if (ib > 2047) ib = 2047; if (ib < -2048) ib = -2048; if (qb > 2047) qb = 2047; if (qb < -2048) qb = -2048;
            a0[i] = pack(ia, qa); a1[i] = pack(ib, qb);
            ring[2u * wr] = a0[i]; ring[2u * wr + 1u] = a1[i];
            wr = (wr + 1u) % RING;
        }
        fmk_one_block(&rs0, a0, CH, 1u, ref0, g_lut);
        fmk_one_block(&rs1, a1, CH, 1u, ref1, g_lut);
        if (c == 0) { /* initial pick from the first block, as the hook does */
            apk_q_clear(&k);
            apk_stage(g_stg, ring + 2u * rd, APK_BLK);
            apk_quality(&k, g_stg, APK_BLK, 3u);
            lane = apk_q(k.sad[1], k.sp[1]) < apk_q(k.sad[0], k.sp[0]) ? 1u : 0u;
            sel.lane = lane; sel.last_switch = 0;
        }
        apk_record(&k, &h, out, ring, RING, rd, idx, CH, lane, lane, 3u, c, 0u, g_stg, g_lut);
        const int8_t *rf = lane ? ref1 : ref0;
        for (uint32_t i = 0; i < CH; i++) if (out[i] != rf[i]) mism++;
        qsum[phase][0] += h.q_a; qsum[phase][1] += h.q_b; qcnt[phase]++;
        uint32_t since = c % swap_chunks;
        if (since >= 150u) { judged++; if (lane == (phase ? 1u : 0u)) on_better++; }
        rd = (rd + CH) % RING; idx += CH;
        if (apk_sel_update(&sel, h.q_a, h.q_b, idx)) {
            if (switches && idx - last_sw < APK_DWELL_STEPS) min_dwell_ok = 0;
            if (idx < APK_DWELL_STEPS) min_dwell_ok = 0;
            last_sw = idx; switches++; lane = sel.lane;
        }
    }
    printf("T3 select: %u chunks, noise swaps every %u, switches %u, min dwell >= %u steps: %s, "
           "chunks on the cleaner antenna (>=150 ms after a swap) %u/%u, q clean/noisy mean %u/%u, "
           "mismatches vs per-lane fmk_one_block %llu\n",
           chunks, swap_chunks, switches, APK_DWELL_STEPS, min_dwell_ok ? "yes" : "NO", on_better, judged,
           qsum[0][0] / qcnt[0], qsum[0][1] / qcnt[0], (unsigned long long)mism);
    return mism == 0 && min_dwell_ok && switches == 3u && on_better == judged;
}

/* ---- test 4: the hook's record loop (apk_pos_init / apk_plan / apk_advance) ---- */

/* 4a: PH_FLAG_TESTVEC exactly as the hook runs it: ring = the 4096-step vector, 15360-sample records. The vector
 * sits at the start of a large poison-filled buffer, so a read past the ring gives wrong bytes, not a crash. */
static int test_tv_loop(void)
{
    const uint32_t R = 24u;
    const uint32_t gsteps = APK_TV_STEPS + R * PH_CHUNK_SAMPLES + 1024u;
    uint32_t *buf = malloc((size_t)gsteps * 8u);
    for (uint32_t i = 0; i < 2u * gsteps; i++) buf[i] = 0x07ff0800u ^ (i * 0x9e3779b9u);
    memcpy(buf, g_tv, sizeof(g_tv));
    uint8_t *bytes = malloc((size_t)R * (32u + PH_CHUNK_SAMPLES));
    uint32_t nbytes = 0, bad_off = 0, max_off = 0;
    uint64_t mism = 0, checked = 0;
    apk_t k; apk_pos_t pos;
    memset(&k, 0, sizeof(k));
    apk_pos_init(&pos, APK_TV_STEPS, 0u, 0u, 0u);
    for (uint32_t seq = 0; seq < R; seq++) {
        uint32_t gap = 0u, n = apk_plan(&pos, 0u, 0u, &gap);
        if (pos.rd_off >= APK_TV_STEPS) bad_off++;
        if (pos.rd_off > max_off) max_off = pos.rd_off;
        ph_hdr_t *h = (ph_hdr_t *)(bytes + nbytes);
        int8_t *pay = (int8_t *)(bytes + nbytes + 32u);
        apk_record(&k, h, pay, buf, APK_TV_STEPS, pos.rd_off, pos.rd_idx, n, 0u, 0u, 1u, seq, PH_HF_TESTVEC,
                   g_stg, g_lut);
        for (uint32_t i = 0; i < n; i++, checked++)
            if (pay[i] != apk_tv_expect(g_tv, pos.rd_idx + i, 0u, g_lut)) mism++;
        nbytes += 32u + n;
        apk_advance(&pos, n);
    }
    memset(&g_app, 0, sizeof(g_app));
    g_app.tv = g_tv; g_app.lut = g_lut;
    app_feed(&g_app, bytes, nbytes);
    /* apk_chunk with an offset past the ring must read the same steps as the offset modulo the ring */
    int8_t o1[600], o2[600];
    uint64_t cmism = 0;
    apk_t k1, k2;
    memset(&k1, 0, sizeof(k1)); memset(&k2, 0, sizeof(k2));
    apk_chunk(&k1, buf, APK_TV_STEPS, 100u, 600u, 0u, 0u, g_stg, o1, g_lut);
    apk_chunk(&k2, buf, APK_TV_STEPS, 3u * APK_TV_STEPS + 100u, 600u, 0u, 0u, g_stg, o2, g_lut);
    for (uint32_t i = 0; i < 600u; i++) if (o1[i] != o2[i]) cmism++;
    printf("T4a testvec loop (ring %u steps, records of %u): %u records, %llu samples, rd_off max %u, "
           "offsets outside the ring %u, mismatches vs apk_tv_expect %llu, CLI parser testvec mismatches %llu "
           "(checked %llu); apk_chunk off=3*ring+100 vs 100: %llu mismatches\n",
           APK_TV_STEPS, PH_CHUNK_SAMPLES, R, (unsigned long long)checked, max_off, bad_off,
           (unsigned long long)mism, (unsigned long long)g_app.tv_mismatch, (unsigned long long)g_app.tv_checked,
           (unsigned long long)cmism);
    free(buf); free(bytes);
    return bad_off == 0u && mism == 0u && g_app.tv_mismatch == 0u && g_app.tv_checked == checked && cmism == 0u;
}

/* 4b: live producer through the real ring sizes: random advances, short backlogs, laps (latest wins). */
static uint32_t wgen(uint64_t i)
{
    uint32_t x = (uint32_t)i * 2654435761u ^ (uint32_t)(i >> 32) * 0x85ebca6bu;
    x ^= x >> 15; x *= 0x2c1b3c6du; x ^= x >> 12; x *= 0x297a2d39u; x ^= x >> 15;
    return pack((int32_t)(x & 0xfffu) - 2048, (int32_t)((x >> 12) & 0xfffu) - 2048);
}

static int test_live_loop(uint32_t ring_bytes, const char *name)
{
    static const uint32_t adv[] = { 15360u, 15328u, 2016u, 1000u, 20000u, 15360u, 300000u, 30000u, 15360u,
                                    7000u, 992u, 61440u, 15360u, 5000u, 90000u, 15360u, 14336u, 15360u };
    const uint32_t steps = ring_bytes / 8u;
    uint32_t *ring = calloc(ring_bytes / 4u, 4u);
    int8_t *out = malloc(PH_CHUNK_SAMPLES);
    uint64_t wr = 0, mism = 0, checked = 0, samples = 0;
    uint32_t a = 0, recs = 0, gaps = 0, waits = 0, bad_off = 0, bad_n = 0, short_dec = 0, idx_gaps = 0;
    apk_t k; apk_pos_t pos; ph_hdr_t h;
    memset(&k, 0, sizeof(k));
    for (uint32_t i = 0; i < 5000u; i++, wr++) ring[2u * (wr % steps)] = wgen(wr);   /* start mid-ring */
    apk_pos_init(&pos, steps, 1u, wr, (uint32_t)(wr % steps));
    uint64_t next_expected = pos.rd_idx;
    uint32_t fresh = 1u;
    while (recs < 400u) {
        uint32_t gap = 0u;
        uint64_t backlog = (wr > pos.guard + pos.rd_idx) ? wr - pos.guard - pos.rd_idx : 0u;
        uint32_t n = apk_plan(&pos, wr, (uint32_t)(wr % steps), &gap);
        if (gap) { gaps++; apk_reset_prev(&k); fresh = 1u; }
        if (pos.rd_off != (uint32_t)(pos.rd_idx % steps)) bad_off++;
        if (n == 0u) {                                     /* producer runs on */
            waits++;
            uint32_t d = adv[a++ % (sizeof(adv) / sizeof(adv[0]))];
            for (uint32_t i = 0; i < d; i++, wr++) ring[2u * (wr % steps)] = wgen(wr);
            continue;
        }
        if (n < PH_MIN_CHUNK || n > PH_CHUNK_SAMPLES || ((n + 32u) & 1023u) == 0u) bad_n++;
        if (!gap && backlog < PH_CHUNK_SAMPLES && n == (uint32_t)backlog - 1u) short_dec++;
        if (!gap && pos.rd_idx != next_expected) idx_gaps++;
        apk_record(&k, &h, out, ring, steps, pos.rd_off, pos.rd_idx, n, 0u, 0u, 1u, recs, 0u, g_stg, g_lut);
        for (uint32_t i = (fresh ? 1u : 0u); i < n; i++, checked++) {
            uint32_t p = wgen(pos.rd_idx + i - 1u), c = wgen(pos.rd_idx + i);
            if (out[i] != fmk_angle(FMK_SMUAD(p, c), FMK_SMUSDX(p, c), g_lut)) mism++;
        }
        fresh = 0u;
        samples += n;
        apk_advance(&pos, n);
        next_expected = pos.rd_idx;
        recs++;
        /* the producer moves on while the record is sent */
        uint32_t d = adv[a++ % (sizeof(adv) / sizeof(adv[0]))];
        for (uint32_t i = 0; i < d; i++, wr++) ring[2u * (wr % steps)] = wgen(wr);
    }
    printf("T4b live loop %s (%u steps, backlog_max %u): %u records, %llu samples, %u latest-wins jumps, "
           "%u waits, %u short-packet trims, offset != index mod ring %u, bad sizes %u, index gaps without "
           "GAP %u, mismatches %llu of %llu checked\n", name, steps, pos.backlog_max, recs,
           (unsigned long long)samples, gaps, waits, short_dec, bad_off, bad_n, idx_gaps,
           (unsigned long long)mism, (unsigned long long)checked);
    free(ring); free(out);
    return mism == 0u && bad_off == 0u && bad_n == 0u && idx_gaps == 0u && gaps > 0u && short_dec > 0u &&
           checked > 0u;
}

/* ---- test 5: the hook's whole loop, apk_run(), against a simulated producer, clock and USB ----
 * Time moves only through the io calls: sleep1 = 1 tick, each write = write_cyc cycles (kernel + USB cost).
 * The producer writes hist[] at `rate` steps per tick and posts into the ring `lead` steps behind the pointer it
 * reports. The command task is modelled as: a stop request becomes visible only after the stream slept. */
#define SIM_H (1u << 20)
static uint32_t g_h0[SIM_H], g_h1[SIM_H];
static uint8_t g_bufs[65536];

typedef struct {
    uint64_t cyc, prod, posted, start_abs;
    uint32_t cpt, rate, steps, lead, stall_tick, bad_tick, fm, first;
    uint32_t *ring;
    apk_trk_t trk;
    uint32_t write_max, write_cyc, fail_from_rec, stop_after_rec, stop_mid_rec, stop_req, stop_flag, req_recs;
    uint8_t rb[65536 + 4096];
    uint32_t rl;
    uint8_t *wire; uint32_t wire_len, wire_cap;
    /* checks */
    uint32_t recs, bad_struct, idx_err, q_wrong, foreign_wrong, foreign, inl_flags, tv_mode, qcheck, word, pair;
    uint64_t exp_idx, mism, checked, last_sw_idx, dwell;
    uint32_t switches, dwell_bad, judged, on_better, end_found, end_status;
    ap_ph_end_t end;
    double ph;
} sim_t;

static uint32_t sim_tick(void *c) { sim_t *s = c; return (uint32_t)(s->cyc / s->cpt); }
static uint32_t sim_cycles(void *c) { return (uint32_t)((sim_t *)c)->cyc; }
static uint32_t sim_stop(void *c) { return ((sim_t *)c)->stop_flag; }
static void sim_sleep(void *c) { sim_t *s = c; s->cyc += s->cpt; if (s->stop_req) s->stop_flag = 1u; }

static void sim_gen(sim_t *s, uint64_t i, uint32_t *w0, uint32_t *w1)
{
    if (!s->fm) { *w0 = wgen(i); *w1 = wgen(i ^ 0x5555555555ull); return; }
    uint32_t pos = (uint32_t)(i % 976u);                          /* as test 3; noise swaps every 300 ms */
    s->ph += pos < 72u ? -1.25 : -0.27 + 1.57 * (double)(pos - 72u) / 904.0;
    uint32_t phase = (uint32_t)((i / 4608000u) & 1u);
    double sa = phase ? 300.0 : 30.0, sb = phase ? 30.0 : 300.0, ci = 1000.0 * cos(s->ph), cq = 1000.0 * sin(s->ph);
    int32_t v[4] = { (int32_t)lrint(ci + sa * grand()), (int32_t)lrint(cq + sa * grand()),
                     (int32_t)lrint(ci + sb * grand()), (int32_t)lrint(cq + sb * grand()) };
    for (int j = 0; j < 4; j++) { if (v[j] > 2047) v[j] = 2047; if (v[j] < -2048) v[j] = -2048; }
    *w0 = pack(v[0], v[1]); *w1 = pack(v[2], v[3]);
}

static void sim_produce(sim_t *s)
{
    uint64_t c = s->cyc;
    if (s->stall_tick && c > (uint64_t)s->stall_tick * s->cpt) c = (uint64_t)s->stall_tick * s->cpt;
    uint64_t target = 5000u + c * s->rate / s->cpt;
    for (; s->prod < target; s->prod++) sim_gen(s, s->prod, &g_h0[s->prod & (SIM_H - 1u)], &g_h1[s->prod & (SIM_H - 1u)]);
    uint64_t pt = target > s->lead ? target - s->lead : 0u;
    if (pt > s->posted + s->steps) s->posted = pt - s->steps;
    for (; s->posted < pt; s->posted++) {
        uint32_t o = (uint32_t)(s->posted % s->steps);
        s->ring[2u * o] = g_h0[s->posted & (SIM_H - 1u)]; s->ring[2u * o + 1u] = g_h1[s->posted & (SIM_H - 1u)];
    }
}

static int sim_track(void *c, uint64_t *wi, uint32_t *wo)
{
    sim_t *s = c;
    sim_produce(s);
    uint32_t t = sim_tick(s);
    if (s->bad_tick && t >= s->bad_tick) return -1;
    apk_trk_update(&s->trk, (uint32_t)(s->prod % s->steps), (uint32_t)s->cyc, t);
    *wi = s->trk.wr_idx; *wo = s->trk.last_off;
    if (!s->first) { s->first = 1u; s->start_abs = s->trk.wr_idx; }
    return 0;
}

static void sim_check(sim_t *s, const uint8_t *r)
{
    const ph_hdr_t *h = (const ph_hdr_t *)(const void *)r;
    const int8_t *pay = (const int8_t *)(r + 32u);
    uint32_t n = h->n, gap = (h->flags & PH_HF_GAP) ? 1u : 0u;
    if (h->magic != PH_MAGIC || h->seq != s->recs || n == 0u || n > PH_CHUNK_SAMPLES) s->bad_struct++;
    if (s->recs && (gap ? h->sample_index <= s->exp_idx : h->sample_index != s->exp_idx)) s->idx_err++;
    s->exp_idx = h->sample_index + n;
    if (h->flags & AP_PH_HF_INLINE) s->inl_flags++;
    if (s->qcheck && !(h->q_a == 0xffffu && h->q_b != 0xffffu)) s->q_wrong++;
    if (h->flags & PH_HF_TESTVEC) {
        for (uint32_t i = 0; i < n; i++, s->checked++)
            if (pay[i] != apk_tv_expect(g_tv, h->sample_index + i, s->tv_mode, g_lut)) s->mism++;
        return;
    }
    uint64_t abs = s->start_abs + h->sample_index;
    uint32_t want_f = (s->steps == AP_RING_OLD_LEN / 8u) &&
                      apk_overlap((uint32_t)(abs % s->steps), n, s->steps, APK_OLD_FOREIGN_LO, APK_OLD_FOREIGN_HI);
    if (want_f != ((h->flags & AP_PH_HF_FOREIGN) ? 1u : 0u)) s->foreign_wrong++;
    s->foreign += want_f;
    if (h->flags & PH_HF_LANE_SWITCH) {
        if (s->switches && h->sample_index - s->last_sw_idx < s->dwell) s->dwell_bad++;
        if (!s->switches && h->sample_index < s->dwell) s->dwell_bad++;
        s->switches++; s->last_sw_idx = h->sample_index;
    }
    if (s->fm && (abs % 4608000u) >= 2304000u) { s->judged++; if (h->lane == ((abs / 4608000u) & 1u)) s->on_better++; }
    if (h->flags & PH_HF_OVERRUN) return;
    const uint32_t *hw = (s->pair ? h->lane == 1u : s->word != 0u) ? g_h1 : g_h0;
    for (uint32_t i = (s->recs == 0u || gap) ? 1u : 0u; i < n; i++) {
        uint64_t x = abs + i;
        if (x + SIM_H <= s->prod + 1u) continue;                    /* no longer in hist */
        uint32_t p = hw[(x - 1u) & (SIM_H - 1u)], q = hw[x & (SIM_H - 1u)];
        s->checked++;
        if (pay[i] != fmk_angle(FMK_SMUAD(p, q), FMK_SMUSDX(p, q), g_lut)) s->mism++;
    }
}

static void sim_take(sim_t *s, const uint8_t *src, uint32_t n)
{
    if (s->wire && s->wire_len + n <= s->wire_cap) { memcpy(s->wire + s->wire_len, src, n); s->wire_len += n; }
    if (s->rl + n > sizeof(s->rb)) { s->bad_struct++; s->rl = 0u; return; }
    memcpy(s->rb + s->rl, src, n); s->rl += n;
    while (s->rl >= 16u) {
        uint32_t m = app_rd32(s->rb), used;
        if (m == AP_PH_ODJI_MAGIC) {
            uint32_t ln = app_rd32(s->rb + 12u);
            if (s->rl < 16u + ln) return;
            s->end_found++; s->end_status = app_rd32(s->rb + 8u);
            memcpy(&s->end, s->rb + 16u, ln < sizeof(s->end) ? ln : sizeof(s->end));
            used = 16u + ln;
        } else if (m != PH_MAGIC) {
            s->bad_struct++; used = 1u;
        } else {
            if (s->rl < 32u) return;
            uint32_t pn = app_rd32(s->rb + 16u);
            if (pn > PH_CHUNK_SAMPLES) { s->bad_struct++; used = 1u; }
            else { if (s->rl < 32u + pn) return; sim_check(s, s->rb); s->recs++; used = 32u + pn; }
        }
        memmove(s->rb, s->rb + used, s->rl - used); s->rl -= used;
    }
}

static int sim_write(void *c, const uint8_t *src, uint32_t len)
{
    sim_t *s = c;
    if ((s->fail_from_rec && s->recs >= s->fail_from_rec) || s->recs >= 5000u) return -1;   /* 5000: safety cut */
    uint32_t n = len < s->write_max ? len : s->write_max;
    s->cyc += s->write_cyc;
    sim_take(s, src, n);
    if (s->stop_mid_rec && !s->stop_flag && s->recs + 1u >= s->stop_mid_rec && s->rl > 0u) {
        s->stop_flag = 1u; s->req_recs = s->recs;                  /* record req_recs is half on the wire */
    }
    if (s->stop_after_rec && s->recs >= s->stop_after_rec && !s->stop_req) { s->stop_req = 1u; s->req_recs = s->recs; }
    return (int)n;
}

static void sim_init(sim_t *s, uint32_t ring_bytes, uint32_t fm)
{
    static uint32_t ring[AP_RING_OLD_LEN / 4u];
    memset(s, 0, sizeof(*s));
    s->cpt = 400000u; s->rate = 15360u; s->steps = ring_bytes / 8u; s->ring = ring; s->fm = fm;
    s->write_max = 1u << 20; s->write_cyc = 120000u;                /* 0.3 tick per record: faster than real time */
    memset(ring, 0, sizeof(ring));
    g_rng = 12345u;
    sim_produce(s);
    apk_trk_start(&s->trk, s->steps, (uint32_t)(s->prod % s->steps), 0u, 0u, 15360u);
    s->trk.cps256 = s->cpt * 256u / s->rate;
}

static ap_ph_end_t sim_run(sim_t *s, uint32_t chunks, uint32_t ant, uint32_t flags, uint32_t inl)
{
    static apk_t k; static apk_sel_t sel;
    ap_ph_end_t e;
    apk_cfg_t cf;
    memset(&k, 0, sizeof(k)); memset(&sel, 0, sizeof(sel)); memset(&e, 0, sizeof(e));
    apk_io_t io = { s, sim_track, sim_write, sim_sleep, sim_tick, sim_cycles, sim_stop };
    apk_cfg_init(&cf, chunks, ant, flags, 15360u, inl);
    s->dwell = cf.dwell; s->word = cf.word; s->tv_mode = cf.mode; s->pair = cf.pair;
    if (cf.live) apk_run(&cf, &io, &e, &k, &sel, s->ring, s->steps, g_bufs, g_stg, g_lut);
    else apk_run(&cf, &io, &e, &k, &sel, g_tv, APK_TV_STEPS, g_bufs, g_stg, g_lut);
    apk_send_end(&io, &e, cf.live, 0u);
    return e;
}

static const char *okf(int ok) { return ok ? "ok" : "FAIL"; }

static int test_driver(void)
{
    static sim_t S;
    sim_t *s = &S;
    ap_ph_end_t e;
    int all = 1, ok;
    /* a: kernel slower than real time (1.5 ticks per record), endless; stop asked after 300 records */
    sim_init(s, AP_RING_G2_LEN, 0u); s->write_cyc = 600000u; s->stop_after_rec = 300u;
    e = sim_run(s, 0u, 0x04u, 0u, 0u);
    ok = e.reason == AP_PH_END_STOP && s->recs - s->req_recs <= APK_YIELD_RECS && e.max_run_recs <= APK_YIELD_RECS &&
         e.max_run_ticks <= APK_YIELD_TICKS + 2u && e.gaps > 0u && s->mism == 0u && s->bad_struct == 0u &&
         s->idx_err == 0u && s->rl == 0u && s->end_found == 1u && s->end.records == s->recs;
    printf("T5a work bound (1.5 ticks/record, endless): reason %u, records %u, stop asked at %u, records after it %u, "
           "max records between sleeps %u, max ticks %u, forced yields %u, gaps %u, mismatches %llu of %llu, "
           "bad bytes %u, trailer %u -> %s\n", e.reason, s->recs, s->req_recs, s->recs - s->req_recs, e.max_run_recs,
           e.max_run_ticks, e.yields, e.gaps, (unsigned long long)s->mism, (unsigned long long)s->checked,
           s->bad_struct, s->end_found, okf(ok));
    all &= ok;
    /* b: stop visible while a record (the first multi-write one from record 20 on) is half written (4 KiB writes) */
    sim_init(s, AP_RING_G2_LEN, 0u); s->write_max = 4096u; s->write_cyc = 40000u; s->stop_mid_rec = 21u;
    e = sim_run(s, 0u, 0x04u, 0u, 0u);
    ok = e.reason == AP_PH_END_STOP && s->stop_flag && s->recs == s->req_recs + 1u && s->rl == 0u &&
         s->bad_struct == 0u && s->end_found == 1u && s->end.reason == AP_PH_END_STOP && s->mism == 0u;
    printf("T5b stop inside a record: reason %u, stop seen while record %u was half sent, whole records on the wire "
           "%u (expect %u), bytes left over %u, bad bytes %u, trailer %u reason %u -> %s\n", e.reason, s->req_recs,
           s->recs, s->req_recs + 1u, s->rl, s->bad_struct, s->end_found, s->end.reason, okf(ok));
    all &= ok;
    /* c: producer stops at tick 50 */
    sim_init(s, AP_RING_G2_LEN, 0u); s->stall_tick = 50u;
    e = sim_run(s, 0u, 0x04u, 0u, 0u);
    uint32_t tend = sim_tick(s);
    ok = e.reason == AP_PH_END_STALL && tend >= 50u + APK_STALL_TICKS && tend <= 50u + APK_STALL_TICKS + 5u &&
         s->end_found == 1u && s->mism == 0u;
    printf("T5c stalled producer (stops at tick 50): reason %u, ended at tick %u, records %u, sleeps %u, trailer %u "
           "-> %s\n", e.reason, tend, s->recs, e.sleeps, s->end_found, okf(ok));
    all &= ok;
    /* d: write pointer outside the ring from tick 40 */
    sim_init(s, AP_RING_G2_LEN, 0u); s->bad_tick = 40u;
    e = sim_run(s, 0u, 0x04u, 0u, 0u);
    tend = sim_tick(s);
    ok = e.reason == AP_PH_END_TRACK && tend >= 40u + APK_STALL_TICKS - 2u && tend <= 40u + APK_STALL_TICKS + 5u &&
         s->end_found == 1u;
    printf("T5d pointer outside the ring from tick 40: reason %u, ended at tick %u, trailer %u -> %s\n", e.reason,
           tend, s->end_found, okf(ok));
    all &= ok;
    /* e: host gone after 30 records */
    sim_init(s, AP_RING_G2_LEN, 0u); s->fail_from_rec = 30u;
    e = sim_run(s, 0u, 0x04u, 0u, 0u);
    ok = e.reason == AP_PH_END_SEND && s->recs == 30u && e.send_retries >= APK_SEND_FAILS &&
         e.send_retries <= 2u * APK_SEND_FAILS + 2u && s->end_found == 0u;
    printf("T5e dead pipe after 30 records: reason %u, records %u, failed writes %u, ticks %u -> %s\n", e.reason,
           s->recs, e.send_retries, sim_tick(s), okf(ok));
    all &= ok;
    /* f: the lead's first hardware step, `phstream 64 0x0c 0x2`, worker and inline, through the CLI parser */
    for (uint32_t inl = 0u; inl < 2u; inl++) {
        sim_init(s, AP_RING_G2_LEN, 0u);
        s->wire_cap = 64u * 15392u + 4096u; s->wire = malloc(s->wire_cap);
        e = sim_run(s, 64u, 0x0cu, PH_FLAG_TESTVEC, inl);
        memset(&g_app, 0, sizeof(g_app));
        g_app.tv = g_tv; g_app.lut = g_lut;
        app_feed(&g_app, s->wire, s->wire_len);
        ok = e.reason == AP_PH_END_DONE && s->recs == 64u && s->mism == 0u && s->checked == 64u * 15360u &&
             g_app.records == 64u && g_app.tv_mismatch == 0u && g_app.tv_checked == 64u * 15360u &&
             g_app.end_found == 1u && g_app.end_status == 0u && g_app.end.reason == AP_PH_END_DONE &&
             g_app.end.mode == 0u && g_app.end.records == 64u && g_app.f_inline == (inl ? 64u : 0u) &&
             s->inl_flags == (inl ? 64u : 0u);
        printf("T5f testvec 64 records (%s): reason %u, records %u, payload %llu checked, mismatches %llu; CLI parser: "
               "records %llu, testvec mismatches %llu of %llu, trailer %u status 0x%x reason %u records %u, inline-flagged "
               "%u -> %s\n", inl ? "inline" : "worker", e.reason, s->recs, (unsigned long long)s->checked,
               (unsigned long long)s->mism, (unsigned long long)g_app.records, (unsigned long long)g_app.tv_mismatch,
               (unsigned long long)g_app.tv_checked, g_app.end_found, g_app.end_status, g_app.end.reason,
               g_app.end.records, g_app.f_inline, okf(ok));
        free(s->wire); s->wire = NULL;
        all &= ok;
    }
    /* g: old ring, pointer 32 steps ahead of the posted data: foreign-window flag and the read guard */
    sim_init(s, AP_RING_OLD_LEN, 0u); s->lead = 32u;
    e = sim_run(s, 400u, 0x04u, 0u, 0u);
    int okg_f = s->foreign > 0u && s->foreign_wrong == 0u && e.foreign == s->foreign;
    int okg_g = s->mism == 0u && s->checked > 0u;
    ok = e.reason == AP_PH_END_DONE && s->recs == 400u && okg_f && okg_g && s->idx_err == 0u;
    printf("T5g old ring, pointer 32 steps ahead: records %u, foreign-window records %u, wrong foreign flags %u "
           "[foreign %s], mismatches %llu of %llu [guard %s] -> %s\n", s->recs, s->foreign, s->foreign_wrong,
           okf(okg_f), (unsigned long long)s->mism, (unsigned long long)s->checked, okf(okg_g), okf(ok));
    all &= ok;
    /* h: single antenna B (0x08): its q goes to q_b */
    sim_init(s, AP_RING_G2_LEN, 0u); s->qcheck = 1u;
    e = sim_run(s, 50u, 0x08u, 0u, 0u);
    ok = e.reason == AP_PH_END_DONE && s->recs == 50u && s->q_wrong == 0u && s->mism == 0u;
    printf("T5h single antenna B: records %u, q in the wrong field %u, mismatches %llu -> %s\n", s->recs, s->q_wrong,
           (unsigned long long)s->mism, okf(ok));
    all &= ok;
    /* i: SELECT through apk_run (first-block pick, hysteresis, lane hand-off) on FM whose noise swaps every 300 ms */
    sim_init(s, AP_RING_G2_LEN, 1u);
    e = sim_run(s, 1200u, 0x0cu, PH_FLAG_SELECT, 0u);
    ok = e.reason == AP_PH_END_DONE && s->switches >= 2u && s->switches == e.switches && s->dwell_bad == 0u &&
         s->mism == 0u && s->checked > 0u && s->on_better * 100u >= s->judged * 95u && s->idx_err == 0u;
    printf("T5i select through the driver: records %u, switches %u, dwell violations %u, on the cleaner antenna "
           "%u/%u, mismatches vs per-lane reference %llu of %llu -> %s\n", s->recs, s->switches, s->dwell_bad,
           s->on_better, s->judged, (unsigned long long)s->mism, (unsigned long long)s->checked, okf(ok));
    all &= ok;
    /* j: lap estimate after a 1200-tick block; bw kept at 3 (7680 steps/tick) while the nominal rate says 15360 */
    {
        apk_trk_t t;
        const uint32_t steps = AP_RING_G2_LEN / 8u, cpt = 400000u, rate = 7680u;
        apk_trk_start(&t, steps, 0u, 0u, 0u, 15360u);
        t.cps256 = cpt * 256u / rate;
        uint64_t truth = 0u, err_max = 0u;
        uint32_t tick = 0u;
        for (uint32_t i = 0; i < 300u; i++) {
            uint32_t dtk = (i == 150u) ? 1200u : 1u;
            tick += dtk; truth += (uint64_t)dtk * rate;
            apk_trk_update(&t, (uint32_t)(truth % steps), (uint32_t)((uint64_t)tick * cpt), tick);
            uint64_t err = t.wr_idx > truth ? t.wr_idx - truth : truth - t.wr_idx;
            if (err > err_max) err_max = err;
        }
        ok = err_max == 0u;
        printf("T5j lap estimate (1200-tick block, true 7680/tick, nominal 15360/tick): max index error %llu steps, "
               "estimates %u -> %s\n", (unsigned long long)err_max, t.lap_est, okf(ok));
        all &= ok;
    }
    /* k: argument rules */
    {
        uint32_t bw_acc = 0u, inl_ok;
        for (uint32_t b = 0; b < 16u; b++) if (apk_bw_ok(b)) bw_acc |= 1u << b;
        inl_ok = !apk_inline_ok(0u) && apk_inline_ok(1u) && apk_inline_ok(AP_PH_INLINE_MAX) &&
                 !apk_inline_ok(AP_PH_INLINE_MAX + 1u);
        apk_cfg_t c3;
        apk_cfg_init(&c3, 0u, 0x0cu, PH_FLAG_SELECT, apk_rate_khz(3u), 0u);
        ok = bw_acc == 0x19u && inl_ok && c3.dwell == 768000u;
        printf("T5k arguments: bw codes accepted 0x%04x (expect 0x0019 = {0,3,4}), inline chunk rule %s, dwell at "
               "bw 3 %u steps (100 ms) -> %s\n", bw_acc, okf(inl_ok), c3.dwell, okf(ok));
        all &= ok;
    }
    return all;
}

int main(void)
{
    fmk_lut_build(g_lut, APK_FULL_SCALE);
    apk_tv_gen(g_tv, APK_TV_STEPS);
    int ok1 = test_bitexact();
    int ok3 = test_select();
    int ok4 = test_tv_loop();
    ok4 = test_live_loop(AP_RING_OLD_LEN, "old ring") && ok4;
    ok4 = test_live_loop(AP_RING_G2_LEN, "G2 ring") && ok4;
    int ok5 = test_driver();
    int ok = ok1 && ok3 && ok4 && ok5;
    printf("RESULT %s (bitexact+parser %s, select %s, record loop %s, driver %s)\n", ok ? "PASS" : "FAIL",
           ok1 ? "ok" : "FAIL", ok3 ? "ok" : "FAIL", ok4 ? "ok" : "FAIL", ok5 ? "ok" : "FAIL");
    return ok ? 0 : 1;
}
