/*
 * stream_ph.h -- wire format of the continuous phase stream from the Sparrow2 AP (Cortex-M7) to the E3T (A55).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link. Contract shared by s2_ap_hook.c (producer), s2_usb3_ctl.c / s2_sdr_daemon.c
 * (consumers) and the host replay tools. Do not change field order or sizes without bumping PH_MAGIC.
 *
 * Why: snapshots cost ~110 ms before the first pixel. Every low-latency system in docs/latency/PRIOR-ART.md
 * streams instead, in chunks of about one ring subframe (1 ms), so the A55 can draw a line ~1 ms after it was on air.
 *
 * Command (USB bulk OUT, same 32-byte command block as the other CMD_* of s2_ap_hook.c):
 *   CMD_IQ_STREAM_PH  a0 = chunks to send (0 = until the host sends any other command or closes the pipe)
 *                     a1 = ant_mask: 0x4 antenna A, 0x8 antenna B, 0xc both (pair layout [Ia,Qa,Ib,Qb] per step)
 *                     a2 = bw: 0 keep, 3 = 7.68 MS/s, 4 = 15.36 MS/s
 *                     a3 = flags (PH_FLAG_*)
 * Reply: an endless sequence of [ph_hdr_t][int8 payload[n]] records, each record sent with one DEV_WRITE where
 * possible. No other framing.
 *
 * Payload: one signed byte per ring step = FM phase increment arg(z[k] * conj(z[k-1])) quantised so that
 * codes_per_pi codes == pi rad (127 today, the fm_s8_ap.h / FM-S8 contract; fm_mrc_lut.h produces it).
 * payload[0] belongs to ring step sample_index. Consecutive records normally satisfy
 *   next.sample_index == this.sample_index + this.n
 * Any other value is a gap (the producer lost ring data); the consumer must keep its line counter running across
 * it using the index jump, never by counting bytes.
 */
#ifndef STREAM_PH_H
#define STREAM_PH_H

#include <stdint.h>

#define CMD_IQ_STREAM_PH   16u
#define CMD_AP_BENCH       17u   /* G1 micro-benchmarks, see demod/stream/README.md; reply = one ap_bench_t */

#define PH_FLAG_SELECT     0x1u  /* ant_mask 0xc: send ONE antenna per chunk, picked by quality with hysteresis */
#define PH_FLAG_TESTVEC    0x2u  /* run the kernel on a fixed synthetic I/Q vector in RAM, not the ring (bit-exact check) */
#define PH_FLAG_MRC        0x4u  /* ant_mask 0xc: conjugate-product sum of both antennas. EXPERIMENT ONLY, off by default
                                    (power-weighted combining, see the patent note in THIRD_PARTY.md) */

#define PH_MAGIC           0x31534850u   /* "PHS1" little-endian */
#define PH_CHUNK_SAMPLES   15360u        /* one 1 ms subframe at 15.36 MS/s; the producer may send smaller chunks */
#define PH_CODES_PER_PI    127u

/* ph_hdr_t.flags */
#define PH_HF_GAP          0x01u  /* sample_index jumped: data before this chunk was lost */
#define PH_HF_OVERRUN      0x02u  /* the DMA producer overtook the reader inside this chunk (payload partly stale) */
#define PH_HF_LANE_SWITCH  0x04u  /* lane differs from the previous chunk (reset per-line level history) */
#define PH_HF_TESTVEC      0x08u  /* payload computed from the RAM test vector */

typedef struct __attribute__((packed)) {
    uint32_t magic;          /* PH_MAGIC */
    uint32_t seq;            /* record counter from 0, +1 per record */
    uint64_t sample_index;   /* ring-step index of payload[0], counted from stream start at the RXDFE rate */
    uint32_t n;              /* payload bytes that follow (<= 65536 - 32) */
    uint8_t  lane;           /* 0 = antenna A, 1 = antenna B, 2 = MRC */
    uint8_t  flags;          /* PH_HF_* */
    uint16_t codes_per_pi;   /* PH_CODES_PER_PI */
    uint32_t m7_cycles;      /* DWT cycles spent producing this record (ring read + kernel + pack), USB excluded */
    uint16_t q_a, q_b;       /* per-chunk noise of antenna A / B (lower is cleaner, 0xffff = not measured) */
} ph_hdr_t;

typedef char ph_hdr_size_check[(sizeof(ph_hdr_t) == 32u) ? 1 : -1];

#endif
