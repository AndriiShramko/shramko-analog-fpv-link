/* Host test: decode real Sparrow2 ring dumps with cvbs_snap and write a PGM.
 * usage: test_cvbs_snap out.pgm  file1.iq st_off1  [file2.iq st_off2 ...]
 * st_off = DMA write-pointer offset (bytes) reported by s2_usb3_ctl iq (st - 0x731d8000). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "cvbs_snap.h"

static cvbs_snap_t g_st;
static uint64_t clk_us(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u; }
static uint8_t g_buf[0x200000];
static uint8_t g_rot[0x200000];

int main(int argc, char **argv)
{
    if (argc < 4) { fprintf(stderr, "usage: %s out.pgm file.iq st_off ...\n", argv[0]); return 1; }
    cvbs_snap_init(&g_st);
    cvbs_snap_clock_us = clk_us;
    for (int a = 2; a + 1 < argc; a += 2) {
        FILE *f = fopen(argv[a], "rb");
        if (!f) { perror(argv[a]); return 1; }
        uint32_t nb = (uint32_t)fread(g_buf, 1, sizeof(g_buf), f);
        fclose(f);
        uint32_t off = (uint32_t)strtoul(argv[a + 1], 0, 0) & ~7u;
        /* unroll oldest-first, exactly like the daemon */
        memcpy(g_rot, g_buf + off, nb - off);
        memcpy(g_rot + (nb - off), g_buf, off);
        uint32_t start = 0;
        uint64_t t0 = clk_us();
        /* LANE=mrc|div|0|1 selects the pair-capture path (mask 0x0c: [Ia,Qa,Ib,Qb]) */
        const char *ln = getenv("LANE");
        int pair = ln != 0;
        uint32_t lane = !ln ? 0u : (ln[0] == 'm' ? CVBS_SNAP_LANE_MRC : ln[0] == 'd' ? CVBS_SNAP_LANE_DIV : (uint32_t)atoi(ln));
        uint32_t len = cvbs_snap_find_run(g_rot, nb, off, pair, 0x28000u, 0xA0000u, &start);
        uint64_t t_run = clk_us() - t0;
        int lines = cvbs_snap_decode_i16(&g_st, (const int16_t *)(g_rot + start), len / 8u, 4u, lane, getenv("FS_AUTO") ? 0u : 15360000u);
        double ms = (double)(clk_us() - t0) / 1000.0;
        printf("  prof us: find_run %llu disc %u rate %u levels %u vfilt %u render %u\n", (unsigned long long)t_run,
               g_st.prof_us[0], g_st.prof_us[1], g_st.prof_us[2], g_st.prof_us[3], g_st.prof_us[4]);
        printf("%s: run %u B @%u  fs=%u L=%.2f H=%u EQ=%u BR=%u vref=%d clicks=%u/1000 lines=%d rej=%u wa=%u qa=%.4f qb=%.4f fr=%d  tip=%.3f blank=%.3f  %.1f ms\n",
               argv[a], len, start, g_st.fs, g_st.line_samples, g_st.n_h, g_st.n_eq, g_st.n_broad,
               g_st.vref, g_st.clicks_pm, lines, g_st.lines_rejected, g_st.lane_a_weight_pm, (double)g_st.lane_q_a, (double)g_st.lane_q_b, (int)g_st.ln_frac_x1000, g_st.tip, g_st.blank, ms);
    }
    int filled = 0;
    for (int r = 0; r < g_st.out_h; r++) if (g_st.row_seq[r]) filled++;
    printf("field rows filled %d/%d\n", filled, g_st.out_h);
    FILE *o = fopen(argv[1], "wb");
    fprintf(o, "P5\n%d %d\n255\n", CVBS_SNAP_W, g_st.out_h);
    fwrite(g_st.luma, 1, (size_t)CVBS_SNAP_W * (size_t)g_st.out_h, o);
    fclose(o);
    return 0;
}
