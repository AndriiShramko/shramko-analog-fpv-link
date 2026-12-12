/* uv_frame_check.c -- colour lane (12.12.2026): the writer's NV12 frame on the PC. Reads a rows shm pulled from the
 * goggles (shm_pull.sh: sdr_rows_shm_t + sdr_rows_ext_t + UV extension), lets stream/plane/plane_core.h place every
 * row into a 1440x1080 NV12 frame (stride 1536, UV plane at stride * 1080, as sdr_plane_out pushes it), writes the
 * frame as RGB PPM (BT.601 full range) and prints per 1/16 of the width the luma and Cb, Cr of the middle bar rows.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * usage: uv_frame_check rows.shm out.ppm
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "plane_core.h"

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: uv_frame_check rows.shm out.ppm\n"); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    static uint8_t file[SDR_ROWS_FILE_BYTES_UV];
    size_t n = fread(file, 1, sizeof file, f); fclose(f);
    if (n != sizeof file) { fprintf(stderr, "%s: %zu bytes, need %zu\n", argv[1], n, sizeof file); return 1; }
    sdr_rows_shm_t *m = (sdr_rows_shm_t *)file;
    const int dw = 1440, dh = 1080, stride = 1536;
    const size_t ysz = (size_t)stride * dh;
    uint8_t *fr = malloc(ysz * 3 / 2);
    memset(fr, PC_BLACK, ysz); memset(fr + ysz, 128, ysz / 2);
    static pc_geom_t g; static pc_fields_t ft; static uint32_t applied[SDR_ROWS_H_MAX]; static uint8_t line[PC_MAX_DST_W];
    if (pc_geom_init(&g, (int)SDR_ROWS_W, (int)m->h, dw, dh, stride)) { fprintf(stderr, "geometry\n"); return 1; }
    g.uv_src = file + SDR_ROWS_FILE_BYTES; g.uv_off = ysz;
    pc_fields_init(&ft);
    for (uint32_t r = 0; r < m->h; r++) if (!m->row_seq[r]) m->row_seq[r] = 1;   /* every row counts as written */
    pc_fields_update(&ft, m, (int)m->h);
    uint64_t nw = 0;
    int k = pc_apply_shm(&g, m, &ft, applied, fr, line, &nw);
    printf("rows applied %d (h %u, ext_flags %u), frame %dx%d stride %d\n", k, m->h, m->ext_flags, dw, dh, stride);
    FILE *o = fopen(argv[2], "wb");
    fprintf(o, "P6\n%d %d\n255\n", dw, dh);
    for (int y = 0; y < dh; y++)
        for (int x = 0; x < dw; x++) {
            double Y = fr[(size_t)y * stride + x];
            const uint8_t *uv = fr + ysz + (size_t)(y / 2) * stride + (size_t)(x & ~1);
            double U = uv[0] - 128.0, V = uv[1] - 128.0;
            double rgb[3] = { Y + 1.402 * V, Y - 0.344136 * U - 0.714136 * V, Y + 1.772 * U };
            for (int c = 0; c < 3; c++) fputc(rgb[c] < 0 ? 0 : rgb[c] > 255 ? 255 : (int)(rgb[c] + 0.5), o);
        }
    fclose(o);
    int y = (g.top + dh) / 2 - 100;          /* a bar row (field lines 40-160 of 240 hold the bars) */
    printf("panel row %d (UV row %d):\n  x     Y   Cb   Cr\n", y, y / 2);
    for (int x = 45; x < dw; x += 90) {
        const uint8_t *uv = fr + ysz + (size_t)(y / 2) * stride + (size_t)(x & ~1);
        printf("%5d %4d %4d %4d\n", x, fr[(size_t)y * stride + x], uv[0], uv[1]);
    }
    free(fr);
    return 0;
}
