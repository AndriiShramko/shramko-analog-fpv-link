/* SPDX-License-Identifier: GPL-3.0-or-later
 * Host driver: assembles one whole 525-line NTSC frame (2 fields) from the SAME blocks the firmware plays
 * (app/src/bars_gen.c), in the order of notes-interlace-audio.md:
 *   per field: 120 x BARS | LB | H | 6 x E | 6 x B | 6 x E | 12 x LB      (interlace 0: no H -> 262 lines)
 * Writes int16 I,Q pairs at 80 MS/s (pre-harmonic, as the DAC gets them) and prints key=value lines.
 * usage: bars_frame OUT.bin [fields=2] [interlace=1] [audio=1] [harm=2] [dev_mhz=6]
 * Build: gcc -O2 -Wall -o bars_frame bars_frame.c ../app/src/bars_gen.c -lm
 * The decoder/measurement chain lives in sim/ (esp_il_sim.c, esp_il_check.py). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../app/src/bars_gen.h"

static const int ORDER[][2] = {{BARS_MODE_BARS, 120}, {BARS_MODE_LB, 1}, {BARS_MODE_H, 1}, {BARS_MODE_E, 6},
			       {BARS_MODE_B, 6}, {BARS_MODE_E, 6}, {BARS_MODE_LB, 12}};

int main(int argc, char **argv)
{
	static int16_t bi[8][16380], bq[8][16380];
	struct bars_info in[8];
	struct bars_cfg c;
	int fields = 2;

	bars_cfg_default(&c);
	if (argc < 2) return 2;
	for (int a = 2; a < argc; a++) {
		if (!strncmp(argv[a], "fields=", 7)) fields = atoi(argv[a] + 7);
		else if (!strncmp(argv[a], "interlace=", 10)) c.interlace = atoi(argv[a] + 10);
		else if (!strncmp(argv[a], "audio=", 6)) c.audio_on = atoi(argv[a] + 6);
		else if (!strncmp(argv[a], "harm=", 5)) c.harmonic = atoi(argv[a] + 5);
		else if (!strncmp(argv[a], "dev_mhz=", 8)) c.dev_pp_mhz = atof(argv[a] + 8);
	}
	for (int m = 0; m < 8; m++) {
		struct bars_cfg cc = c;
		if (m >= 1 && m <= 3) continue;
		cc.mode = m;
		if (bars_fill(&cc, bi[m], bq[m], 16380, &in[m])) { fprintf(stderr, "fill %d failed\n", m); return 1; }
		printf("block mode=%d n=%zu offset_hz=%.3f fm_cycles=%.0f audio_hz=%.1f\n", m, in[m].n, in[m].offset_hz,
		       in[m].fm_cycles, in[m].audio_hz);
	}
	FILE *f = fopen(argv[1], "wb");
	size_t tot = 0, fl = 0;
	for (int fld = 0; fld < fields; fld++) {
		size_t before = tot;
		for (size_t s = 0; s < sizeof ORDER / sizeof ORDER[0]; s++) {
			int m = ORDER[s][0], r = ORDER[s][1];
			if (m == BARS_MODE_H && !c.interlace) continue;
			for (int k = 0; k < r; k++) {
				for (size_t j = 0; j < in[m].n; j++) {
					int16_t w[2] = {bi[m][j], bq[m][j]};
					fwrite(w, 2, 2, f);
				}
				tot += in[m].n;
			}
		}
		fl = tot - before;
	}
	fclose(f);
	printf("fields=%d field_samples=%zu field_lines=%.4f total_samples=%zu fs=%.0f\n", fields, fl,
	       (double)fl / ((double)in[0].n / 2.0), tot, c.fs);
	return 0;
}
