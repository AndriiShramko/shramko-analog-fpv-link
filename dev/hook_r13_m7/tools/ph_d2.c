/*
 * ph_d2.c -- host tool for the colour check of the M7 ABS8-D2 opt-ins (dev/hook_r13_m7, no device): makes the
 * 7.68 MS/s D2 .ph stream that colour-live's decoder (daemon_c1, colour_gate --d2) reads, from
 *   (a) a 15.36 MS/s .ph (gen_bars_ph --full): the D2 rule applied to the int8 phase steps, or
 *   (b) the raw D2 bytes of the hook kernel (test_m7_d2x run, recordings in demod/data): wrapped into records.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 *
 *   ph_d2 in_full.ph out.ph pair|pairr|hb [dup]
 *                                           (a) pair  = (d0 + d1) >> 1, the shipped hook rule (abs8f_d2_block)
 *                                               pairr = (d0 + d1) / 2 rounded half away, gen_bars_ph's own D2 rule
 *                                                       (byte check: equals gen_bars_ph without --full)
 *                                               hb    = the ABS8_D2_HB half-band, transposed integer form of
 *                                                       abs8f_d2x_block (abs8_hb_out from the dev header)
 *                                           A record with PH_HF_GAP restarts the HB history, as apk_reset_prev does.
 *   ph_d2 wrap in_d2.bin out.ph [dup]       (b) records of 7680 D2 bytes, flags ABS8 | D2, codes_per_pi 128, sample
 *                                               index in 15.36 MS/s steps (as apk_record_x writes them)
 *   dup: write each D2 output y twice, as a 15.36 MS/s record (no D2 flag). colour-live/tools/colour_gate --d2 makes
 *   D2 itself with (d0 + d1) >> 1 from a 15.36 MS/s .ph, so (y, y) gives back exactly y: this feeds any D2 rule
 *   through the unchanged colour_gate (check: pair dup gives the same rows as the original .ph).
 * Build: gcc -O2 -I dev/hook_r13_m7/stream -I release/v0.3.1/source/hook_r13/stream -DABS8_D2_HB=1 ph_d2.c
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "ap_abs8_kernel.h"

#pragma pack(push, 1)
typedef struct { uint32_t magic, seq; uint64_t si; uint32_t n; uint8_t lane, flags; uint16_t cpp; uint32_t m7;
                 uint16_t qa, qb; } hdr_t;
#pragma pack(pop)

static uint8_t *slurp(const char *p, long *sz)
{
    FILE *f = fopen(p, "rb"); if (!f) { perror(p); return 0; }
    fseek(f, 0, SEEK_END); *sz = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *b = malloc((size_t)*sz + 1);
    if (!b || fread(b, 1, (size_t)*sz, f) != (size_t)*sz) { fclose(f); return 0; }
    fclose(f); return b;
}

static void put(FILE *fo, hdr_t h, const int8_t *o, int dup)
{
    static int8_t t[65536];
    if (dup) { for (uint32_t j = 0; j < h.n; j++) t[2 * j] = t[2 * j + 1] = o[j]; h.n *= 2u; h.flags &= (uint8_t)~0xC0u; o = t; }
    fwrite(&h, 32, 1, fo); fwrite(o, 1, h.n, fo);
}

int main(int argc, char **argv)
{
    (void)&abs8f_d2x_block;
    if (argc < 4) { fprintf(stderr, "usage: %s in_full.ph out.ph pair|pairr|hb [dup] | wrap in_d2.bin out.ph [dup]\n", argv[0]); return 1; }
    long sz; FILE *fo;
    if (!strcmp(argv[1], "wrap")) {
        uint8_t *b = slurp(argv[2], &sz); if (!b) return 2;
        if (!(fo = fopen(argv[3], "wb"))) { perror(argv[3]); return 2; }
        uint32_t seq = 0; const int dup = argc > 4 && !strcmp(argv[4], "dup");
        for (long p = 0; p < sz; p += 7680, seq++) {
            uint32_t n = (uint32_t)(sz - p < 7680 ? sz - p : 7680);
            hdr_t h = { 0x31534850u, seq, (uint64_t)p * 2u, n, 0, 0xC0, 128, 0, 0xffff, 0xffff };
            put(fo, h, (const int8_t *)(b + p), dup);
        }
        fclose(fo); printf("wrap %s: %ld D2 bytes, %u records\n", argv[2], sz, seq); return 0;
    }
    const int mode = !strcmp(argv[3], "pair") ? 0 : !strcmp(argv[3], "pairr") ? 1 : !strcmp(argv[3], "hb") ? 2 : -1;
    if (mode < 0) { fprintf(stderr, "bad rule %s\n", argv[3]); return 1; }
    const int dup = argc > 4 && !strcmp(argv[4], "dup");
    uint8_t *b = slurp(argv[1], &sz); if (!b) return 2;
    if (!(fo = fopen(argv[2], "wb"))) { perror(argv[2]); return 2; }
    int32_t ha = 0, hbb = 0, ep = 0;
    uint64_t nrec = 0, nout = 0;
    for (long p = 0; p + 32 <= sz; ) {
        hdr_t h; memcpy(&h, b + p, 32);
        const int8_t *d = (const int8_t *)(b + p + 32);
        p += 32 + (long)h.n;
        if (h.magic != 0x31534850u || p > sz) { fprintf(stderr, "bad record at %ld\n", p); return 3; }
        if ((h.flags & 0x80u) || (h.n & 1u) || (h.si & 1u)) { fprintf(stderr, "not a 15.36 MS/s record with even n / index\n"); return 3; }
        if (h.flags & 0x01u) { ha = 0; hbb = 0; ep = 0; }
        static int8_t o[32768];
        for (uint32_t j = 0; j < h.n / 2u; j++) {
            const int32_t e = d[2 * j], od = d[2 * j + 1], s = e + od;
            if (mode == 0) o[j] = (int8_t)(s >> 1);
            else if (mode == 1) o[j] = (int8_t)((s + (s >= 0 ? 1 : -1)) / 2);
            else { const int32_t t = 9 * e; o[j] = (int8_t)abs8_hb_out(ha - e); ha = hbb + t; hbb = t + 16 * od - ep; ep = e; }
        }
        h.n /= 2u; h.flags |= 0x80u;
        put(fo, h, o, dup);
        nrec++; nout += h.n;
    }
    fclose(fo);
    printf("%s -> %s (%s): %llu records, %llu D2 bytes\n", argv[1], argv[2], argv[3], (unsigned long long)nrec,
           (unsigned long long)nout);
    return 0;
}
