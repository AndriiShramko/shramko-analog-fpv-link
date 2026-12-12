/* SPDX-License-Identifier: GPL-3.0-or-later
 * FM colour-bar baseband generator. Pure C, no Zephyr: the same file is compiled
 * for the ESP32-S3 firmware and for the host check (host/bars_host.c). */
#ifndef BARS_GEN_H_
#define BARS_GEN_H_
#include <stddef.h>
#include <stdint.h>

enum bars_mode { BARS_MODE_BARS = 0, BARS_MODE_CARRIER = 1, BARS_MODE_VSYNC = 2, BARS_MODE_VI = 3,
		 BARS_MODE_E = 4, BARS_MODE_B = 5, BARS_MODE_H = 6, BARS_MODE_LB = 7 };
/* Blocks 4..7 are the vertical-interval building blocks (each a seamless loop):
 * E half line with 2.3 us sync, B half line with 27.1 us sync, H half line with 4.7 us hsync + blank,
 * LB one blank line with hsync (no burst). */

struct bars_cfg {
	double fs;          /* DAC rate, Hz (80e6) */
	double target_mhz;  /* wanted on-air centre frequency (blank-level carrier) */
	int harmonic;       /* 1, 2, 3: chip PA harmonic used, RF = n * (LO + offset) */
	double offset_mhz;  /* wanted baseband offset, MHz; LO is rounded to a whole MHz */
	/* From memory, unchecked: peak-to-peak FM deviation (sync tip to 100 IRE white) at the
	 * TARGET frequency. 8 MHz is what commonly quoted for analog FPV; the baseband gets dev/n. */
	double dev_pp_mhz;
	int polarity;       /* +1: white = highest frequency, sync tip lowest; -1: inverted */
	int amp;            /* DAC amplitude, counts of +-511 (peak) */
	int mode;           /* enum bars_mode */
	/* NTSC timing, microseconds, all settable. */
	double line_us, hsync_us, burst_start_us, burst_len_us, active_start_us, active_end_us;
	double edge_us;     /* 10-90 style smoothing of every level change */
	double setup_ire, white_ire, burst_ire, bar_level; /* 7.5, 100, 40 p-p, 0.75 */
	double fsc_hz;      /* nominal subcarrier 3579545.45; real one is 455*fs/n */
	int audio_on;       /* 6.5 MHz audio subcarrier on (plain, unmodulated) */
	double audio_mhz;   /* 6.5; NOT divided by the harmonic */
	double audio_dbc;   /* sideband level relative to the carrier, -25 */
	int interlace;      /* 1: 262.5-line fields (525 lines), 0: 262 lines */
};

struct bars_info {
	size_t n;            /* samples in the loop */
	double fsc_used_hz;  /* subcarrier as played: exactly 455 cycles per loop */
	double line_s;       /* line period as played = n / (2 fs) */
	int lo_mhz;          /* integer LO to give esp_sdr_set_freq() */
	double offset_hz;    /* baseband offset after the seam tweak */
	double offset_wanted_hz;
	double rf_mhz;       /* radio output at blank level = lo + offset */
	double target_actual_mhz; /* harmonic * rf */
	double fm_cycles;    /* whole FM cycles per loop (seam condition) */
	double dev_pp_bb_hz; /* baseband peak-to-peak deviation */
	double audio_cycles; /* whole audio-subcarrier cycles per loop */
	double audio_hz;     /* audio subcarrier as played */
	double audio_dev_bb_hz; /* baseband peak audio deviation (target value / harmonic) */
};

void bars_cfg_default(struct bars_cfg *c);
/* Fix n, LO and tweaked offset without generating samples. Returns 0 or -1. */
int bars_plan(const struct bars_cfg *c, size_t max_n, struct bars_info *info);
/* Fill i[], q[] (n each, from bars_plan()) with DAC counts. */
/* Same, but writes packed words (e.g. esp_sdr_tx_word) straight into out[]. */
int bars_fill_words(const struct bars_cfg *c, uint32_t *out, uint32_t (*pack)(int16_t, int16_t),
		    size_t max_n, struct bars_info *info);
int bars_fill(const struct bars_cfg *c, int16_t *i, int16_t *q, size_t max_n, struct bars_info *info);

#endif
