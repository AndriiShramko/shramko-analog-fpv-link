/*
 * daemon_mkph.c -- host tool (lane D): a recorded Sparrow2 ring dump (.iq) -> a .ph stream file of real ph_hdr_t
 * records, payload computed with fm_mrc_lut.h fmk_one_block() as the M7 will. For lane D's replay tests only;
 * lane A's stream/iq2ph.c is the reference converter.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link (lane D, 2026-12-08).
 *
 * usage: daemon_mkph in.iq out.ph [pair=0|1] [lane=0|1] [chunk=15360] [st_off=0] [gap=REC:SAMPLES]... [sw=REC]...
 *   pair=1: [Ia,Qa,Ib,Qb] capture (mask 0x0c), lane picks the antenna; pair=0: [I,Q,0,0] single antenna.
 *   gap=REC:S drops S samples before record REC (PH_HF_GAP); sw=REC marks PH_HF_LANE_SWITCH on record REC.
 * Build: zig cc -target x86_64-windows-gnu -O2 -I. -Istream stream/daemon_mkph.c cvbs_snap.c -o daemon_mkph.exe
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "cvbs_snap.h"
#include "stream_ph.h"
#include "fm_mrc_lut.h"

static uint8_t g_buf[0x200000], g_rot[0x200000];
static int8_t g_lut[FMK_LUT_SIZE];
static int8_t g_out[65536];

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: %s in.iq out.ph [pair=0|1] [lane=0|1] [chunk=N] [st_off=N] [gap=R:S] [sw=R]\n", argv[0]); return 1; }
    uint32_t pair = 0, lane = 0, chunk = PH_CHUNK_SAMPLES, st_off = 0;
    uint32_t gap_rec[16], gap_s[16], ngap = 0, sw_rec[16], nsw = 0;
    for (int a = 3; a < argc; a++) {
        const char *s = argv[a];
        if (!strncmp(s, "pair=", 5)) pair = (uint32_t)atoi(s + 5);
        else if (!strncmp(s, "lane=", 5)) lane = (uint32_t)atoi(s + 5);
        else if (!strncmp(s, "chunk=", 6)) chunk = (uint32_t)atoi(s + 6);
        else if (!strncmp(s, "st_off=", 7)) st_off = (uint32_t)strtoul(s + 7, 0, 0) & ~7u;
        else if (!strncmp(s, "gap=", 4) && ngap < 16) { gap_rec[ngap] = (uint32_t)atoi(s + 4); gap_s[ngap++] = (uint32_t)atoi(strchr(s, ':') + 1); }
        else if (!strncmp(s, "sw=", 3) && nsw < 16) sw_rec[nsw++] = (uint32_t)atoi(s + 3);
    }
    if (chunk == 0 || chunk > 65536u - 32u) { fprintf(stderr, "bad chunk\n"); return 1; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    uint32_t nb = (uint32_t)fread(g_buf, 1, sizeof(g_buf), f);
    fclose(f);
    memcpy(g_rot, g_buf + st_off, nb - st_off);
    memcpy(g_rot + (nb - st_off), g_buf, st_off);
    uint32_t start = 0;
    uint32_t len = cvbs_snap_find_run(g_rot, nb, st_off, (int)pair, 0x28000u, 0xA0000u, &start);
    uint32_t steps = len / 8u;
    const uint32_t *w = (const uint32_t *)(g_rot + start);   /* 2 words per step: [I|Q<<16, word 1] */
    fmk_lut_build(g_lut, 32768);
    fmk_state_t st = { 0, 0, 0 };
    FILE *o = fopen(argv[2], "wb");
    if (!o) { perror(argv[2]); return 1; }
    uint64_t si = 0; uint32_t seq = 0, rec = 0, lane_now = lane;
    for (uint32_t k = 0; k < steps; ) {
        uint32_t n = steps - k < chunk ? steps - k : chunk;
        ph_hdr_t h; memset(&h, 0, sizeof(h));
        uint8_t fl = 0;
        for (uint32_t g = 0; g < ngap; g++) if (gap_rec[g] == rec) {
            uint32_t s = gap_s[g] < steps - k ? gap_s[g] : steps - k;
            k += s; si += s; fl |= PH_HF_GAP; st.have_prev = 0;
            n = steps - k < chunk ? steps - k : chunk;
        }
        for (uint32_t g = 0; g < nsw; g++) if (sw_rec[g] == rec) { fl |= PH_HF_LANE_SWITCH; lane_now ^= 1u; }
        if (n == 0) break;
        fmk_one_block(&st, w + 2u * k + (pair ? lane : 0u), n, 2u, g_out, g_lut);
        h.magic = PH_MAGIC; h.seq = seq++; h.sample_index = si; h.n = n; h.lane = (uint8_t)lane_now; h.flags = fl;
        h.codes_per_pi = PH_CODES_PER_PI; h.m7_cycles = 0; h.q_a = 0xffffu; h.q_b = 0xffffu;
        fwrite(&h, sizeof(h), 1, o);
        fwrite(g_out, 1, n, o);
        k += n; si += n; rec++;
    }
    fclose(o);
    printf("%s: run start %u len %u B = %u steps (%.2f ms) -> %u records, last index %llu, %s lane %u\n", argv[1],
           start, len, steps, steps / 15360.0, rec, (unsigned long long)si, pair ? "pair" : "single", lane);
    return 0;
}
