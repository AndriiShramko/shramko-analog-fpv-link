/* gen_bars_ph.c -- flashing-bars self-test (bars lane, 2026-12-11): a synthetic NTSC FM phase stream (.ph, ABS8-D2
 * records like ring C on the goggles) with a TRUTH CODE in every line and the capture defects measured live in v0.3:
 *   - DMA writer stalls (the ring pointer stops while air time runs on). v0.3 live2 with the drone: the sample index
 *     advanced 83.4-86.7 % of wall time (m7 stream_steps / (wall_ticks x 15360)), 98 % with no signal and on the old
 *     ring with the drone (windows 6/7).
 *     --stall hidden : the samples of a stall are missing and the index does NOT jump (v0.3 today: hook flags without TM)
 *     --stall tm     : the record ends at the stall, the next one carries PH_HF_GAP and the index jumps by the stall
 *                      (+- --tm-err-us), as the hook's AP_PH_FLAG_TM (a3 0x8) does (stream/ap_ph_kernel.h apk_tm)
 *     --stall none   : no stalls
 *   - ring C's own record gaps (--cgaps per s, 1 or 2 records, PH_HF_GAP, index jumps: visible to the decoder)
 * Truth code (cells of 1.0 us from 10.5 us after the sync edge, the decoder's px 18-225): white start, black
 * reference, 15 data bits (field number mod 64 << 9 | line in field 0..262), even parity. Scene right of it (29-62 us):
 * a vertical brightness ramp (line in field) and a bright bar that pans (--pan us per s), fixed per field.
 * Record header m7_cycles = (air index - sample_index) at the record start in 15.36 MS/s steps, so the PC model can run
 * the panel on air time (the hardware puts M7 cycles there; the decoder only histograms it).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Own code; record format, NTSC sync structure and the D2 path from research/wave-2026-12-11/gen_wave_ph.c (lane D).
 *
 * usage: gen_bars_ph out.ph [--secs 6] [--pan 30] [--stall none|hidden|tm] [--stall-rate 17.5] [--stall-min-ms 1]
 *        [--stall-max-ms 14] [--tm-err-us 16] [--cgaps 11] [--seed N] [--img scene.pgm] [--full] [--cbars]
 *        [--burst-at 5.3] [--burst-rise 0]
 * Colour lane (2026-12-12): --full writes 15.36 MS/s records (no D2 pair average, flags without 0x80), as the hook
 * does without D2; --cbars draws 75 % colour bars (white, yellow, cyan, green, magenta, red, blue, black) over the
 * whole active line (no truth code), a grey ramp in field lines 190-262 (must stay grey), and the NTSC colour burst
 * (40 IRE p-p at 180 deg, 5.3-7.8 us after the sync edge) on every line outside the V interval. Chroma uses the
 * standard U = 0.492 (B-Y), V = 0.877 (R-Y), fsc = 315/88 MHz on the same clock as H (227.5 cycles per line) and is
 * added after the 4-sample luma smoothing. Scale: blank 0, white 0.7 (1 IRE = 0.007: setup 0.05, burst amplitude 0.14 = 20 IRE, chroma 0.65 x U, V as luma).
 * --burst-at T moves the burst to T .. T + 2.5 us (50 % points); --burst-rise R gives it raised-cosine edges R us long
 * (0-100 %, 10-90 % = 0.59 R). The default (5.3, 0) is the hard gate above, byte for byte. A real camera through the
 * VTX (demod/data s8_1, s8_6, in cvbs_stream.c's coordinates) looks like --burst-at 5.6 --burst-rise 0.5: rise
 * 5.45-5.8 us, flat 5.85-7.8, fall 7.85-8.3.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>

#pragma pack(push, 1)
typedef struct { uint32_t magic, seq; uint64_t si; uint32_t n; uint8_t lane, flags; uint16_t cpp; uint32_t m7;
                 uint16_t qa, qb; } hdr_t;
#pragma pack(pop)

#define RECN 15000u          /* record steps (0.977 ms), as gen_wave_ph */
#define CELL_US 1.0
#define SCN_X0 29.0       /* the scene starts here (us after the sync edge) */
#define CODE_X0 10.5
#define NCELL 18
static double g_tl, g_pan = 30.0;
static uint64_t g_rng = 88172645463325252ull;
static double urand(void) { g_rng ^= g_rng << 13; g_rng ^= g_rng >> 7; g_rng ^= g_rng << 17; return (double)(g_rng >> 11) / 9007199254740992.0; }
static uint8_t *g_img; static int g_iw, g_ih;
static int g_cbars, g_full;
static double g_cu, g_cv, g_bu;   /* --cbars: this sample's U, V (level units) and burst envelope 0..1, set by level() */
static double g_b0 = 5.3, g_br;   /* --burst-at: burst start (50 %, us after the sync edge), --burst-rise: edge length */

static int htype(int h)   /* NTSC half-line type: 0 normal, 1 equalising, 2 broad */
{
    if ((h >= 6 && h <= 11) || (h >= 531 && h <= 536)) return 2;
    if (h <= 5 || (h >= 12 && h <= 17) || (h >= 525 && h <= 530) || (h >= 537 && h <= 542)) return 1;
    return 0;
}

static double level(double t_us)
{
    const int HLF = 1050;
    double hl = t_us / (0.5 * g_tl);
    int64_t hi = (int64_t)floor(hl);
    double u = (hl - (double)hi) * 0.5 * g_tl;
    int h = (int)(((hi % HLF) + HLF) % HLF);
    int ty = htype(h);
    if (ty == 2) return u < 27.3 ? -0.3 : 0.0;
    if (ty == 1) return u < 2.35 ? -0.3 : 0.0;
    double x = u + ((h & 1) ? 0.5 * g_tl : 0.0);
    int n = h / 2 + 1;                                                  /* frame line 1..525 */
    if (!(h & 1) && x < 4.7) return -0.3;
    if (g_cbars && g_br <= 0.0 && x >= g_b0 && x < g_b0 + 2.5) { g_bu = 1.0; return 0.0; }
    if (g_cbars && g_br > 0.0 && x >= g_b0 - 0.5 * g_br && x < g_b0 + 2.5 + 0.5 * g_br) {   /* raised-cosine edges */
        double a = (x - (g_b0 - 0.5 * g_br)) / g_br, b = (g_b0 + 2.5 + 0.5 * g_br - x) / g_br, m = a < b ? a : b;
        g_bu = m >= 1.0 ? 1.0 : 0.5 - 0.5 * cos(3.141592653589793 * m);
        return 0.0;
    }
    if (n < 20 || (n > 262 && n < 283) || x < 10.5 || x >= 62.0) return 0.0;
    int64_t fh = hi - (hi % (HLF / 2) + HLF / 2) % (HLF / 2);           /* half-line index of the field start */
    int64_t fno = fh / (HLF / 2);                                       /* field number from the stream start */
    int idx = n <= 262 ? n - 1 : n - 263;                               /* line in its field, 0..262 */
    if (g_cbars) {                     /* 75 % bars over 10.5-62 us, grey ramp in the bottom of the field */
        static const double BR[8] = { .75, .75, 0, 0, .75, .75, 0, 0 }, BG[8] = { .75, .75, .75, .75, 0, 0, 0, 0 },
                            BB[8] = { .75, 0, .75, 0, .75, 0, .75, 0 };
        int b = (int)((x - 10.5) / ((62.0 - 10.5) / 8.0));
        if (b > 7) b = 7;
        double r = BR[b], g = BG[b], bl = BB[b];
        if (idx >= 190) r = g = bl = 0.75 * (x - 10.5) / (62.0 - 10.5);
        double yy = 0.299 * r + 0.587 * g + 0.114 * bl;
        g_cu = 0.65 * 0.492 * (bl - yy); g_cv = 0.65 * 0.877 * (r - yy);
        return 0.05 + 0.65 * yy;
    }
    if (x < CODE_X0 + NCELL * CELL_US) {
        int k = (int)((x - CODE_X0) / CELL_US);
        if (k == 0) return 0.7;
        if (k == 1) return 0.05;
        uint32_t v = ((uint32_t)(fno & 63) << 9) | (uint32_t)idx, par = 0;
        for (int b = 0; b < 15; b++) par ^= (v >> b) & 1u;
        int bit = k == NCELL - 1 ? (int)par : (int)((v >> (14 - (k - 2))) & 1u);
        return bit ? 0.7 : 0.05;
    }
    double tf_s = (double)fh * 0.5 * g_tl * 1e-6;
    if (g_img) {                       /* a photo panning left-right and up-down, fixed per field */
        double span = (double)g_iw - (62.0 - SCN_X0) * 12.17, ph = fmod(g_pan * tf_s * 12.17, 2.0 * span);
        double ox = ph < span ? ph : 2.0 * span - ph;   /* pan right, then back */
        double oy = 30.0 * sin(tf_s * 1.3);
        int px = (int)((x - SCN_X0) * 12.17 + ox), py = (int)(idx * 2 + (n > 262) - 20 + oy + 40);
        if (px < 0) px = 0; if (px >= g_iw) px = g_iw - 1; if (py < 0) py = 0; if (py >= g_ih) py = g_ih - 1;
        if (x < SCN_X0) return 0.0;
        return 0.05 + 0.65 * g_img[(size_t)py * g_iw + px] / 255.0;
    }
    if (x < SCN_X0) return 0.0;
    double b = SCN_X0 + 1.0 + fmod(g_pan * tf_s, 28.0);
    if (x >= b && x < b + 3.0) return 0.7;
    return 0.1 + 0.4 * idx / 262.0;
}

static double g_sm[4];
static double video(double t_us, uint64_t s)
{
    g_cu = g_cv = 0.0; g_bu = 0.0;
    g_sm[s & 3] = level(t_us);
    double y = 0.25 * (g_sm[0] + g_sm[1] + g_sm[2] + g_sm[3]);
    if (g_cbars) {                     /* chroma after the luma smoothing; burst on the -U axis */
        double w = 6.283185307179586 * (315.0 / 88.0) * t_us;
        y += g_bu > 0.0 ? -0.14 * g_bu * sin(w) : g_cu * sin(w) + g_cv * cos(w);
    }
    return y;
}

static uint8_t *read_pgm(const char *fn, int *w, int *h)
{
    FILE *f = fopen(fn, "rb"); if (!f) return 0;
    int mx; if (fscanf(f, "P5 %d %d %d", w, h, &mx) != 3) { fclose(f); return 0; }
    fgetc(f);
    uint8_t *p = malloc((size_t)*w * *h);
    if (fread(p, 1, (size_t)*w * *h, f) != (size_t)*w * *h) { fclose(f); free(p); return 0; }
    fclose(f); return p;
}

int main(int argc, char **argv)
{
    const char *out = 0, *mode = "none";
    double secs = 6.0, ppm = 20.0, start = 100.0, srate = 17.5, smin = 1.0, smax = 14.0, tmerr = 16.0, cg = 11.0;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : 0;
        if (!strcmp(a, "--secs") && v) { secs = atof(v); i++; }
        else if (!strcmp(a, "--pan") && v) { g_pan = atof(v); i++; }
        else if (!strcmp(a, "--stall") && v) { mode = v; i++; }
        else if (!strcmp(a, "--stall-rate") && v) { srate = atof(v); i++; }
        else if (!strcmp(a, "--stall-min-ms") && v) { smin = atof(v); i++; }
        else if (!strcmp(a, "--stall-max-ms") && v) { smax = atof(v); i++; }
        else if (!strcmp(a, "--tm-err-us") && v) { tmerr = atof(v); i++; }
        else if (!strcmp(a, "--cgaps") && v) { cg = atof(v); i++; }
        else if (!strcmp(a, "--ppm") && v) { ppm = atof(v); i++; }
        else if (!strcmp(a, "--seed") && v) { g_rng ^= (uint64_t)atoll(v) * 0x9E3779B97F4A7C15ull; i++; }
        else if (!strcmp(a, "--full")) g_full = 1;
        else if (!strcmp(a, "--cbars")) g_cbars = 1;
        else if (!strcmp(a, "--burst-at") && v) { g_b0 = atof(v); i++; }
        else if (!strcmp(a, "--burst-rise") && v) { g_br = atof(v); i++; }
        else if (!strcmp(a, "--img") && v) { g_img = read_pgm(v, &g_iw, &g_ih); if (!g_img) { fprintf(stderr, "bad pgm %s\n", v); return 2; } i++; }
        else if (a[0] == '-' && a[1] == '-') { fprintf(stderr, "unknown or incomplete option %s\n", a); return 2; }
        else out = a;
    }
    int st = !strcmp(mode, "hidden") ? 1 : !strcmp(mode, "tm") ? 2 : !strcmp(mode, "none") ? 0 : -1;
    if (!out || st < 0) { fprintf(stderr, "usage: gen_bars_ph out.ph [--stall none|hidden|tm] ...\n"); return 2; }
    g_tl = 1.0e6 / 15734.2657;
    FILE *fo = fopen(out, "wb");
    if (!fo) { perror(out); return 1; }
    static int8_t pl[65536];
    const double fs_us = 15.36, k = 1.0 + ppm * 1e-6, t0 = start * g_tl;
    const uint64_t air_end = (uint64_t)(secs * 15.36e6);
    uint64_t air = 0, idx = 0, nst = 0, st_steps = 0, ncg = 0, cg_steps = 0, nrec = 0;
    double acc = 0.0; int prev_abs = -1;
    /* next stall start (air steps) and next ring-C gap */
    double next_stall = st ? -log(1.0 - urand()) / srate * 15.36e6 : 1e30;
    double next_cg = cg > 0 ? -log(1.0 - urand()) / cg * 15.36e6 : 1e30;
    uint8_t pend_flags = 0;
    while (air < air_end) {
        /* ring-C record gap at a record boundary: the whole record is lost, the index jumps (PH_HF_GAP next record) */
        if ((double)air >= next_cg) {
            uint32_t nr = urand() < 0.5 ? 1u : 2u;
            for (uint64_t s = 0; s < (uint64_t)nr * RECN; s++) acc += 8.0 + 80.0 * video(t0 + (double)(air + s) / fs_us * k, air + s);
            air += (uint64_t)nr * RECN; idx += (uint64_t)nr * RECN; ncg++; cg_steps += (uint64_t)nr * RECN;
            pend_flags |= 0x01; prev_abs = -1;
            next_cg = (double)air + -log(1.0 - urand()) / cg * 15.36e6;
            continue;
        }
        hdr_t h = { 0x31534850u, (uint32_t)nrec, idx, RECN, 0, (uint8_t)((g_full ? 0 : 0x80) | pend_flags), 128,
                    (uint32_t)(int32_t)((int64_t)air - (int64_t)idx), 0xffff, 0xffff };
        pend_flags = 0;
        uint32_t j = 0;
        while (j < RECN && air < air_end) {
            if (!(j & 1u) && (double)air >= next_stall) {           /* the writer stops: these air samples never land */
                double ms = smin + (smax - smin) * urand();
                uint64_t len = (uint64_t)(ms * 15360.0) & ~1ull;
                for (uint64_t s = 0; s < len; s++) acc += 8.0 + 80.0 * video(t0 + (double)(air + s) / fs_us * k, air + s);
                air += len; nst++; st_steps += len;
                next_stall = (double)air + -log(1.0 - urand()) / srate * 15.36e6;
                if (st == 2) {                                      /* TM: cut the record here, jump the index */
                    double e = (2.0 * urand() - 1.0) * tmerr * 15.36;
                    int64_t jmp = (int64_t)len + (int64_t)lround(e);
                    if (jmp < 0) jmp = 0;
                    idx += (uint64_t)jmp & ~1ull;                   /* even: D2 pairs */
                    pend_flags |= 0x01;
                    break;
                }
                continue;                                           /* hidden: the next sample follows in the index */
            }
            double c = 8.0 + 80.0 * video(t0 + (double)air / fs_us * k, air);
            acc += c;
            long a = lround(acc); int ab = (int)(a & 255);
            pl[j] = (int8_t)(prev_abs < 0 ? 0 : (int8_t)(uint8_t)(ab - prev_abs)); prev_abs = ab;
            j++; air++; idx++;
        }
        j &= ~1u;
        if (j < 2) continue;
        acc = fmod(acc, 256.0);
        if (g_full) h.n = j;
        else {
            for (uint32_t q = 0; q < j / 2u; q++) { int s = pl[2 * q] + pl[2 * q + 1]; pl[q] = (int8_t)((s + (s >= 0 ? 1 : -1)) / 2); }
            h.n = j / 2u;
        }
        fwrite(&h, 32, 1, fo);
        fwrite(pl, 1, h.n, fo);
        nrec++;
        if (pend_flags & 1) prev_abs = -1;   /* TM cut: the next record restarts the phase like a gap */
    }
    fclose(fo);
    printf("%s: records %llu, air %.3f s, index %.3f s (index/air %.2f %%), stalls %s %llu (%.1f/s, %.2f %% of air), "
           "ring-C gaps %llu (%.1f/s, %.2f %%), pan %.1f us/s%s\n", out, (unsigned long long)nrec, air / 15.36e6,
           idx / 15.36e6, 100.0 * idx / (air ? air : 1), mode, (unsigned long long)nst, nst / (air / 15.36e6),
           100.0 * st_steps / (air ? air : 1), (unsigned long long)ncg, ncg / (air / 15.36e6), 100.0 * cg_steps / (air ? air : 1),
           g_pan, g_img ? " (photo scene)" : "");
    return 0;
}
