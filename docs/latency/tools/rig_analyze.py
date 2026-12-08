# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glass-to-glass rig analysis (stimulus light -> drone camera -> goggles -> eyepiece light).

  python -P rig_analyze.py wav  rec.wav [--stim 0 --eye 1] [--mono-mix]
  python -P rig_analyze.py video clip.mp4 --stim x,y,w,h --eye x,y,w,h [--fps 240]
  python -P rig_analyze.py lat  lat.bin [lat_watch.csv]     (daemon stamp dump, see lat_stamp.h)
  python -P rig_analyze.py selftest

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


if __name__ == "__main__":
    a = sys.argv[1:]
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
