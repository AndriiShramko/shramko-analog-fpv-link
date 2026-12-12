/* iq1_to_ph.c -- host tool (colour port, 2026-12-12): a single-antenna [I,Q] int16 recording (demod/data/s8_*.iq, 4 bytes
 * per sample, no ring layout) -> a 15.36 MS/s .ph stream, no pair average. Payload = fm_mrc_lut.h fmk_one_block(), the
 * call stream/daemon_mkph.c makes, with stride 1 word per sample. daemon_mkph itself expects a ring dump ([I,Q,0,0],
 * 8 bytes per step, foreign window 0x28000..0xA0000 cut out), so on these files it finds no run.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * usage: iq1_to_ph in.iq out.ph [chunk=15360]
 * Build: zig cc -target x86_64-windows-gnu -O2 -Istream research/colour-live-2026-12-12/iq1_to_ph.c -o iq1_to_ph.exe
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "stream_ph.h"
#include "fm_mrc_lut.h"

static uint32_t g_w[0x100000];
static int8_t g_lut[FMK_LUT_SIZE];
static int8_t g_out[65536];

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: %s in.iq out.ph [chunk=N]\n", argv[0]); return 1; }
    uint32_t chunk = PH_CHUNK_SAMPLES;
    if (argc > 3 && !strncmp(argv[3], "chunk=", 6)) chunk = (uint32_t)atoi(argv[3] + 6);
    if (chunk == 0 || chunk > 65536u - 32u) { fprintf(stderr, "bad chunk\n"); return 1; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    uint32_t steps = (uint32_t)fread(g_w, 4, sizeof(g_w) / 4, f);   /* little-endian: word = I | Q << 16 */
    fclose(f);
    fmk_lut_build(g_lut, 32768);
    fmk_state_t st = { 0, 0, 0 };
    FILE *o = fopen(argv[2], "wb");
    if (!o) { perror(argv[2]); return 1; }
    uint64_t si = 0; uint32_t seq = 0, rec = 0;
    for (uint32_t k = 0; k < steps; ) {
        uint32_t n = steps - k < chunk ? steps - k : chunk;
        ph_hdr_t h; memset(&h, 0, sizeof(h));
        fmk_one_block(&st, g_w + k, n, 1u, g_out, g_lut);
        h.magic = PH_MAGIC; h.seq = seq++; h.sample_index = si; h.n = n; h.lane = 0; h.flags = 0;
        h.codes_per_pi = PH_CODES_PER_PI; h.m7_cycles = 0; h.q_a = 0xffffu; h.q_b = 0xffffu;
        fwrite(&h, sizeof(h), 1, o);
        fwrite(g_out, 1, n, o);
        k += n; si += n; rec++;
    }
    fclose(o);
    printf("%s: %u samples (%.2f ms at 15.36 MS/s) -> %u records, last index %llu, single, no pair average\n", argv[1],
           steps, steps / 15360.0, rec, (unsigned long long)si);
    return 0;
}
