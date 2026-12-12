/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "bars_gen.h"
#include <math.h>

#define TWO_PI 6.283185307179586476925287

void bars_cfg_default(struct bars_cfg *c)
{
	c->fs = 80e6;
	c->target_mhz = 5584.0;
	c->harmonic = 2;
	c->offset_mhz = 0.0; /* 16 MHz digital offset: goggles saw nothing (2026-12-07 18:34); 0 = strong signal */
	c->dev_pp_mhz = 6.0; /* provisional, see notes/real-vtx-params.md at the repo root */
	c->polarity = 1;
	c->amp = 100;
	c->mode = BARS_MODE_BARS;
	c->line_us = 63.5556;
	c->hsync_us = 4.7;
	c->burst_start_us = 5.3;
	c->burst_len_us = 2.5;
	c->active_start_us = 10.9;
	c->active_end_us = 62.0;
	c->edge_us = 0.25;
	c->setup_ire = 7.5;
	c->white_ire = 100.0;
	c->burst_ire = 40.0;
	c->bar_level = 0.75;
	c->fsc_hz = 3579545.4545;
	c->audio_on = 1;
	c->audio_mhz = 6.5;
	c->audio_dbc = -25.0;
	c->interlace = 1;
}

/* Smooth step 0..1 over width w centred on b. */
static double sstep(double t, double b, double w)
{
	double u = (t - b) / w + 0.5;

	if (u <= 0.0) {
		return 0.0;
	}
	if (u >= 1.0) {
		return 1.0;
	}
	return 0.5 - 0.5 * cos((TWO_PI / 2.0) * u);
}

struct lvl { double ire, u, v, b; }; /* luma in IRE, chroma U/V in IRE p-p scale, burst amp */

static const double bar_rgb[7][3] = {
	{1, 1, 1}, {1, 1, 0}, {0, 1, 1}, {0, 1, 0}, {1, 0, 1}, {1, 0, 0}, {0, 0, 1},
};

static void bar_level(const struct bars_cfg *c, int k, struct lvl *l)
{
	double r = c->bar_level * bar_rgb[k][0], g = c->bar_level * bar_rgb[k][1];
	double b = c->bar_level * bar_rgb[k][2];
	double y = 0.299 * r + 0.587 * g + 0.114 * b;
	double span = c->white_ire - c->setup_ire;

	l->ire = c->setup_ire + span * y;
	l->u = span * 0.492 * (b - y);
	l->v = span * 0.877 * (r - y);
	l->b = 0;
}

/* Composite value in IRE at time tl within a line, plus the chroma split for modulation. */
static double composite(const struct bars_cfg *c, double tl, double sc_phase)
{
	const double w = c->edge_us * 1e-6;
	struct lvl cur, prev;
	double bounds[12];
	struct lvl lv[12];
	int nb = 0;
	double ire, u, v, bb;
	double bw = (c->active_end_us - c->active_start_us) / 7.0;

	/* Level lists: after each boundary. Sync is -40, blanking 0. */
	prev.ire = 0; prev.u = 0; prev.v = 0; prev.b = 0;
	bounds[nb] = 0.0;                  lv[nb] = (struct lvl){-40.0, 0, 0, 0}; nb++;
	bounds[nb] = c->hsync_us;          lv[nb] = (struct lvl){0, 0, 0, 0}; nb++;
	bounds[nb] = c->burst_start_us;    lv[nb] = (struct lvl){0, 0, 0, c->burst_ire / 2.0}; nb++;
	bounds[nb] = c->burst_start_us + c->burst_len_us; lv[nb] = (struct lvl){0, 0, 0, 0}; nb++;
	for (int k = 0; k < 7; k++) {
		bounds[nb] = c->active_start_us + k * bw;
		bar_level(c, k, &cur);
		lv[nb] = cur; nb++;
	}
	bounds[nb] = c->active_end_us;     lv[nb] = (struct lvl){0, 0, 0, 0}; nb++;

	ire = 0; u = 0; v = 0; bb = 0;
	prev = (struct lvl){0, 0, 0, 0};
	for (int k = 0; k < nb; k++) {
		double s = sstep(tl, bounds[k] * 1e-6, w);

		ire += (lv[k].ire - prev.ire) * s;
		u += (lv[k].u - prev.u) * s;
		v += (lv[k].v - prev.v) * s;
		bb += (lv[k].b - prev.b) * s;
		prev = lv[k];
	}
	/* chroma amplitude in IRE is p-p/2 around the luma; burst at 180 deg of the U axis */
	return ire + (u / 2.0) * sin(sc_phase) + (v / 2.0) * cos(sc_phase) - bb * sin(sc_phase);
}

/* Normalised video x for sample k: bars lines, or NTSC broad V-sync pulses (27.1 us sync per half line). */
static double video_x(const struct bars_cfg *c, size_t k, double line_s, double fsc)
{
	double t = (double)k / c->fs;
	double tl = t - floor(t / line_s) * line_s;
	double ire;

	if (c->mode == BARS_MODE_BARS) {
		ire = composite(c, tl, TWO_PI * fsc * t);
	} else if (c->mode == BARS_MODE_VSYNC) {
		double half = line_s / 2.0, th = tl - floor(tl / half) * half, w = c->edge_us * 1e-6;

		ire = -40.0 + 40.0 * sstep(th, 27.1e-6, w);
	} else if (c->mode == BARS_MODE_VI) { /* line 0: equalising pulses (2.3 us), line 1: broad pulses (27.1 us), per half line */
		double half = line_s / 2.0, th = tl - floor(tl / half) * half, w = c->edge_us * 1e-6;
		int ln = ((int)floor(t / line_s)) & 1;

		ire = -40.0 + 40.0 * sstep(th, (ln ? 27.1e-6 : 2.3e-6), w);
	} else if (c->mode >= BARS_MODE_E && c->mode <= BARS_MODE_LB) { /* blocks start at their own t = 0 */
		double w = c->edge_us * 1e-6, wid = c->mode == BARS_MODE_E ? 2.3e-6 :
			c->mode == BARS_MODE_B ? 27.1e-6 : c->hsync_us * 1e-6;

		ire = -40.0 + 40.0 * sstep(t, wid, w);
	} else {
		return 0.0;
	}
	return c->polarity * ((ire - 30.0) / 140.0);
}

static int plan_n(const struct bars_cfg *c, size_t max_n, size_t *n)
{
	double nn = floor(2.0 * c->line_us * 1e-6 * c->fs + 0.5);

	if (c->mode == BARS_MODE_E || c->mode == BARS_MODE_B || c->mode == BARS_MODE_H) {
		nn = floor(c->line_us * 1e-6 * c->fs / 2.0);
	} else if (c->mode == BARS_MODE_LB) {
		nn = floor(c->line_us * 1e-6 * c->fs + 0.5);
	}

	if (nn < 64 || nn > (double)max_n || c->harmonic < 1 || c->harmonic > 3) {
		return -1;
	}
	*n = (size_t)nn;
	return 0;
}

static int fill(const struct bars_cfg *c, int16_t *i, int16_t *q, uint32_t *out,
		uint32_t (*pack)(int16_t, int16_t), size_t max_n, struct bars_info *info);

int bars_fill(const struct bars_cfg *c, int16_t *i, int16_t *q, size_t max_n, struct bars_info *info)
{
	return fill(c, i, q, NULL, NULL, max_n, info);
}

int bars_fill_words(const struct bars_cfg *c, uint32_t *out, uint32_t (*pack)(int16_t, int16_t),
		    size_t max_n, struct bars_info *info)
{
	return fill(c, NULL, NULL, out, pack, max_n, info);
}

static int fill(const struct bars_cfg *c, int16_t *i, int16_t *q, uint32_t *out,
		uint32_t (*pack)(int16_t, int16_t), size_t max_n, struct bars_info *info)
{
	size_t n;
	double rf_nom, off_nom, sumx = 0.0, dev_bb, off, m;
	int lo;
	double line_s, fsc, acyc = 0.0, adev = 0.0;

	if (plan_n(c, max_n, &n) != 0) {
		return -1;
	}
	rf_nom = c->target_mhz / c->harmonic;
	lo = (int)floor(rf_nom - c->offset_mhz + 0.5);
	off_nom = (rf_nom - (double)lo) * 1e6;
	dev_bb = c->dev_pp_mhz * 1e6 / c->harmonic;
	line_s = (double)n / (2.0 * c->fs);
	fsc = 455.0 * c->fs / (double)n; /* exactly 455 subcarrier cycles per loop */
	if (c->audio_on) {
		/* FM sideband J1(beta)/J0 = beta/2 = 10^(dBc/20); peak deviation = beta * fa, at the ESP / harmonic. */
		acyc = floor(c->audio_mhz * 1e6 * (double)n / c->fs + 0.5);
		adev = 2.0 * pow(10.0, c->audio_dbc / 20.0) * c->audio_mhz * 1e6 / c->harmonic;
	}

	/* Pass 1: normalised video x in [-0.5, +0.5] for sync tip .. 100 IRE (x(blank) = -0.214). */
	for (size_t k = 0; k < n; k++) {
		double x = video_x(c, k, line_s, fsc);
		sumx += x;
	}
	/* Seam: total FM phase over the loop must be a whole number of cycles. Choose the integer
	 * m nearest the wanted offset, then solve the offset exactly. */
	m = floor((off_nom * (double)n + dev_bb * sumx) / c->fs + 0.5);
	off = (m * c->fs - dev_bb * sumx) / (double)n;

	double ph = 0.0;

	for (size_t k = 0; k < n; k++) {
		double x = video_x(c, k, line_s, fsc);
		int16_t vi = (int16_t)lround(c->amp * cos(ph)), vq = (int16_t)lround(c->amp * sin(ph));

		if (out) {
			out[k] = pack(vi, vq);
		} else {
			i[k] = vi;
			q[k] = vq;
		}
		double au = acyc > 0.0 ? adev * sin(TWO_PI * acyc * (double)k / (double)n) : 0.0;

		ph += TWO_PI * (off + dev_bb * x + au) / c->fs;
		ph = fmod(ph, TWO_PI);
	}
	if (info) {
		info->n = n;
		info->fsc_used_hz = fsc;
		info->line_s = line_s;
		info->lo_mhz = lo;
		info->offset_hz = off;
		info->offset_wanted_hz = off_nom;
		info->rf_mhz = (double)lo + off * 1e-6;
		info->target_actual_mhz = info->rf_mhz * c->harmonic;
		info->fm_cycles = m;
		info->dev_pp_bb_hz = dev_bb;
		info->audio_cycles = acyc;
		info->audio_hz = acyc * c->fs / (double)n;
		info->audio_dev_bb_hz = adev;
	}
	return 0;
}

int bars_plan(const struct bars_cfg *c, size_t max_n, struct bars_info *info)
{
	size_t n;
	double rf_nom;

	if (plan_n(c, max_n, &n) != 0) {
		return -1;
	}
	rf_nom = c->target_mhz / c->harmonic;
	info->n = n;
	info->lo_mhz = (int)floor(rf_nom - c->offset_mhz + 0.5);
	return 0;
}
