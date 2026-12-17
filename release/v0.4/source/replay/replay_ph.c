// SPDX-License-Identifier: AGPL-3.0-or-later
/* replay_ph.c - PC gate of Shramko Analog FPV Link v0.4: runs the tinkerglass decoder (fm_cvbs_demod.c, unchanged, the
 * same file the goggles binary is built from) on our own PHS1 phase recordings and writes what it draws.
 *
 *   replay_ph <rec.ph> <out_prefix> [options]
 *     -n N      save every Nth finished field as <out_prefix>_fieldNNNN.ppm (default 30; 0 = only the last)
 *     -f        records flagged foreign (0x10, the old ring's other-DMA window) are dropped and counted as lost
 *     -i        invert the phase (if the recording's phase turns the other way than iq_pack.h's)
 *     -s        print one stats line per saved field
 *
 * A PHS1 record (stream_ph.h of v0.3.1): 32-byte header (magic "PHS1", seq, sample_index u64, n, lane, flags,
 * codes_per_pi, m7_cycles, q_a, q_b), then n bytes. Header flag 0x40 (AP_PH_HF_ABS8): absolute phase, with
 * codes_per_pi 128 exactly the decoder's phase8 input (1/256 turn); without it: int8 phase increments (the synthetic
 * streams and the LUT format), integrated here. Flag 0x80 (ABS8-D2, half rate) is skipped and counted. Samples missing
 * between records (sample_index jumps) go to fm_cvbs_skip(), as analog_view does with a frame header's `lost`.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "fm_cvbs_demod.h"
#include "settings.h"

#pragma pack(push, 1)
typedef struct {
    uint32_t magic, seq;
    uint64_t sample_index;
    uint32_t n;
    uint8_t lane, flags;
    uint16_t codes_per_pi;
    uint32_t m7_cycles;
    uint16_t q_a, q_b;
} ph_hdr_t;
#pragma pack(pop)

static fm_cvbs_demod_t D;

static uint8_t clamp8(float v) { return v < 0 ? 0 : v > 255 ? 255 : (uint8_t)(v + 0.5f); }

static void save_ppm(const char *path) {
    FILE *f = fopen(path, "wb");
    if (!f) { perror(path); return; }
    const int h = D.out_h > 0 ? D.out_h : 240;
    fprintf(f, "P6\n%d %d\n255\n", CVBS_OUT_W, h);
    static uint8_t row[CVBS_OUT_W * 3];
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < CVBS_OUT_W; x++) {
            /* Rec.709 video range (fm_cvbs_demod.h: out_y, out_c Cb/Cr per pixel pair) */
            const float Y = (D.out_y[y][x] - 16) * (255.0f / 219.0f);
            const float cb = (D.out_c[0][y][x / 2] - 128) * (255.0f / 224.0f), cr = (D.out_c[1][y][x / 2] - 128) * (255.0f / 224.0f);
            row[3 * x] = clamp8(Y + 1.5748f * cr);
            row[3 * x + 1] = clamp8(Y - 0.1873f * cb - 0.4681f * cr);
            row[3 * x + 2] = clamp8(Y + 1.8556f * cb);
        }
        fwrite(row, 1, sizeof row, f);
    }
    fclose(f);
}

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: %s <rec.ph> <out_prefix> [-n N] [-f] [-i] [-s]\n", argv[0]); return 2; }
    int every = 30, drop_foreign = 0, invert = 0, verbose = 0;
    for (int i = 3; i < argc; i++) {
        if (!strcmp(argv[i], "-n") && i + 1 < argc) every = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-f")) drop_foreign = 1;
        else if (!strcmp(argv[i], "-i")) invert = 1;
        else if (!strcmp(argv[i], "-s")) verbose = 1;
    }
    FILE *fp = fopen(argv[1], "rb");
    if (!fp) { perror(argv[1]); return 1; }

    /* the goggles' start: analog_view's main (view.c) with the settings file absent = settings.c defaults */
    analog_settings_t set;
    settings_read("/nonexistent/shramko-v04-replay", &set);
    int calm = 0, lowpass = 0, hold = 0;
    fm_cvbs_init(&D, 15360000u, 1);
    settings_apply(&set, &D.despike, &D.steady_black, &calm, &lowpass, &D.flywheel, &hold);

    static uint8_t buf[65536];
    ph_hdr_t h;
    uint64_t expect = 0, fed = 0, lost = 0, foreign = 0, records = 0;
    unsigned fields = 0, saved = 0, bad = 0, cpp = 0, d2 = 0;
    double acc = 0; int incr = 0;
    char path[1024];
    while (fread(&h, sizeof h, 1, fp) == 1) {
        if (h.magic != 0x31534850u || h.n > sizeof buf) { bad++; break; }
        if (fread(buf, 1, h.n, fp) != h.n) break;
        records++;
        if (!cpp) cpp = h.codes_per_pi;
        if (records > 1 && h.sample_index > expect) {
            const uint64_t gap = h.sample_index - expect;
            lost += gap;
            for (uint64_t g = gap; g;) { const uint32_t k = g > 0x7fffffff ? 0x7fffffff : (uint32_t)g; fields += (unsigned)fm_cvbs_skip(&D, k); g -= k; }
        }
        expect = h.sample_index + h.n;
        if (drop_foreign && (h.flags & 0x10)) { foreign += h.n; lost += h.n; fields += (unsigned)fm_cvbs_skip(&D, h.n); continue; }
        if (h.flags & 0x80) { d2++; lost += h.n; fields += (unsigned)fm_cvbs_skip(&D, 2u * h.n); continue; }   /* ABS8-D2: not replayed */
        const double k = 128.0 / (h.codes_per_pi ? h.codes_per_pi : 128);
        if (h.flags & 0x40) {               /* AP_PH_HF_ABS8: absolute phase, `cpp` codes per pi -> 1/256 turn */
            if (h.codes_per_pi != 128) for (uint32_t i = 0; i < h.n; i++) buf[i] = (uint8_t)lrint(buf[i] * k);
        } else {                            /* phase increments (int8 codes per sample): integrate to absolute phase */
            for (uint32_t i = 0; i < h.n; i++) { acc += (int8_t)buf[i] * k; buf[i] = (uint8_t)((int64_t)llround(acc) & 255); }
            incr = 1;
        }
        if (invert) for (uint32_t i = 0; i < h.n; i++) buf[i] = (uint8_t)(0u - buf[i]);
        const int done = fm_cvbs_process_phase8(&D, buf, h.n);
        fed += h.n;
        for (int k = 0; k < done; k++) {
            fields++;
            if (every > 0 && fields % (unsigned)every == 0) {
                snprintf(path, sizeof path, "%s_field%04u.ppm", argv[2], fields);
                save_ppm(path);
                saved++;
                if (verbose)
                    printf("field %u: hsync %u on_time %u vsync %u locked %d colour %d burst %.3f snr %.1f dB lines %d\n", fields,
                           D.hsync_count, D.hsync_on_time, D.vsync_count, D.hsync_locked, D.color_locked, D.last_burst_amp,
                           D.est_snr_db, D.lines_last_field);
            }
        }
    }
    fclose(fp);
    snprintf(path, sizeof path, "%s_last.ppm", argv[2]);
    save_ppm(path);
    const double total = (double)(fed + lost);
    printf("replay: records %llu codes_per_pi %u fed %llu lost %llu (%.1f %%) foreign_dropped %llu | fields %u (%.1f s of video at 59.94) saved %u"
           " | input %s, d2 records skipped %u | hsync %u on_time %u (%.1f %%) vsync %u frames %u | colour_locked %d burst %.3f snr %.1f dB std %d out_h %d%s\n",
           (unsigned long long)records, cpp, (unsigned long long)fed, (unsigned long long)lost, total > 0 ? lost * 100.0 / total : 0,
           (unsigned long long)foreign, fields, fields / 59.94, saved, incr ? "increments" : "absolute", d2, D.hsync_count, D.hsync_on_time,
           D.hsync_count ? D.hsync_on_time * 100.0 / D.hsync_count : 0, D.vsync_count, D.frames_completed, D.color_locked,
           D.last_burst_amp, D.est_snr_db, (int)D.detected_std, D.out_h, bad ? " | BAD RECORD HEADER" : "");
    return bad ? 1 : 0;
}
