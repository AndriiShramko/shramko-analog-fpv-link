#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""gen_iq.py — synthetic analog FPV I/Q with ground truth, in the demod/data formats (issue #17).

Signal chain, per output sample k at source time t_k:

  video(t)  luma test pattern in IRE (NTSC or PAL line/field structure, optional colour bars), every edge a raised
            cosine whose 50 % point is the exact nominal time (so the sync 0H of each line is known to the sample)
  f(t)      FM: blank_hz + video_IRE * hz_per_ire   (levels measured on the clean recorded lanes, see LEVELS)
  phi_k     phase, integrated with the midpoint rule: phi_{k+1} = phi_k + 2 pi f((t_k + t_{k+1}) / 2) dt.  So the
            discriminator d[k] = arg(z[k+1] conj z[k]) holds f at t = (k + 0.5) / fs: an FM receiver's 0H on the
            discriminator index is at the sample position of 0H minus 0.5 (written to the truth as sync_disc).
  per lane  carrier phase, gain (rms in ADC counts), fades, scan-cycle gating, explicit FM clicks (2 pi phase slips),
            receiver noise to a target C/N in the receive bandwidth, I/Q imbalance (amplitude, phase), overload that
            grows with input power (extra phase/amplitude imbalance = broken quadrature, soft compression of each
            ADC component), DC, then 12-bit quantisation (rails at +-2047).
  holes     spans of samples dropped from the stream (a time jump inside the file), listed in the truth.
  rates     15.36 or 30.72 MS/s, or "switch": the rate alternates every --switch-s seconds (truth lists the runs).

Output: raw int16 little endian, single [I,Q] or pair [Ia,Qa,Ib,Qb] (demod/data/README.md), plus OUT.json with the
ground truth: rate runs, standard, holes, every line (0H sample position, frame line, field, row, flags) and the
state of each lane per 1 ms.  numpy only.  The same arguments and seed give byte-identical files.

usage examples:
  gen_iq.py ntsc.iq                                   # clean NTSC, single lane, 15.36 MS/s, 10.93 ms
  gen_iq.py pal.iq --standard pal --layout pair --fs 30.72e6
  gen_iq.py ov.iq --layout pair --level-a 1650 --level-b 1100     # lane 0 overloaded, lane 1 clean
  gen_iq.py scan.iq --layout pair --duration 1.0 --fs switch --scan --clicks 200 --fades 3 --holes 4
"""
import argparse
import json
import math
import os
import sys

import numpy as np

# ---------------------------------------------------------------------------------------------------------------
# Measured levels (demod/synth/README.md, table "real recordings").  Clean lanes s8_1, s8_6 and b5_0c lane 1:
# sync tip -1.07 .. -1.14 and blanking -0.49 .. -0.55 rad/sample at 15.36 MS/s; b5_0c (30.72 MS/s) is exactly half,
# so the deviation is fixed in Hz.  rad/sample * fs / (2 pi) = Hz.
FS0 = 15.36e6
TIP_RAD, BLANK_RAD = -1.11, -0.52                     # at 15.36 MS/s
BLANK_HZ = BLANK_RAD * FS0 / (2 * math.pi)            # carrier offset at blanking, about -1.27 MHz
HZ_PER_IRE = (BLANK_RAD - TIP_RAD) * FS0 / (2 * math.pi) / 40.0   # 40 IRE sync = 0.59 rad/sample, ~36 kHz/IRE
EDGE_US = 0.25                                        # raised-cosine edge width (10-90 % rise about 0.15 us)
CLICK_RAD = 2.6                                       # cvbs_snap's click threshold, |d| > 2.6

STANDARDS = {
    # lines/frame, line rate, first active line after the first broad pulse, active rows per field,
    # H sync, eq pulse, broad pulse (us), number of pre-eq / broad / post-eq half lines, video start (us), setup IRE,
    # colour subcarrier
    "ntsc": dict(nl=525, fh=15734.2657, first_active=17, rows=240, hs=4.7, eq=2.3, broad=27.1, nv=6, v0=10.0,
                 setup=7.5, fsc=3579545.45, nbits=9),
    "pal": dict(nl=625, fh=15625.0, first_active=22, rows=288, hs=4.7, eq=2.35, broad=27.3, nv=5, v0=10.5,
                setup=0.0, fsc=4433618.75, nbits=10),
}
VIDEO_US = 52.0
# lane states, per 1 ms in the truth
ST_HIGH, ST_LOW, ST_DEAD = 0, 1, 2


def rc_step(x, w):
    """raised-cosine step: 0 for x < -w/2, 1 for x > w/2, 0.5 at x = 0"""
    y = np.clip(x / w + 0.5, 0.0, 1.0)
    return 0.5 - 0.5 * np.cos(np.pi * y)


def window(u, a, b, w=EDGE_US):
    """1 inside [a, b] (us), raised-cosine edges centred on a and b"""
    return rc_step(u - a, w) * (1.0 - rc_step(u - b, w))


class Video:
    """luma (and optional chroma) of the test pattern, in IRE above blanking, as a function of source time (s)"""

    def __init__(self, std, pattern, line0, ppm):
        self.s = STANDARDS[std]
        self.std = std
        self.pattern = pattern
        self.T = 1.0 / (self.s["fh"] * (1.0 + ppm * 1e-6))   # line period of the source
        self.line0 = line0                                   # frame line number at t = 0 (may be fractional)
        nl, nv = self.s["nl"], self.s["nv"]
        # half-line types: 0 normal first half (H sync), 1 normal second half, 2 eq, 3 broad
        t = np.zeros(2 * nl, np.int8)
        t[1::2] = 1
        for f0 in (0, nl):                                   # field 0 starts at half 0, field 1 at half nl
            for k in range(nv):
                t[(f0 + k) % (2 * nl)] = 3                   # broad
                t[(f0 + nv + k) % (2 * nl)] = 2              # post-eq
                t[(f0 - nv + k) % (2 * nl)] = 2              # pre-eq
        self.htype = t

    def line_info(self, n):
        """field (0/1) and row (-1 if not an active row) of frame line(s) n"""
        nl, fa, rows = self.s["nl"], self.s["first_active"], self.s["rows"]
        n = np.asarray(n) % nl
        half = nl / 2.0
        field = (n >= half).astype(np.int64)                # field 1 starts at line nl/2 (x.5)
        row = np.where(field == 1, n - (math.floor(half) + 1 + fa), n - fa)
        # NTSC: field 1 rows are n 280..519 (field start 262.5 + 17.5); PAL: n 335..622
        row = np.where((row >= 0) & (row < rows), row, -1)
        # an active row needs a normal line (H sync in its first half)
        ok = self.htype[2 * n] == 0
        return field, np.where(ok, row, -1)

    def ire(self, t):
        """IRE above blanking at source times t (s); vectorised"""
        s = self.s
        T = self.T
        x = t / T + self.line0                               # line number since frame-0 line 0 (absolute, float)
        ln = np.floor(x)
        u = (x - ln) * T * 1e6                               # us into the line
        out = np.zeros_like(t)
        # contributions of this line (u) and of the next one (u - line length: its leading sync edge)
        for dl, uu in ((0, u), (1, u - T * 1e6)):
            lnn = (ln + dl).astype(np.int64)
            n = lnn % s["nl"]
            h0 = self.htype[2 * n]
            h1 = self.htype[2 * n + 1]
            half_us = T * 1e6 / 2.0
            sync = (np.where(h0 == 0, window(uu, 0.0, s["hs"]), 0.0)
                    + np.where(h0 == 2, window(uu, 0.0, s["eq"]), 0.0)
                    + np.where(h0 == 3, window(uu, 0.0, s["broad"]), 0.0)
                    + np.where(h1 == 2, window(uu, half_us, half_us + s["eq"]), 0.0)
                    + np.where(h1 == 3, window(uu, half_us, half_us + s["broad"]), 0.0))
            out -= 40.0 * sync
            if dl == 0:
                field, row = self.line_info(n)
                act = row >= 0
                if np.any(act):
                    out += np.where(act, self.active(uu, field, row, lnn), 0.0)
        return out

    def active(self, u, field, row, lnn):
        s = self.s
        v0, nb = s["v0"], s["nbits"]
        setup = s["setup"]
        white = 100.0
        win = window(u, v0, v0 + VIDEO_US)
        if self.pattern == "bars":
            return win * self.bars(u - v0, lnn) + self.burst(u, lnn)
        # blocks: nbits Gray-code bits of (field * rows + row), MSB first, then a 50 % grey block, then a ramp
        nblk = nb + 3
        bw = VIDEO_US / nblk
        code = field * s["rows"] + row
        gray = code ^ (code >> 1)
        y = np.zeros_like(u)
        for b in range(nb):
            bit = (gray >> (nb - 1 - b)) & 1
            y += window(u, v0 + b * bw, v0 + (b + 1) * bw) * np.where(bit == 1, white, setup)
        y += window(u, v0 + nb * bw, v0 + (nb + 1) * bw) * (0.5 * (white + setup))
        ramp = setup + (white - setup) * np.clip((u - v0 - (nb + 1) * bw) / (2 * bw), 0.0, 1.0)
        y += window(u, v0 + (nb + 1) * bw, v0 + VIDEO_US) * ramp
        return y

    # 75 % colour bars: luma IRE, chroma amplitude IRE, chroma phase deg (white, yellow, cyan, green, magenta, red,
    # blue, black). The angles are the standard vector angles atan2(V, U) with U = 0.4921 (B-Y), V = 0.8772 (R-Y),
    # measured on the subcarrier axis that bars() and burst() share: 0 deg at the start of active video (u = v0).
    BARS = [(77.0, 0, 0), (69.0, 31, 167), (56.0, 44, 283), (48.0, 41, 241), (36.0, 41, 61), (28.0, 44, 103),
            (15.0, 31, 347), (7.5, 0, 0)]

    def bars(self, uv, lnn):
        s = self.s
        bw = VIDEO_US / 8.0
        y = np.zeros_like(uv)
        tt = uv * 1e-6
        vsw = np.where((lnn % 2) == 1, -1.0, 1.0) if self.std == "pal" else 1.0
        for b, (lum, amp, ph) in enumerate(self.BARS):
            w = window(uv, b * bw, (b + 1) * bw)
            lum = lum if self.std == "ntsc" else (lum - 7.5) / 0.925
            c = amp * np.cos(2 * np.pi * s["fsc"] * tt + vsw * math.radians(ph)) if amp else 0.0
            y += w * (lum + c)
        return y

    def burst(self, u, lnn):
        # The same phase reference as bars() (axis 0 deg at u = v0), so burst and bars sit on one vector diagram:
        # 180 deg on -(B-Y) for NTSC, +-135 deg switching with V for PAL. Referencing the burst to u = 0 instead
        # rotated it by 2 pi fsc v0 against the bars (286.4 deg NTSC, 199.1 deg PAL).
        s = self.s
        a = 20.0 if self.std == "ntsc" else 21.5
        ph = math.pi if self.std == "ntsc" else np.where((lnn % 2) == 1, -0.75 * math.pi, 0.75 * math.pi)
        return window(u, 5.6, 7.9) * a * np.cos(2 * np.pi * s["fsc"] * (u - s["v0"]) * 1e-6 + ph)


def lowpass_taps(cut, n=63):
    """windowed-sinc low-pass, cut as a fraction of fs (two-sided pass band +-cut*fs)"""
    k = np.arange(n) - (n - 1) / 2.0
    h = 2 * cut * np.sinc(2 * cut * k) * np.blackman(n)
    return h / h.sum()


def build_timeline(a):
    """list of runs (t_start_s, fs, n_samples) and the holes; total samples by --duration"""
    rng = np.random.default_rng([a.seed, 7])
    dur = a.duration
    runs = []
    if a.fs == "switch":
        t, k, rate = 0.0, 0, 0
        while t < dur - 1e-12:
            fs = (15.36e6, 30.72e6)[rate]
            seg = min(a.switch_s, dur - t)
            runs.append([t, fs, int(round(seg * fs))])
            t += seg
            rate ^= 1
    else:
        fs = float(a.fs)
        runs.append([0.0, fs, int(round(dur * fs))])
    holes = []
    # holes: cut spans out of the stream (a time jump), never at the very start or end
    for _ in range(a.holes):
        ri = int(rng.integers(0, len(runs)))
        t0, fs, n = runs[ri]
        ln = int(rng.integers(a.hole_min, a.hole_max + 1))
        if n < 4 * ln + 2000:
            continue
        at = int(rng.integers(1000, n - ln - 1000))
        holes.append((ri, at, ln))
    # apply holes: split runs (sorted, non-overlapping per run)
    out = []
    hole_list = []
    for ri, (t0, fs, n) in enumerate(runs):
        hs = sorted([(at, ln) for (r, at, ln) in holes if r == ri])
        pos, k0 = 0, 0
        for at, ln in hs:
            if at < pos:
                continue
            out.append((t0 + pos / fs, fs, at - pos))
            pos = at + ln
            hole_list.append({"at_sample": int(sum(r[2] for r in out)), "t_s": t0 + at / fs,
                              "dropped_samples": ln, "fs": fs})
        out.append((t0 + pos / fs, fs, n - pos))
    return [r for r in out if r[2] > 0], hole_list


def lane_params(a, lane):
    g = lambda name: getattr(a, f"{name}_{'ab'[lane]}")
    return dict(level=g("level"), cn=g("cn"), iq_amp=g("iq_amp"), iq_phase=g("iq_phase"),
                dc=tuple(float(x) for x in g("dc").split(",")))


def generate(a):
    std = STANDARDS[a.standard]
    nlanes = 2 if a.layout == "pair" else 1
    rng = np.random.default_rng([a.seed, 1])
    line0 = a.start_line if a.start_line is not None else float(rng.uniform(0, std["nl"]))
    vid = Video(a.standard, a.pattern, line0, a.ppm)
    runs, holes = build_timeline(a)
    lanes = [lane_params(a, i) for i in range(nlanes)]
    carrier = [float(rng.uniform(0, 2 * np.pi)) for _ in range(nlanes)]
    # scan cycle: period, phase; states per cycle: high, low, dead with shares 40/20/40 %
    scan_phase = float(rng.uniform(0, 1))
    # fades: per lane, sum of three slow sinusoids, normalised to [-depth, 0] dB
    fade = []
    for i in range(nlanes):
        fr = np.random.default_rng([a.seed, 3, i])
        fade.append((fr.uniform(0.5, 1.5, 3) * a.fades, fr.uniform(0, 2 * np.pi, 3)))
    # explicit FM clicks: 2 pi phase slips, Poisson in time, per lane
    total_t = sum(n / fs for _, fs, n in runs)
    clicks = []
    for i in range(nlanes):
        cr = np.random.default_rng([a.seed, 4, i])
        nc = int(cr.poisson(a.clicks * total_t)) if a.clicks > 0 else 0
        clicks.append((np.sort(cr.uniform(0, runs[-1][0] + runs[-1][2] / runs[-1][1], nc)), cr.choice([-1.0, 1.0], nc)))

    def scan_state(t):
        if not a.scan:
            return np.full(np.shape(t), ST_HIGH, np.int8)
        ph = (np.asarray(t) / a.scan_period + scan_phase) % 1.0
        return np.where(ph < 0.4, ST_HIGH, np.where(ph < 0.6, ST_LOW, ST_DEAD)).astype(np.int8)

    def fade_db(i, t):
        if a.fades <= 0 or a.fade_depth <= 0:
            return np.zeros(np.shape(t))
        f, p = fade[i]
        s = sum(np.cos(2 * np.pi * f[j] * t + p[j]) for j in range(3)) / 3.0     # -1 .. 1
        return -a.fade_depth * 0.5 * (1.0 - s)

    def click_phase(i, t):
        tc, sg = clicks[i]
        if len(tc) == 0:
            return 0.0
        w = 2.0 / FS0                                     # a slip over about two samples
        out = np.zeros_like(t)
        lo = np.searchsorted(tc, t[0] - w)
        hi = np.searchsorted(tc, t[-1] + w)
        for c, s in zip(tc[lo:hi], sg[lo:hi]):
            out += s * 2 * np.pi * rc_step(t - c, w)
        # slips before this chunk accumulate (a 2 pi step leaves the phase unchanged mod 2 pi: no carry needed)
        return out

    tails = {}

    def filtered_noise(lane, kind, m, h, cid):
        """unit-power complex Gaussian noise, low-passed by h, continuous across chunks (deterministic per seed)"""
        nr = np.random.default_rng([a.seed, 5, lane, kind, cid])
        nh = len(h) - 1
        wn = (nr.normal(size=m + nh) + 1j * nr.normal(size=m + nh)) / math.sqrt(2.0 * np.sum(h * h))
        key = (lane, kind)
        if key in tails and len(tails[key]) == nh:
            wn[:nh] = tails[key]
        tails[key] = wn[-nh:].copy()
        return np.convolve(wn, h, mode="valid")

    nout = sum(r[2] for r in runs)
    out = np.empty((nout, 2 * nlanes), np.int16)
    phase = 0.0
    taps = {}
    pos = 0
    truth_lines = []
    lane_ms = [[] for _ in range(nlanes)]
    CH = 1 << 18
    chunk_id = 0
    for ri, (t0, fs, n) in enumerate(runs):
        dt = 1.0 / fs
        if fs not in taps:
            taps[fs] = lowpass_taps(min(0.49, a.rx_bw / (2 * fs)))
        h = taps[fs]
        # lines whose 0H falls in this run
        T = vid.T
        x0 = t0 / T + line0
        x1 = (t0 + n * dt) / T + line0
        for L in range(int(math.ceil(x0)), int(math.ceil(x1))):
            t_0h = (L - line0) * T
            p = pos + (t_0h - t0) * fs
            field, row = vid.line_info(L)
            nmod = L % std["nl"]
            truth_lines.append([round(p, 4), int(nmod), int(L // std["nl"]) * 2 + int(field), int(field), int(row),
                                int(vid.htype[2 * nmod]), ri])
        for c0 in range(0, n, CH):
            c1 = min(n, c0 + CH)
            k = np.arange(c0, c1 + 1, dtype=np.float64)
            t = t0 + k * dt                                # sample times, one extra for the phase step
            tm = t[:-1] + 0.5 * dt
            f = BLANK_HZ + HZ_PER_IRE * vid.ire(tm)
            dphi = 2 * np.pi * f * dt
            ph = phase + np.concatenate(([0.0], np.cumsum(dphi[:-1])))
            phase = float(ph[-1] + dphi[-1]) % (2 * np.pi)
            ts = t[:-1]
            st = scan_state(ts)
            cols = []
            for i, lp in enumerate(lanes):
                knee = a.knee
                lvl_db = fade_db(i, ts) + np.where(st == ST_LOW, -a.scan_low_db, 0.0)
                amp = lp["level"] * 10 ** (lvl_db / 20.0) * np.where(st == ST_DEAD, 0.0, 1.0)
                z = amp * np.exp(1j * (ph + carrier[i] + click_phase(i, ts)))
                # receiver noise: fixed absolute level, set by C/N at the lane's nominal level, in rx_bw
                nvar = lp["level"] ** 2 / 10 ** (lp["cn"] / 10.0) * min(1.0, fs / a.rx_bw)
                zn = z + math.sqrt(nvar) * filtered_noise(i, 0, len(ts), h, chunk_id)
                # overload grows with the instantaneous input level (fades and scan states included): the
                # quadrature breaks (extra phase / amplitude imbalance) and intermodulation adds noise that
                # follows the signal, C/N_ov = ov_cn - ov_cn_slope * dB over the knee
                inst = lp["level"] * 10 ** (lvl_db / 20.0)
                ex_ph = np.zeros(len(ts))
                ex_amp = np.zeros(len(ts))
                ovl = (inst > knee) & (st != ST_DEAD)
                if np.any(ovl):
                    over_db = 20 * np.log10(np.maximum(inst, 1e-9) / knee)
                    ex_ph = np.where(ovl, np.minimum(64.0, a.ov_phase + a.ov_phase_slope * over_db), 0.0)
                    ex_amp = np.where(ovl, 0.5 + 0.2 * over_db, 0.0)
                    cn_ov = a.ov_cn - a.ov_cn_slope * over_db
                    imd = np.where(ovl, amp * 10 ** (-cn_ov / 20.0), 0.0) * math.sqrt(min(1.0, fs / a.rx_bw))
                    zn = zn + imd * filtered_noise(i, 1, len(ts), h, chunk_id)
                ph_e = np.radians(lp["iq_phase"] + ex_ph)
                g_e = 10 ** ((lp["iq_amp"] + ex_amp) / 20.0)
                I = zn.real
                Q = g_e * (zn.imag * np.cos(ph_e) + zn.real * np.sin(ph_e))   # Q branch with gain/phase error
                if np.any(ovl):
                    # soft compression of each ADC component (tanh, then the hard rail at 2047)
                    K = a.ov_compress
                    I = np.where(ovl, K * np.tanh(I / K), I)
                    Q = np.where(ovl, K * np.tanh(Q / K), Q)
                I = I + lp["dc"][0]
                Q = Q + lp["dc"][1]
                cols.append(np.clip(np.round(I), -2047, 2047))
                cols.append(np.clip(np.round(Q), -2047, 2047))
                # lane state per 1 ms (sampled at each ms boundary inside this chunk)
                ms0 = int(math.ceil(ts[0] * 1000))
                ms1 = int(math.floor(ts[-1] * 1000))
                for ms in range(ms0, ms1 + 1):
                    j = min(len(ts) - 1, int(round((ms / 1000.0 - ts[0]) * fs)))
                    # the truth is the state actually applied to the samples: a dead lane has no carrier (level_db null)
                    # and is never overloaded; overload is the same predicate that drives the sample path
                    dead = bool(st[j] == ST_DEAD)
                    lane_ms[i].append([ms, int(st[j]), None if dead else round(float(lvl_db[j]), 2), int(bool(ovl[j]))])
            out[pos + c0: pos + c1] = np.stack(cols, axis=1).astype(np.int16)
            chunk_id += 1
        pos += n
        phase = float(rng.uniform(0, 2 * np.pi)) if ri + 1 < len(runs) else phase   # a time jump breaks phase
    # excuse lines that touch a run boundary (hole or rate switch)
    bounds = []
    p = 0
    for (_, fs, n) in runs:
        p += n
        bounds.append(p)
    for tl in truth_lines:
        L = std["nl"]
        fs = runs[tl[6]][1]
        span = fs / std["fh"]
        tl.append(int(any(-span < b - tl[0] < 2 * span for b in bounds[:-1])))
    return out, dict(line0=line0, runs=runs, holes=holes, lines=truth_lines, lane_ms=lane_ms, lanes=lanes,
                     carrier=carrier, clicks=[[round(float(x), 9) for x in c[0]] for c in clicks])


def fs_value(text):
    """--fs: 'switch' or one of the two documented sample rates; a clear argparse error instead of a later
    traceback (float('banana')), a divide by zero (--fs 0) or an empty file (--fs -3)."""
    if text == "switch":
        return text
    try:
        v = float(text)
    except ValueError:
        v = float("nan")
    if not math.isfinite(v) or v not in (15.36e6, 30.72e6):
        raise argparse.ArgumentTypeError(f"expected 15.36e6, 30.72e6 or switch, got {text!r}")
    return text


def seconds_value(text):
    """--duration / --switch-s: a positive finite number of seconds (--switch-s 0 would loop forever in
    build_timeline, --duration 0 or negative leaves nothing to generate)."""
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a positive number of seconds, got {text!r}") from None
    if not math.isfinite(v) or v <= 0.0:
        raise argparse.ArgumentTypeError(f"expected a positive number of seconds, got {text!r}")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--standard", choices=list(STANDARDS), default="ntsc")
    ap.add_argument("--pattern", choices=["gray", "bars"], default="gray")
    ap.add_argument("--layout", choices=["single", "pair"], default="single")
    ap.add_argument("--fs", type=fs_value, default="15.36e6", help="15.36e6, 30.72e6 or switch")
    ap.add_argument("--switch-s", type=seconds_value, default=0.25)
    ap.add_argument("--duration", type=seconds_value, default=167936 / 15.36e6,
                    help="seconds (default: a 10.93 ms snapshot)")
    ap.add_argument("--start-line", type=float, default=None, help="frame line at t=0 (default random)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--ppm", type=float, default=0.0, help="source line-rate error")
    for ln, lvl, dc in (("a", 1150.0, "-40,10"), ("b", 1150.0, "10,-30")):
        ap.add_argument(f"--level-{ln}", type=float, default=lvl, help="lane input rms, sqrt(mean|z|^2), ADC counts")
        ap.add_argument(f"--cn-{ln}", type=float, default=14.5, help="C/N in the receive bandwidth, dB")
        ap.add_argument(f"--iq-amp-{ln}", type=float, default=0.1, help="static I/Q amplitude imbalance, dB")
        ap.add_argument(f"--iq-phase-{ln}", type=float, default=0.9, help="static I/Q phase imbalance, degrees")
        ap.add_argument(f"--dc-{ln}", default=dc, help="DC I,Q in ADC counts")
    ap.add_argument("--knee", type=float, default=1300.0, help="input rms above which the lane overloads")
    ap.add_argument("--ov-phase", type=float, default=18.0, help="phase imbalance added at the knee, deg")
    ap.add_argument("--ov-phase-slope", type=float, default=4.0, help="more phase imbalance per dB over the knee")
    ap.add_argument("--ov-compress", type=float, default=2000.0, help="tanh scale of the ADC compression, counts")
    ap.add_argument("--ov-cn", type=float, default=11.0, help="C/N of the intermodulation noise at the knee, dB")
    ap.add_argument("--ov-cn-slope", type=float, default=2.0, help="C/N lost per dB over the knee")
    ap.add_argument("--rx-bw", type=float, default=14e6, help="receive (noise) bandwidth, Hz")
    ap.add_argument("--clicks", type=float, default=0.0, help="explicit FM clicks per second per lane")
    ap.add_argument("--fades", type=float, default=0.0, help="fade rate, Hz (0 = off)")
    ap.add_argument("--fade-depth", type=float, default=10.0, help="fade depth, dB")
    ap.add_argument("--holes", type=int, default=0, help="number of dropped-sample holes")
    ap.add_argument("--hole-min", type=int, default=256)
    ap.add_argument("--hole-max", type=int, default=8192)
    ap.add_argument("--scan", action="store_true", help="stock scan cycle: high/low/dead 40/20/40 %%")
    ap.add_argument("--scan-period", type=float, default=0.5)
    ap.add_argument("--scan-low-db", type=float, default=12.0)
    a = ap.parse_args(argv)
    # issue #286: wrong option values used to crash deep in generate() with a Python error that does not name the
    # option; reject them here at read time with the tool's usual short message (exit 2), like --start-line does.
    for name, example in (("dc_a", "-40,10"), ("dc_b", "10,-30")):
        parts = getattr(a, name).split(",")
        good = len(parts) == 2
        if good:
            try:
                float(parts[0])
                float(parts[1])
            except ValueError:
                good = False
        if not good:
            ap.error("--%s needs two numbers (DC I,Q), like %s" % (name.replace("_", "-"), example))
    if a.fs != "switch":
        try:
            positive_fs = float(a.fs) > 0
        except ValueError:
            positive_fs = False
        if not positive_fs:
            ap.error("--fs must be 'switch' or a positive number, like 15.36e6")
    if a.duration <= 0:
        ap.error("--duration must be a positive number of seconds, like 0.01")
    data, tr = generate(a)
    # explicit little endian, whatever the host byte order is (the int16 format documented in demod/data/README.md)
    data.astype("<i2").tofile(a.out)
    s = STANDARDS[a.standard]
    truth = {
        "generator": "demod/synth/gen_iq.py", "args": {k: v for k, v in vars(a).items() if k != "out"},
        "file": os.path.basename(a.out), "layout": a.layout, "samples": int(len(data)),
        "standard": a.standard, "line_rate_hz": s["fh"] * (1 + a.ppm * 1e-6), "field_lines": s["nl"] / 2,
        "first_active": s["first_active"], "rows": s["rows"], "start_line": tr["line0"],
        "levels": {"blank_hz": BLANK_HZ, "hz_per_ire": HZ_PER_IRE, "tip_rad_15m36": TIP_RAD,
                   "blank_rad_15m36": BLANK_RAD},
        "runs": [{"t_s": t, "fs": fs, "first_sample": int(sum(r[2] for r in tr["runs"][:i])), "samples": n}
                 for i, (t, fs, n) in enumerate(tr["runs"])],
        "holes": tr["holes"],
        "lines_columns": ["sync_0h_sample", "frame_line", "field_abs", "field", "row", "half_type", "run", "excused"],
        "lines_note": "sync_0h_sample = sample position of the 50 % point of the sync leading edge (0H); on the FM "
                      "discriminator index d[k] = arg(z[k+1] conj z[k]) the same edge is at sync_0h_sample - 0.5. "
                      "row = -1 for lines that are not active rows; half_type 0 normal line, 2 eq, 3 broad; "
                      "excused = 1 for lines that touch a hole or a rate switch.",
        "lines": tr["lines"],
        "lane_state_legend": {"state": {"0": "high", "1": "low", "2": "dead"}, "columns": ["ms", "state",
                                                                                        "level_db", "overload"],
                              "note": "level_db = carrier level relative to the lane's nominal level as applied "
                                      "(fade + scan low); null when dead (carrier switched off, noise and DC only). "
                                      "overload = 1 exactly when the overload transfer (phase/amplitude error, "
                                      "intermodulation, compression) was applied to that sample; never in dead."},
        "lanes": [dict(p, carrier_rad=c, overloaded_at_nominal=p["level"] > a.knee,
                       clicks_t_s=ck, state_per_ms=ms)
                  for p, c, ms, ck in zip(tr["lanes"], tr["carrier"], tr["lane_ms"], tr["clicks"])],
    }
    with open(a.out + ".json", "w") as f:
        json.dump(truth, f, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
