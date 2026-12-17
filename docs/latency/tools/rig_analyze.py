# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glass-to-glass rig analysis (stimulus light -> drone camera -> goggles -> eyepiece light).

  python -P rig_analyze.py wav  rec.wav [--stim 0 --eye 1] [--mono-mix]
  python -P rig_analyze.py video clip.mp4 --stim x,y,w,h --eye x,y,w,h [--fps 240]
  python -P rig_analyze.py lat  lat.bin [lat_watch.csv]     (daemon stamp dump, see lat_stamp.h)
  python -P rig_analyze.py selftest
  python -P rig_analyze.py loop writer.log probe.log [--hold-ms H] [--panel-us P] [--field-us 20000] [--copy-ms 0.05]
                                 [--json out.json]   (goggles loop test: sdr_plane_out --flip / --probe logs)
  python -P rig_analyze.py loopselftest              (synthetic logs: mean within 0.2 ms, echo +10 ms, no-dither control)

wav: ch "stim" = photodiode on the stimulus spot the drone camera sees (or the LED drive),
     ch "eye"  = photodiode on the goggles eyepiece. Any 44.1/48/96/192 kHz card works (21 us at 48k).
     --mono-mix: one mic input, stimulus diode wired reversed (negative steps), eyepiece positive.
     For each stimulus edge (both polarities) reports eyepiece "onset" (first change; biased late by
     +0.5 ms for a global-emission step and +3 ms for a 10 ms rolling ramp, so it is indicative only; 4 sigma above
     the pre-edge noise) and 'mid' (50 % of the step = half-frame for a rolling OLED), plus the
     eyepiece flicker frequency (100 Hz -> panel at 100 Hz, 60 Hz -> 60 Hz timing).
video: per-frame mean brightness in the two ROIs; transition = 50 % crossing with linear
       sub-frame interpolation. Put both ROIs on the SAME image rows (rolling shutter of the
       recording camera skews rows by up to one frame period).
"""
import json
import subprocess
import sys

import numpy as np


def edges(sig, fs, min_gap_s=0.08, frac=0.5):
    """Indices where sig crosses between its low and high level (hysteresis), polarity +/-1."""
    lo, hi = np.percentile(sig, 5), np.percentile(sig, 95)
    th_hi, th_lo = lo + (hi - lo) * 0.6, lo + (hi - lo) * 0.4
    state = sig[0] > (lo + hi) / 2
    out, last = [], -10 ** 9
    for i in range(1, len(sig)):
        if not state and sig[i] > th_hi:
            state = True
            j = i
            while j > 0 and sig[j] > lo + (hi - lo) * frac:
                j -= 1
            if j - last > min_gap_s * fs:
                out.append((j, +1)); last = j
        elif state and sig[i] < th_lo:
            state = False
            j = i
            while j > 0 and sig[j] < lo + (hi - lo) * frac:
                j -= 1
            if j - last > min_gap_s * fs:
                out.append((j, -1)); last = j
    return out


def period_filter(eye, fs, flick):
    """Centered boxcar of exactly one display refresh period: removes OLED PWM ripple and all its
    harmonics with zero phase, so the 50 % point of a step or a scan ramp is not shifted.
    The filtered signal starts rising half a period before the true onset (corrected below)."""
    per = 1.0 / flick if 45 < flick < 130 else 0.001
    k = max(1, int(round(per * fs)))
    return np.convolve(eye, np.ones(k) / k, mode="same"), per


def eye_response(eyef, fs, i0, pol, per, win_s=0.25, pre_s=0.03):
    lead = int(per * fs)
    pre = eyef[max(0, i0 - int(pre_s * fs) - lead):max(0, i0 - lead)]
    post = eyef[i0 - lead // 2:i0 + int(win_s * fs)] if i0 >= lead // 2 else None
    if post is None or len(pre) < 10 or len(post) < 10:
        return None
    base, sd = np.median(pre), np.std(pre) + 1e-12
    d = (post - base) * pol
    final = np.percentile(d[int(0.6 * len(d)):], 50)
    if final <= 6 * sd:
        return None
    off = -(lead // 2)
    on = (np.argmax(d > max(4 * sd, 0.05 * final)) + off) / fs + per / 2   # boxcar lead corrected
    mid = (np.argmax(d > 0.5 * final) + off) / fs
    return on * 1e3, mid * 1e3


def summarize(name, a):
    a = np.asarray(a)
    if len(a) == 0:
        print("%-10s no samples" % name)
        return {}
    r = dict(n=int(len(a)), min=float(a.min()), mean=float(a.mean()), median=float(np.median(a)),
             p95=float(np.percentile(a, 95)), max=float(a.max()), sd=float(a.std()))
    print("%-10s n=%4d  min %6.2f  mean %6.2f  median %6.2f  p95 %6.2f  max %6.2f  sd %5.2f ms" % (
        name, r["n"], r["min"], r["mean"], r["median"], r["p95"], r["max"], r["sd"]))
    return r


def flicker_hz(eye, fs):
    x = eye - np.mean(eye)
    n = min(len(x), int(fs * 4))
    f = np.fft.rfftfreq(n, 1 / fs)
    s = np.abs(np.fft.rfft(x[:n] * np.hanning(n)))
    band = (f > 30) & (f < 400)
    return float(f[band][np.argmax(s[band])])


def analyze_wav(path, stim_ch=0, eye_ch=1, mono_mix=False):
    import wave
    w = wave.open(path, "rb")
    fs, nch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
    raw = w.readframes(w.getnframes())
    dt = {2: np.int16, 4: np.int32}[sw]
    x = np.frombuffer(raw, dtype=dt).astype(np.float64).reshape(-1, nch)
    if mono_mix:
        m = x[:, 0]
        stim, eye = np.minimum(m - np.median(m), 0) * -1, np.maximum(m - np.median(m), 0)
    else:
        stim, eye = x[:, stim_ch], x[:, eye_ch]
    fl = flicker_hz(eye, fs)
    eyef, per = period_filter(eye, fs, fl)
    on, mid = [], []
    for i0, pol in edges(stim, fs):
        r = eye_response(eyef, fs, i0, pol, per)
        if r:
            on.append(r[0]); mid.append(r[1])
    print("fs=%d Hz, eyepiece flicker peak %.1f Hz (filter %.2f ms)" % (fs, fl, per * 1e3))
    return dict(onset=summarize("onset", on), mid=summarize("mid(50%)", mid))


def roi_series(path, roi, fps=None):
    x, y, w, h = roi
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-vf", "crop=%d:%d:%d:%d,format=gray" % (w, h, x, y),
           "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, h * w).mean(axis=1)
    if fps is None:
        pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                             "stream=r_frame_rate", "-of", "json", path], capture_output=True, check=True)
        n, d = json.loads(pr.stdout)["streams"][0]["r_frame_rate"].split("/")
        fps = float(n) / float(d)
    return a, fps


def crossings(a, frac=0.5):
    """Sub-frame times (in frames) of level transitions, with polarity."""
    lo, hi = np.percentile(a, 5), np.percentile(a, 95)
    th = lo + (hi - lo) * frac
    s = a > th
    out = []
    for i in np.nonzero(s[1:] != s[:-1])[0]:
        t = i + (th - a[i]) / (a[i + 1] - a[i])
        out.append((t, 1 if s[i + 1] else -1))
    return out


def analyze_video(path, stim_roi, eye_roi, fps=None):
    s, fps = roi_series(path, stim_roi, fps)
    e, _ = roi_series(path, eye_roi, fps)
    cs, ce = crossings(s), crossings(e)
    lat = []
    j = 0
    for t, pol in cs:
        while j < len(ce) and ce[j][0] < t:
            j += 1
        k = j
        while k < len(ce) and ce[k][1] != pol:
            k += 1
        if k < len(ce) and (ce[k][0] - t) / fps < 0.3:
            lat.append((ce[k][0] - t) / fps * 1e3)
    print("fps=%.3f (1 frame = %.2f ms)" % (fps, 1e3 / fps))
    return summarize("g2g", lat)


def analyze_lat(path, watch_csv=None):
    d = open(path, "rb").read()
    n, hz = np.frombuffer(d[8:16], np.uint32)
    rec = np.frombuffer(d[16:16 + 16 * int(n)], dtype=[("cnt", "<u8"), ("ss", "<u4"), ("arg", "<u4")])
    st, seq = rec["ss"] >> 24, rec["ss"] & 0xFFFFFF
    t = rec["cnt"].astype(np.float64) / float(hz) * 1e3
    names = {1: "req_out", 2: "rsp_hdr", 3: "usb_done", 4: "legacy", 5: "decode", 6: "rename", 7: "flash_set",
             8: "flash_seen"}
    by = {}
    for s_, q_, t_ in zip(st, seq, t):
        by.setdefault(int(q_), {})[names.get(int(s_), str(int(s_)))] = t_
    pairs = [("req_out", "rsp_hdr"), ("rsp_hdr", "usb_done"), ("usb_done", "legacy"), ("legacy", "decode"),
             ("decode", "rename"), ("req_out", "rename")]
    for a, b in pairs:
        summarize("%s>%s" % (a[:6], b[:6]), [v[b] - v[a] for v in by.values() if a in v and b in v])
    fl = [(v["flash_seen"] - v["flash_set"]) for v in by.values() if "flash_set" in v and "flash_seen" in v]
    summarize("loop", fl)
    if watch_csv:
        w = np.genfromtxt(watch_csv, delimiter=",", comments="#", dtype=None, names=True, encoding="ascii")
        tw = w["cnt"].astype(np.float64) / float(hz) * 1e3
        pub = tw[w["event"] == "published"]
        opn = tw[w["event"] == "open"]
        idx = np.searchsorted(opn, pub)
        ok = idx < len(opn)
        summarize("pub>modopen", opn[idx[ok]] - pub[ok])


def selftest():
    rng = np.random.default_rng(7)
    fs = 48000
    dur = 30.0
    n = int(fs * dur)
    t = np.arange(n) / fs
    stim = np.zeros(n)
    eye = np.zeros(n)
    true = []
    tt = 0.2
    level = 0
    while tt < dur - 0.5:
        level ^= 1
        i = int(tt * fs)
        stim[i:] = level
        lat = 0.010 + rng.uniform(0, 1 / 59.94)            # 10 ms + camera sampling phase
        true.append(lat * 1e3)                              # ramp start; mid of the 10 ms ramp = +5 ms
        j = int((tt + lat) * fs)
        ramp = np.clip((t[j:] - t[j]) / 0.010, 0, 1)
        eye[j:] = (1 - level) + (2 * level - 1) * ramp if True else 0
        tt += rng.uniform(0.15, 0.35)
    pwm = (np.sin(2 * np.pi * 100 * t) > -0.6).astype(float)  # 100 Hz OLED duty
    eye = eye * pwm + rng.normal(0, 0.01, n)
    stim = stim + rng.normal(0, 0.01, n)
    fl = flicker_hz(eye, fs)
    eyef, per = period_filter(eye, fs, fl)
    on, mid = [], []
    for i0, pol in edges(stim, fs):
        r = eye_response(eyef, fs, i0, pol, per)
        if r:
            on.append(r[0]); mid.append(r[1])
    print("selftest: %d edges, truth mean(onset) %.2f ms, mean(mid) %.2f ms" % (
        len(true), np.mean(true), np.mean(true) + 5))
    summarize("onset", on)
    summarize("mid(50%)", mid)
    print("flicker %.1f Hz (expect 100)" % fl)


# ---------------------------------------------------------------- loop: glass-to-glass loop test (2026-12-09)
# The drone camera looks into the goggles eyepiece. sdr_plane_out --flip logs 'flip k: mono T0 us pol +-1 written D us'
# (CLOCK_MONOTONIC, A55); the rows probe (sdr_plane_out --probe, read-only on the decoder's shm rows) logs
# 'probe k: mono T1 us rows a-b ... pol +-1 ...[ cal]' and 'probe hole: mono A us to B us'. Same clock, so the loop
# latency of a flip is T1 - T0 (display wait + camera + radio + M7 + USB + daemon + decoder; the writer's own
# row-to-plane copy is not in the loop: --copy-ms adds it back for a glass-to-glass estimate).
# Design: research/ecosystem-2026-12-09/verify-market.md 5.2-5.4 (private repo). Statistics: n, min, p5, median,
# mean (bootstrap 95 % CI), 10 % trimmed mean, p95 (CI), p99, max, for all flips and for flips no hole touched;
# timeouts (no probe event within HOLD) are counted, not averaged; flip phase uniformity against the camera field
# and the panel period (chi-square, 10 bins; the dither must make both uniform); genlock what-if: flips binned by
# the camera-panel relative phase (beat |f_panel - k f_field|, 12.5 s for 100.08 Hz / PAL), best bin mean.
import re
import bisect

RE_FLIP = re.compile(r"flip (\d+): mono (\d+) us pol ([+-]?\d+) written (\d+) us")
RE_PROBE = re.compile(r"probe (\d+): mono (\d+) us rows (\d+)-\d+ .*?pol ([+-]?\d+)[^\n]*?( cal)?$", re.M)
RE_HOLE = re.compile(r"probe hole: mono (\d+) us to (\d+) us")
RE_HOLD = re.compile(r"flip: hold (\d+) ms")
RE_PANEL = re.compile(r"period (\d+) us")


def loop_parse(wtext, ptext):
    flips = [(int(k), int(t), int(p), int(d)) for k, t, p, d in RE_FLIP.findall(wtext)]
    probes = [(int(t), int(p), int(r), bool(c)) for _, t, r, p, c in RE_PROBE.findall(ptext)]
    holes = [(int(a), int(b)) for a, b in RE_HOLE.findall(ptext)]
    m = RE_HOLD.search(wtext)
    hold = int(m.group(1)) * 1000 if m else 150000
    m = re.search(r"panel: [^\n]*?period (\d+) us", wtext)
    return sorted(flips, key=lambda f: f[1]), sorted(probes), sorted(holes), hold, int(m.group(1)) if m else None


def loop_pair(flips, probes, holes, hold_us, floor_us=0):
    """per flip: (T0, latency_ms or None for a timeout, hole_hit, cal, row, mirrored). The probe polarity is the flip
    polarity times one sign for the whole run (the camera may see the eyepiece mirrored): majority of first events.
    floor_us (round 8): events earlier than T0 + floor are not a response (camera + receiver cannot be that fast)."""
    pt = [p[0] for p in probes]
    win = []
    for i, (_, t0, pol, _) in enumerate(flips):
        end = t0 + hold_us
        if i + 1 < len(flips):
            end = min(end, flips[i + 1][1])
        a = bisect.bisect_left(pt, t0 + floor_us) if floor_us > 0 else bisect.bisect_right(pt, t0)
        win.append((t0, end, pol, probes[a:max(a, bisect.bisect_left(pt, end))]))
    votes = sum(c[0][1] * pol for _, _, pol, c in win if c)
    sgn = 1 if votes >= 0 else -1
    out = []
    for t0, end, pol, c in win:
        m = next((p for p in c if p[1] == sgn * pol), None)
        t1 = m[0] if m else end
        hit = any(a < t1 and b > t0 for a, b in holes)
        out.append((t0, (m[0] - t0) / 1e3 if m else None, hit, bool(m and m[3]), m[2] if m else -1, sgn < 0))
    return out


def boot_ci(a, f, B=2000, seed=1):
    rng = np.random.default_rng(seed)
    v = np.array([f(a[rng.integers(0, len(a), len(a))]) for _ in range(B)])
    return float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))


def tmean(a, frac=0.10):
    s = np.sort(a)
    k = int(len(s) * frac)
    return float(s[k:len(s) - k].mean()) if len(s) > 2 * k else float("nan")


def loop_stats(name, a):
    a = np.asarray(a, float)
    if len(a) == 0:
        print("%-22s no samples" % name)
        return {}
    p95 = lambda x: np.percentile(x, 95)
    r = dict(n=len(a), min=a.min(), p5=np.percentile(a, 5), median=np.median(a), mean=a.mean(), mean_ci=boot_ci(a, np.mean),
             tmean10=tmean(a), p95=p95(a), p95_ci=boot_ci(a, p95), p99=np.percentile(a, 99), max=a.max())
    r = {k: (tuple(float(x) for x in v) if isinstance(v, tuple) else float(v)) for k, v in r.items()}
    print("%-22s n=%4d min %6.2f p5 %6.2f median %6.2f mean %6.2f [%.2f, %.2f] tmean10 %6.2f p95 %6.2f [%.2f, %.2f] "
          "p99 %6.2f max %6.2f ms" % (name, r["n"], r["min"], r["p5"], r["median"], r["mean"], *r["mean_ci"],
                                      r["tmean10"], r["p95"], *r["p95_ci"], r["p99"], r["max"]))
    return r


def phase_uniform(t_us, period_us, bins=10):
    """chi-square of the flip phase in [0, period) over 10 bins; uniform if chi2 < 27.88 (dof 9, p = 0.001)"""
    ph = (np.asarray(t_us, float) % period_us) / period_us
    o = np.histogram(ph, bins=bins, range=(0, 1))[0]
    e = len(ph) / bins
    chi2 = float(((o - e) ** 2 / e).sum()) if e > 0 else float("nan")
    return chi2, chi2 < 27.88


def _sched(F, FP, ET, EP, hold, floor_us):
    """one flip schedule (sorted times F, polarities FP) against the probe events (ET, EP): the first event in
    [t0 + floor, min(t0 + hold, next flip)) of each flip. Returns (vote, n_vote, latencies ms of the first event of
    the majority polarity)."""
    nxt = np.append(F[1:], np.inf)
    a = np.searchsorted(ET, F + floor_us, side="left")
    b = np.maximum(a, np.searchsorted(ET, np.minimum(F + hold, nxt), side="left"))
    has = b > a
    vote = int(np.sum(EP[a[has]] * FP[has]))
    sgn = 1 if vote >= 0 else -1
    lat = []
    for i in np.flatnonzero(has):
        j = np.flatnonzero(EP[a[i]:b[i]] * FP[i] == sgn)
        if len(j):
            lat.append((ET[a[i] + j[0]] - F[i]) / 1e3)
    return vote, int(has.sum()), np.array(lat)


def _psth(F, FP, ET, EP, hold, nb, bin_us):
    """events (any order) within min(hold, next flip) after each flip: counts per bin, row 0 = same polarity as the
    flip, row 1 = opposite polarity"""
    nxt = np.append(F[1:], np.inf)
    a = np.searchsorted(ET, F, side="left")
    b = np.maximum(a, np.searchsorted(ET, np.minimum(F + hold, nxt), side="left"))
    idx = np.concatenate([np.arange(x, y) for x, y in zip(a, b)] or [np.zeros(0, int)]).astype(int)
    fi = np.repeat(np.arange(len(F)), b - a)
    rel, rp = ET[idx] - F[fi], EP[idx] * FP[fi]
    H = np.zeros((2, nb))
    for k, m in enumerate((rp > 0, rp < 0)):
        H[k] = np.histogram(rel[m], bins=nb, range=(0, nb * bin_us))[0]
    return H


def loop_gate(flips, probes, hold, floor_ms=4.5, n_null=40, bin_ms=1.0, win_ms=20.0, epf=(0.6, 1.6), pol_sigma=3.0,
              share=0.25, null_z=3.0, seed=11):
    """causality gate (round 8, after window 2 where a pure-noise probe gave a 47.5 ms median). All must pass:
    polarity: |vote of the first events after the floor| >= pol_sigma * sqrt(n);
    events/flip: probe transitions between the first flip and the last flip + hold, per flip, within epf;
    psth: the largest excess (either polarity, any win_ms window starting at or after the floor) over the mean of
      n_null time-shifted schedules beats every shifted schedule's own largest excess (look-elsewhere: the null takes
      the same max) and is >= share of the flips;
    null: the real median latency is below every shifted schedule's median (rank p < 1 / (n_null + 1); z printed only:
      the null medians scatter with the event rate, a z limit failed a true 27 ms response);
    floor: no excess of same-sign events before the floor (z < 5 or < 10 % of the flips; a "response" faster than the
      camera is an artefact). Shifted schedule = the flip times moved by U(0.3, 3 s) (+-), circular over the run, so
      hold/dither statistics stay and any causal link breaks (needs dithered flips; a fixed 2 Hz schedule realigns)."""
    g = dict(floor_ms=floor_ms, n_null=n_null)
    if len(flips) < 10 or len(probes) < 5:
        g.update(response=False, failed=["too few flips/events"], flips=len(flips), events=len(probes))
        return g
    F = np.array([f[1] for f in flips], float)
    FP = np.array([f[2] for f in flips], float)
    ET = np.array([p[0] for p in probes], float)
    EP = np.array([p[1] for p in probes], float)
    fl = floor_ms * 1e3
    nb, bu, W = int(round(hold / (bin_ms * 1e3))), bin_ms * 1e3, int(round(win_ms / bin_ms))
    f0 = int(np.ceil(floor_ms / bin_ms))
    vote, nv, lat = _sched(F, FP, ET, EP, hold, fl)
    H = _psth(F, FP, ET, EP, hold, nb, bu)
    lo, hi = min(ET[0], F[0]), max(ET[-1], F[-1] + hold)
    rng = np.random.default_rng(seed)
    Hn, med_n = [], []
    for k in range(n_null):
        s = rng.uniform(0.3e6, 3e6) * (1 if k % 2 else -1)
        Fk = lo + np.mod(F - lo + s, hi - lo)
        o = np.argsort(Fk)
        _, _, lk = _sched(Fk[o], FP[o], ET, EP, hold, fl)
        med_n.append(np.median(lk) if len(lk) else np.nan)
        Hn.append(_psth(Fk[o], FP[o], ET, EP, hold, nb, bu))
    Hn = np.array(Hn)
    M = Hn.mean(0)
    cs = lambda h: np.array([[h[p, s:s + W].sum() for s in range(f0, nb - W + 1)] for p in (0, 1)])
    Cm = cs(M)
    ex = cs(H) - Cm
    p_best, s_best = np.unravel_index(int(np.argmax(ex)), ex.shape)
    e_real = float(ex[p_best, s_best])
    e_null = np.array([float((cs(h) - Cm).max()) for h in Hn])
    p_psth = (1 + int(np.sum(e_null >= e_real))) / (n_null + 1.0)
    pre = float(H[p_best, :f0].sum()); pre_m = float(M[p_best, :f0].sum())
    pre_z = (pre - pre_m) / np.sqrt(max(pre_m, 1.0))
    n_ev = int(np.sum((ET >= F[0]) & (ET < F[-1] + hold)))
    med_n = np.array([m for m in med_n if np.isfinite(m)])
    med = float(np.median(lat)) if len(lat) else float("nan")
    z = (float(med_n.mean()) - med) / max(float(med_n.std()), 0.5) if len(med_n) and len(lat) else float("nan")
    g.update(flips=len(F), events=n_ev, events_per_flip=n_ev / len(F), epf_range=list(epf),
             vote=vote, n_vote=nv, vote_limit=pol_sigma * np.sqrt(max(nv, 1)),
             psth_excess=e_real, psth_share=e_real / len(F), psth_pol="same" if p_best == 0 else "opposite",
             psth_ms=[(f0 + s_best) * bin_ms, (f0 + s_best + W) * bin_ms], psth_null_max=float(e_null.max()),
             psth_p=p_psth, pre_floor=pre, pre_floor_null=pre_m, pre_floor_z=float(pre_z),
             median=med, null_median_mean=float(med_n.mean()) if len(med_n) else float("nan"),
             null_median_sd=float(med_n.std()) if len(med_n) else float("nan"), null_z=float(z),
             null_median_min=float(med_n.min()) if len(med_n) else float("nan"))
    ok = dict(polarity=abs(vote) >= g["vote_limit"],
              events_per_flip=epf[0] <= g["events_per_flip"] <= epf[1],
              psth=e_real > g["psth_null_max"] and g["psth_share"] >= share,
              null=bool(len(med_n) and len(lat) and med < float(med_n.min())),
              floor=not (pre_z >= 5 and pre - pre_m >= 0.1 * len(F)))
    g["pass"] = ok
    g["failed"] = [k for k, v in ok.items() if not v]
    g["response"] = not g["failed"]
    return g


def print_gate(g):
    if "vote" not in g:
        print("gate: %s" % ", ".join(g["failed"]))
        return
    P = lambda k: "pass" if g["pass"][k] else "FAIL"
    print("gate polarity: first-event vote %+d of %d windows, limit |vote| >= %.0f (3 sqrt n): %s" % (
        g["vote"], g["n_vote"], g["vote_limit"], P("polarity")))
    print("gate events/flip: %d events / %d flips = %.2f, range %.1f-%.1f: %s" % (
        g["events"], g["flips"], g["events_per_flip"], g["epf_range"][0], g["epf_range"][1], P("events_per_flip")))
    print("gate psth: best excess %.1f events (%.1f %% of flips) %s polarity %.0f-%.0f ms after the flip; %d shifted "
          "schedules' best excess max %.1f (p %.3f), need > that and >= 25 %%: %s" % (
              g["psth_excess"], 100 * g["psth_share"], g["psth_pol"], g["psth_ms"][0], g["psth_ms"][1], g["n_null"],
              g["psth_null_max"], g["psth_p"], P("psth")))
    print("gate null: median %.2f ms vs %d shifted schedules %.2f +- %.2f ms, min %.2f (z %.1f), need < min: %s" % (
        g["median"], g["n_null"], g["null_median_mean"], g["null_median_sd"], g["null_median_min"], g["null_z"],
        P("null")))
    print("gate floor %.1f ms: %.0f events before the floor vs %.1f shifted (z %.1f): %s" % (
        g["floor_ms"], g["pre_floor"], g["pre_floor_null"], g["pre_floor_z"], P("floor")))


def analyze_loop(wtext, ptext, hold_ms=None, panel_us=None, field_us=20000.0, line_us=64.0, lines_field=312.5,
                 copy_ms=0.05, quiet=False, floor_ms=4.5, n_null=40, epf=(0.6, 1.6), ungated=False):
    flips, probes, holes, hold, panel_log = loop_parse(wtext, ptext)
    hold = int(hold_ms * 1000) if hold_ms else hold
    P = float(panel_us or panel_log or 9992)
    pr = loop_pair(flips, probes, holes, hold, floor_ms * 1e3)
    gate = loop_gate(flips, probes, hold, floor_ms=floor_ms, n_null=n_null, epf=epf)
    ok = [x for x in pr if x[1] is not None and not x[3]]           # calibration (cal) flips are not averaged
    lat = np.array([x[1] for x in ok])
    clean = np.array([x[1] for x in ok if not x[2]])
    frame = np.array([x[1] + ((lines_field - x[4]) * line_us) / 1e3 for x in ok])   # field-end variant (juliensnz)
    res = dict(flips=len(flips), probes=len(probes), paired=len(ok), cal=sum(1 for x in pr if x[3]),
               timeouts=sum(1 for x in pr if x[1] is None), hole_hit=sum(1 for x in ok if x[2]), holes=len(holes),
               mirrored=bool(pr and pr[0][5]), hold_ms=hold / 1e3, panel_us=P)
    t0 = [x[0] for x in pr]
    res["phase_field_chi2"], res["phase_field_uniform"] = phase_uniform(t0, field_us)
    res["phase_panel_chi2"], res["phase_panel_uniform"] = phase_uniform(t0, P)
    fp, ff = 1e6 / P, 1e6 / field_us
    beat = abs(fp - round(fp / ff) * ff)
    res["beat_s"] = 1 / beat if beat > 0 else float("inf")
    if not quiet:
        print("loop: %d flips, %d probe events, %d paired, %d cal, %d timeouts (no event within %.0f ms), %d holes "
              "logged, %d paired flips hole-hit (%.1f %%)%s" % (res["flips"], res["probes"], res["paired"], res["cal"],
              res["timeouts"], hold / 1e3, res["holes"], res["hole_hit"], 100.0 * res["hole_hit"] / max(1, len(ok)),
              ", probe polarity inverted (mirrored view)" if res["mirrored"] else ""))
    res["gate"], res["response"] = gate, gate["response"]
    if not quiet:
        print_gate(gate)
        print("loop RESULT: %s" % ("RESPONSE (causality gate passed)" if gate["response"] else
                                   "NO RESPONSE (gate failed: %s); no latency is reported%s" % (
                                       ", ".join(gate["failed"]), "; UNGATED noise statistics follow" if ungated
                                       else " (--ungated prints the noise statistics)")))
    so = sys.stdout
    if quiet or not (gate["response"] or ungated):
        import io
        sys.stdout = io.StringIO()
    try:
        res["all"] = loop_stats("loop, all", lat)
        res["no_holes"] = loop_stats("loop, no hole hit", clean)
        res["field_end"] = loop_stats("field-end variant", frame)
        print("g2g estimate = loop + row-to-plane copy %.2f ms: mean %.2f ms" % (copy_ms, lat.mean() + copy_ms if len(lat) else float("nan")))
        print("phase uniformity: camera field %.0f us chi2 %.1f %s, panel %.0f us chi2 %.1f %s (10 bins, limit 27.9)" % (
            field_us, res["phase_field_chi2"], "uniform" if res["phase_field_uniform"] else "NOT uniform", P,
            res["phase_panel_chi2"], "uniform" if res["phase_panel_uniform"] else "NOT uniform"))
        if np.isfinite(res["beat_s"]) and len(ok) >= 16 and len(clean) > 0:   # clean empty -> all-NaN bins, no genlock
            ph = (np.array([x[0] for x in ok if not x[2]], float) / 1e6 / res["beat_s"]) % 1.0
            bins = [clean[(ph >= b / 8) & (ph < (b + 1) / 8)] for b in range(8)]
            means = [float(b.mean()) if len(b) else float("nan") for b in bins]
            best = int(np.nanargmin(means))
            res["genlock_bins"] = means
            res["genlock_best"] = means[best]
            print("genlock what-if (beat %.2f s, 8 bins of camera-panel phase, no-hole flips): %s; best bin %d mean %.2f "
                  "ms vs all %.2f ms" % (res["beat_s"], " ".join("%.2f(%d)" % (m, len(b)) for m, b in zip(means, bins)),
                                         best, means[best], clean.mean()))
    finally:
        sys.stdout = so
    if not gate["response"]:                 # no latency keys a later step could read as a result
        res["ungated"] = {k: res.pop(k) for k in ("all", "no_holes", "field_end", "genlock_bins", "genlock_best")
                          if k in res}
    return res


def loop_noise_logs(n=670, hold_ms=150, dither_ms=100, rate=4.0, seed=7):
    """window-2-like logs without a response: probe events at random times (Poisson, rate per flip), random polarity,
    in bursts (half of them 5-40 ms after another event)"""
    rng = np.random.default_rng(seed)
    w = ["flip: hold %d ms + U(0, %d ms), split" % (hold_ms, dither_ms),
         "panel: vop 0 active mode 100.079187 Hz -> period 9992 us"]
    t, pol, T = 1.0e6, 1, []
    for i in range(n):
        t += hold_ms * 1000 + rng.integers(0, dither_ms * 1000 + 1)
        pol = -pol
        w.append("[ 1.000] flip %d: mono %d us pol %+d written 70 us, late 40 us, panel phase - (no pop grid)" % (i, t, pol))
    span = t + 200e3 - 0.5e6
    ev = np.sort(0.5e6 + rng.uniform(0, span, int(n * rate / 2)))
    ev = np.sort(np.concatenate([ev, ev + rng.uniform(5e3, 40e3, len(ev))]))
    p = ["[ 1.000] probe %d: mono %d us rows 120-122 (seq 1 sync 1) pol %+d level 0.0 -> 15.0, row S 14.0" % (
        k, int(x), rng.choice([-1, 1])) for k, x in enumerate(ev)]
    return "\n".join(w) + "\n", "\n".join(p) + "\n"


def loop_fake_logs(n=600, hold_ms=150, dither_ms=100, echo_ms=0.0, mirror=True, seed=5,
                   P_us=9992.0, F_us=20000.0, line_us=64.0, band=(100, 188),
                   jitter_us=0.0, dup_p=0.0, drop_flip_p=0.0, hole_p=0.05,
                   tail=None, cut=None, return_meta=False):
    """synthetic writer + probe logs with known latencies. Display wait U(0, P), then the camera: the flip shows in the
    first ROI row (`band`) exposed after it, + 8 ms transport and decode (+ echo_ms). Injected: 3 % timeouts, a
    wrong-polarity probe event 1 ms after 5 % of the flips, holes before `hole_p` of the detections, the first event
    marked cal. Returns (writer text, probe text, true latencies of the paired flips in ms without the cal flip,
    number of injected timeouts, number of injected holes).

    Stress knobs, all default to the plain case above and drawn from a second generator (seed + 1000) so the plain
    log stays byte-identical: P_us/F_us/line_us/band set the panel and camera timing (an NTSC camera is F_us=16683,
    line_us=63.56); jitter_us adds U(-j, +j) to both recorded timestamps; dup_p adds a second same-polarity probe
    event after each detection; drop_flip_p omits a flip line (its probe stays, the flip leaves the truth);
    tail=(median_ms, sigma) adds a lognormal delay so the latency is long-tailed (a delay past the hold becomes a
    timeout); cut=(w, p) drops the first w/p characters of the writer/probe logs so a log can start mid-event;
    return_meta adds a dict with the per-flip truth and the paired/timeouts/hole-hit counts the analysis must report."""
    rng = np.random.default_rng(seed)
    r2 = np.random.default_rng(seed + 1000)
    P, f0 = int(round(P_us)), 3170.0
    r0, r1 = int(band[0]), int(band[1])
    w = ["flip: hold %d ms + U(0, %d ms), split" % (hold_ms, dither_ms),
         "panel: vop 0 active mode %.6f Hz -> period %d us" % (1e6 / P, P)]
    p, truth = [], []
    T0s, T1s, lats, cals, drops, tms, hol, hiv = [], [], [], [], [], [], [], []
    t, pol, k, tos, nh = 1.0e6, 1, 0, 0, 0
    for i in range(n):
        t += hold_ms * 1000 + (rng.integers(0, dither_ms * 1000 + 1) if dither_ms else 0)
        pol = -pol
        T0 = int(t)
        drop = drop_flip_p > 0 and r2.random() < drop_flip_p
        if jitter_us > 0:
            T0 = int(round(T0 + r2.uniform(-jitter_us, jitter_us)))
        if not drop:
            w.append("[ 1.000] flip %d: mono %d us pol %+d written 270 us, late 40 us, panel phase - (no pop grid)" % (i, T0, pol))
        if rng.random() < 0.03:
            tos += 1
            T0s.append(T0); T1s.append(None); lats.append(None); cals.append(False)
            drops.append(drop); tms.append(True); hol.append(False); hiv.append(None)
            continue
        a = T0 + rng.uniform(0, P) + 8000 + echo_ms * 1000
        if tail:
            a += r2.lognormal(np.log(tail[0]), tail[1]) * 1000
        nf = np.floor((a - f0) / F_us)
        for _ in range(3):                                   # the first ROI row at or after a
            fs = f0 + nf * F_us
            r = int(np.ceil((a - fs) / line_us)) if a > fs else 0
            r = max(r, r0)
            if r < r1:
                break
            nf += 1
        T1 = int(round(fs + r * line_us))
        if jitter_us > 0:
            T1 = int(round(T1 + r2.uniform(-jitter_us, jitter_us)))
        dup = dup_p > 0 and r2.random() < dup_p
        dup_t1 = int(round(T1 + r2.uniform(60, 25000))) if dup else None
        hole = rng.random() < hole_p
        if rng.random() < 0.05:
            p.append("[ 1.000] probe %d: mono %d us rows %d-%d (seq 1 sync 1) pol %+d level 0.0 -> 1.0, row S 1.0" % (
                k, T0 + 1000, 120, 122, pol * (1 if mirror else -1)))
            k += 1
        cal = k == 0
        if hole:
            p.append("[ 1.000] probe hole: mono %d us to %d us (%d us without ROI rows)" % (T1 - 30000, T1 - 2000, 28000))
            nh += 1
        hiv.append((T1 - 30000, T1 - 2000) if hole else None)
        p.append("[ 1.000] probe %d: mono %d us rows %d-%d (seq 9 sync 9) pol %+d level 50.0 -> -50.0, row S -40.0%s" % (
            k, T1, r, r + 2, -pol if mirror else pol, " cal" if cal else ""))
        if dup_t1 is not None:
            p.append("[ 1.000] probe %d: mono %d us rows %d-%d (seq 9 sync 9) pol %+d level 60.0 -> -60.0, row S -50.0" % (
                k, dup_t1, r, r + 2, -pol if mirror else pol))
        if k > 0:
            truth.append((T1 - T0) / 1e3)
        T0s.append(T0); T1s.append(T1); lats.append((T1 - T0) / 1e3); cals.append(cal)
        drops.append(drop); tms.append(False); hol.append(hole)
        k += 1
    wt, pt = "\n".join(w) + "\n", "\n".join(p) + "\n"
    if cut:
        wt, pt = wt[cut[0]:], pt[cut[1]:]
    # what the analysis must report, mirroring loop_pair's window logic over the flip lines that survive the cut
    hold_us = int(hold_ms * 1000)
    idx = [i for i in range(1 if cut else 0, n) if not drops[i]]
    holes = [h for h in hiv if h]
    exp_paired = exp_to = exp_hh = 0
    truth_list = []
    for pos, i in enumerate(idx):
        end = T0s[i] + hold_us
        if pos + 1 < len(idx):
            end = min(end, T0s[idx[pos + 1]])
        if tms[i] or T1s[i] is None or T1s[i] >= end:
            exp_to += 1
            continue
        if cals[i]:
            continue                                          # the cal flip is paired but never averaged
        exp_paired += 1
        truth_list.append(lats[i])
        if any(a < T1s[i] and b > T0s[i] for a, b in holes):  # loop_pair tests the hole against [T0, T1)
            exp_hh += 1
    meta = dict(truth=np.array(truth_list), paired=exp_paired, timeouts=exp_to, hole_hit=exp_hh,
                mu=float(np.mean(truth_list)) if truth_list else float("nan"))
    if return_meta:
        return wt, pt, np.array(truth), tos, nh, meta
    return wt, pt, np.array(truth), tos, nh


def loop_selftest():
    fails = 0
    wt, pt, truth, tos, nh = loop_fake_logs()
    r = analyze_loop(wt, pt)
    err = r["all"]["mean"] - truth.mean()
    ok = abs(err) <= 0.2 and r["paired"] == len(truth) and r["timeouts"] == tos and r["hole_hit"] == nh and \
        r["mirrored"] and r["phase_field_uniform"] and r["phase_panel_uniform"] and r["panel_us"] == 9992
    fails += not ok
    print("%s loop selftest: truth mean %.3f ms (n=%d), recovered %.3f ms (error %+.3f, limit 0.2), timeouts %d/%d, "
          "hole-hit %d/%d, mirrored %s" % ("ok  " if ok else "FAIL", truth.mean(), len(truth), r["all"]["mean"], err,
                                            r["timeouts"], tos, r["hole_hit"], nh, r["mirrored"]))
    wt, pt, truth2, _, _ = loop_fake_logs(echo_ms=10.0)
    r2 = analyze_loop(wt, pt, quiet=True)
    d = r2["all"]["mean"] - r["all"]["mean"]
    ok = abs(d - 10.0) <= 0.2
    fails += not ok
    print("%s control: echo +10 ms -> mean %+.3f ms" % ("ok  " if ok else "FAIL", d))
    wt, pt, _, _, _ = loop_fake_logs(n=300, hold_ms=200, dither_ms=0)
    r3 = analyze_loop(wt, pt, quiet=True)
    ok = not r3["phase_field_uniform"]
    fails += not ok
    print("%s control: no dither (hold 200 ms = 10 fields) -> camera-field phase chi2 %.0f, uniform %s (must be False)" % (
        "ok  " if ok else "FAIL", r3["phase_field_chi2"], r3["phase_field_uniform"]))
    g = r["gate"]                            # round 8 causality gate: a real response passes every part
    ok = r["response"] and not g["failed"]
    fails += not ok
    print("%s gate on the synthetic response: response %s, vote %+d/%d, events/flip %.2f, psth excess %.0f %% (null max "
          "%.0f), null z %.1f" % ("ok  " if ok else "FAIL", r["response"], g["vote"], g["n_vote"], g["events_per_flip"],
                                  100 * g["psth_share"], g["psth_null_max"], g["null_z"]))
    wt, pt = loop_noise_logs()
    r4 = analyze_loop(wt, pt, quiet=True)
    g = r4["gate"]
    ok = not r4["response"] and "all" not in r4 and "all" in r4["ungated"] and \
        {"polarity", "events_per_flip", "psth", "null"} <= set(g["failed"])
    fails += not ok
    print("%s control: noise-only probe (4 events/flip, random polarity) -> NO RESPONSE, failed %s, ungated median "
          "%.1f ms not reported" % ("ok  " if ok else "FAIL", ",".join(g["failed"]), r4["ungated"]["all"]["median"]))
    wt, pt, _, _, _ = loop_fake_logs(n=300)
    pt = "\n".join(l.replace("pol -1", "pol +X").replace("pol +1", "pol -1").replace("pol +X", "pol +1")
                   if "probe" in l and "seq 1 " not in l and i % 2 else l for i, l in enumerate(pt.splitlines()))
    r5 = analyze_loop(wt, pt, quiet=True)
    ok = not r5["response"] and "polarity" in r5["gate"]["failed"]
    fails += not ok
    print("%s control: half of the responses with the other polarity -> NO RESPONSE (vote %+d of %d, failed %s)" % (
        "ok  " if ok else "FAIL", r5["gate"]["vote"], r5["gate"]["n_vote"], ",".join(r5["gate"]["failed"])))
    print("loop selftest: %s (%d failed)" % ("PASS" if not fails else "FAIL", fails))
    return fails


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "loopselftest":
        sys.exit(1 if loop_selftest() else 0)
    if a and a[0] == "loop":
        kw = {}
        for opt, key, cast in (("--hold-ms", "hold_ms", float), ("--panel-us", "panel_us", float),
                               ("--field-us", "field_us", float), ("--copy-ms", "copy_ms", float),
                               ("--lines-field", "lines_field", float), ("--line-us", "line_us", float),
                               ("--floor-ms", "floor_ms", float), ("--null", "n_null", int),
                               ("--epf", "epf", lambda s: tuple(float(v) for v in s.split(",")))):
            if opt in a:
                kw[key] = cast(a[a.index(opt) + 1])
        kw["ungated"] = "--ungated" in a
        res = analyze_loop(open(a[1], encoding="utf-8", errors="replace").read(),
                           open(a[2], encoding="utf-8", errors="replace").read(), **kw)
        if "--json" in a:
            with open(a[a.index("--json") + 1], "w", encoding="utf-8") as f:
                json.dump(res, f, indent=1, default=float)
        sys.exit(0)
    if not a or a[0] == "selftest":
        selftest()
    elif a[0] == "wav":
        kw = dict(stim_ch=0, eye_ch=1, mono_mix="--mono-mix" in a)
        if "--stim" in a: kw["stim_ch"] = int(a[a.index("--stim") + 1])
        if "--eye" in a: kw["eye_ch"] = int(a[a.index("--eye") + 1])
        analyze_wav(a[1], **kw)
    elif a[0] == "video":
        roi = lambda s: tuple(int(v) for v in s.split(","))
        fps = float(a[a.index("--fps") + 1]) if "--fps" in a else None
        analyze_video(a[1], roi(a[a.index("--stim") + 1]), roi(a[a.index("--eye") + 1]), fps)
    elif a[0] == "lat":
        analyze_lat(a[1], a[2] if len(a) > 2 else None)
