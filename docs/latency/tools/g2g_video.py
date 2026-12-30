# SPDX-License-Identifier: AGPL-3.0-or-later
"""Independent glass-to-glass latency from one video that sees the stimulus and the eyepiece.

The camera films a light change in front of the drone camera (the stimulus) and the goggles'
eyepiece in the same frame. This tool measures the mean brightness of two fixed regions of
interest (ROIs) per frame, finds the transitions in both with sub-frame interpolation, pairs
them, and reports a latency per event with median, mean and p95.

It refuses to print a number when the stimulus was not seen, when the eyepiece shows no
change, or when the eyepiece changes are not caused by the stimulus (a shifted-schedule
null). A true slow response around 40-50 ms is still found: the null compares rank and
concentration, not an absolute latency threshold.

  python -X utf8 -I g2g_video.py video clip.mp4 --stim x,y,w,h --eye x,y,w,h [--fps 240]
         [--floor-ms 4.5] [--search-ms 250] [--null 40] [--share 0.5] [--win-ms 10]
         [--panel-hz 100.079] [--stim-name LABEL] [--eye-name LABEL] [--events]
         [--json out.json]

Regions are fixed and reported with every number (a pan moves the flash across the screen, so
a moving region would measure a different part of the image per event). Put both ROIs on the
SAME image rows: the recording camera's rolling shutter skews rows by up to one frame period.

Synthetic verification fixtures: make_g2g_videos.py. Tests: test_g2g_video.py.
Exit status: 0 = a response was measured; 1 = refused (NO RESPONSE / NO STIMULUS), no number
printed; 2 = a problem with the inputs (missing ffmpeg, a wrong file name, or a region that is
not four numbers).
This tool measures videos only. A synthetic run verifies the tool, never the goggles: do not
publish a latency number for the real system from a synthetic clip (there is none yet).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np

RESULT_RESPONSE = "RESPONSE"
RESULT_NO_RESPONSE = "NO RESPONSE"
RESULT_NO_STIMULUS = "NO STIMULUS"


def roi_series(path, roi, fps=None):
    """Mean brightness per frame of one fixed ROI (ffmpeg crop -> grey -> per-frame mean)."""
    x, y, w, h = roi
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-vf",
           "crop=%d:%d:%d:%d,format=gray" % (w, h, x, y), "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, h * w).mean(axis=1)
    if fps is None:
        pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                             "-show_entries", "stream=r_frame_rate", "-of", "json", path],
                            capture_output=True, check=True)
        n, d = json.loads(pr.stdout)["streams"][0]["r_frame_rate"].split("/")
        fps = float(n) / float(d)
    return a.astype(np.float64), float(fps)


def crossings(a, min_gap_frames=2.0, frac=0.5):
    """Sub-frame times (in frames) of level transitions, with polarity.

    A centred 3-tap boxcar (edge-padded, zero phase) suppresses sensor and quantisation noise
    without moving the 50 % point; the crossing time is linearly interpolated between the two
    samples that straddle the threshold; a minimum gap stops chatter across the threshold
    during a single transition."""
    if len(a) < 3:
        return []
    s = np.convolve(np.pad(a, (1, 1), mode="edge"), np.ones(3) / 3.0, mode="valid")
    lo, hi = np.percentile(s, 5), np.percentile(s, 95)
    if hi - lo <= 0:
        return []
    th = lo + (hi - lo) * frac
    up = s > th
    out, last = [], -1e18
    for i in np.nonzero(up[1:] != up[:-1])[0]:
        den = s[i + 1] - s[i]
        t = i + (th - s[i]) / den if den != 0 else i + 0.5
        if t - last >= min_gap_frames:
            out.append((float(t), 1 if up[i + 1] else -1))
            last = t
    return out


def visibility(a, min_span=30.0):
    """The region really changes: 5-95 percentile span of the per-frame mean, in grey codes."""
    lo, hi = np.percentile(a, 5), np.percentile(a, 95)
    span = float(hi - lo)
    return span, span >= min_span


def pair(stim, eye, floor_f, search_f):
    """First eyepiece transition of the SAME polarity in [t+floor, t+floor+search] of each
    stimulus transition. Returns the delays in frames. The stimulus polarity alternates and the
    schedule is dithered, so an eyepiece transition belonging to another stimulus event is of
    the other polarity or outside the window; the `used` set guarantees no transition is
    counted twice in any case."""
    lat, used = [], set()
    for t, pol in stim:
        lo, hi = t + floor_f, t + floor_f + search_f
        for k, (te, pe) in enumerate(eye):
            if te < lo:
                continue
            if te > hi:
                break
            if pe == pol and k not in used:
                used.add(k)
                lat.append(te - t)
                break
    return lat


def peak_frac(lat_f, fps, win_ms, bin_ms=2.0):
    """Largest share of the paired delays that fall inside any one window of win_ms."""
    if len(lat_f) == 0:
        return 0.0
    lat = np.asarray(lat_f, float) / fps * 1000.0
    bins = np.arange(0.0, lat.max() + 2 * bin_ms, bin_ms)
    h = np.histogram(lat, bins=bins)[0]
    w = max(1, int(round(win_ms / bin_ms)))
    cs = np.convolve(h, np.ones(w), mode="valid") if len(h) >= w else np.array([h.sum()])
    return float(cs.max()) / len(lat)


def null_shift(stim, fps, run_frames, n_null, seed=11):
    """Shifted schedules: the stimulus transition times moved by U(0.3, 3 s), +- alternating,
    circular over the run. The dithered stimulus schedule does not realign, so any causal link
    to the eyepiece breaks while the event counts stay the same."""
    rng = np.random.default_rng(seed)
    t0 = np.array([t for t, _ in stim], float)
    pol = [p for _, p in stim]
    out = []
    for k in range(n_null):
        s = rng.uniform(0.3, 3.0) * fps * (1 if k % 2 else -1)
        tn = np.mod(t0 + s, run_frames)
        o = np.argsort(tn)
        out.append([(float(tn[i]), pol[i]) for i in o])
    return out


def gate(stim, eye, fps, floor_ms, search_ms, n_null=40, share=0.5, win_ms=10.0,
         min_events=8, p_max=0.10, seed=11):
    """Causality gate for the video path. All must pass:

    concentration: the largest share of paired delays inside any win_ms window beats every one
      of the n_null shifted schedules' own largest share (the null takes the same max, so the
      look-elsewhere effect is paid for) and is at least share of the pairs. This test is about
      concentration, not about how slow the response is, so a true 40-50 ms response passes.
    null_median: the rank of the real median among the shifted schedules' medians, p = (1 + #
      of null medians <= real median) / (n_null + 1) <= p_max. A rank, not "below the smallest
      null median": the smallest of 40 null medians sits far below the null mean and rejected
      true slow responses from about 37 ms on the main-branch rig gate. p_max is 0.10, centred
      in the measured gap rather than at the conventional 0.05: across 12 null seeds a true
      45-50 ms response put 0-1 of the 40 null medians below its own (p 0.024-0.049) while the
      non-causal eyepiece control put 9-16 below (p 0.24-0.39), so 0.10 keeps four times the
      margin on the noise side. The overall false-positive bound is set by the concentration
      test above (at most 1/(n_null+1) = 0.024), not by this secondary gate.

    The pairing window (search_ms) is deliberately wide. A narrow window makes the window, not
    the evidence, decide the answer: with a 120 ms window the shifted schedules' median sits
    near 64 ms, so a genuine 45 ms response is not far enough below it and the rank test fails
    (p about 0.07) -- the known main-branch caveat. At 250 ms the null median moves to about
    127 ms, a 45-50 ms response clears the rank test with a wide margin, and the concentration
    test gets stronger, because the null delays spread over the whole window.

    A failed gate prints NO RESPONSE and no latency is reported."""
    floor_f = floor_ms * fps / 1000.0
    search_f = search_ms * fps / 1000.0
    run = (max(t for t, _ in stim) + search_f + 1.0) if stim else 1.0
    lat = pair(stim, eye, floor_f, search_f)
    g = dict(floor_ms=floor_ms, search_ms=search_ms, n_null=n_null, win_ms=win_ms,
             share_min=share, min_events=min_events, p_max=p_max, pairs=len(lat))
    if len(lat) < min_events:
        # Independent review, blocking defect B1: every return path of gate() must carry the
        # detail keys analyze() reads (real_peak_frac, null_peak_max, real_median_ms,
        # null_median_*, pass), or the caller raises KeyError instead of refusing. No causal
        # statistic exists at this point, so they are None and both sub-gates are failed;
        # analyze() then prints the clean NO RESPONSE line and writes no latency.
        g.update(response=False, failed=["too few pairs (%d < %d)" % (len(lat), min_events)],
                 stats_computed=False, real_peak_frac=None, null_peak_max=None,
                 real_median_ms=None, null_median_n=None, null_median_mean=None,
                 null_median_sd=None, null_median_p=None, null_schedules_with_pairs=0)
        g["pass"] = dict(concentration=False, null_median=False)
        return g, lat
    real_med = float(np.median(lat) / fps * 1000.0)
    real_peak = peak_frac(lat, fps, win_ms)
    nmed, npeak, nvalid = [], [], 0
    for sched in null_shift(stim, fps, run, n_null, seed):
        lp = pair(sched, eye, floor_f, search_f)
        if len(lp) >= min_events:
            nvalid += 1
            nmed.append(float(np.median(lp) / fps * 1000.0))
            npeak.append(peak_frac(lp, fps, win_ms))
        else:
            nmed.append(float("nan"))
            npeak.append(0.0)
    nmed_a = np.asarray(nmed, float)
    finite = nmed_a[np.isfinite(nmed_a)]
    c = int(np.sum(finite <= real_med)) if len(finite) else 0
    p = (1 + c) / (n_null + 1.0)
    null_max = float(np.max(npeak)) if npeak else 0.0
    g.update(stats_computed=True, real_median_ms=real_med, real_peak_frac=real_peak,
             null_peak_max=null_max,
             null_median_p=p, null_median_n=int(len(finite)),
             null_median_mean=float(np.mean(finite)) if len(finite) else float("nan"),
             null_median_sd=float(np.std(finite)) if len(finite) else float("nan"),
             null_schedules_with_pairs=nvalid)
    ok = dict(concentration=real_peak > null_max and real_peak >= share,
              null_median=p <= p_max)
    g["pass"] = ok
    g["failed"] = [k for k, v in ok.items() if not v]
    g["response"] = not g["failed"]
    return g, lat


def boot_ci(a, f=np.median, B=2000, seed=1):
    rng = np.random.default_rng(seed)
    v = np.array([f(a[rng.integers(0, len(a), len(a))]) for _ in range(B)])
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]


def _clean(o):
    """JSON-safe copy: NaN/inf become null."""
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, float) and not np.isfinite(o):
        return None
    if isinstance(o, (np.floating,)):
        return _clean(float(o))
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


def analyze(path, stim_roi, eye_roi, fps=None, floor_ms=4.5, search_ms=250.0, n_null=40,
            share=0.5, win_ms=10.0, panel_hz=None, stim_name="", eye_name="",
            min_span=30.0, min_transitions=8, show_events=False):
    s, fps = roi_series(path, stim_roi, fps)
    e, _ = roi_series(path, eye_roi, fps)
    frame_ms = 1000.0 / fps
    stim_name = stim_name or "stimulus ROI"
    eye_name = eye_name or "eyepiece ROI"
    res = dict(file=path, fps=fps, frame_ms=frame_ms, stim_roi=list(stim_roi),
               eye_roi=list(eye_roi), stim_name=stim_name, eye_name=eye_name,
               panel_hz=panel_hz, min_span=min_span)

    def head():
        print("g2g video: %s" % path)
        print("fps=%.3f, one camera frame = %.2f ms (the measurement resolution)" % (fps, frame_ms))
        print("stimulus region: %s x,y,w,h=%d,%d,%d,%d span %.1f codes" % (
            stim_name, *stim_roi, res["stim_span"]))
        print("eyepiece region: %s x,y,w,h=%d,%d,%d,%d span %.1f codes" % (
            eye_name, *eye_roi, res["eye_span"]))

    res["stim_span"], stim_ok = visibility(s, min_span)
    res["eye_span"], eye_ok = visibility(e, min_span)
    sc, ec = crossings(s), crossings(e)
    res["stim_transitions"], res["eye_transitions"] = len(sc), len(ec)
    head()

    if not stim_ok or len(sc) < min_transitions:
        res.update(response=False, result=RESULT_NO_STIMULUS,
                   failed=["stimulus visibility (span %.1f codes, %d transitions; need >= %.0f and >= %d)"
                           % (res["stim_span"], len(sc), min_span, min_transitions)])
        print("g2g RESULT: %s (%s); no latency is reported"
              % (RESULT_NO_STIMULUS, res["failed"][0]))
        return res
    if not eye_ok or len(ec) < min_transitions:
        res.update(response=False, result=RESULT_NO_RESPONSE,
                   failed=["eyepiece visibility (span %.1f codes, %d transitions; need >= %.0f and >= %d)"
                           % (res["eye_span"], len(ec), min_span, min_transitions)])
        print("g2g RESULT: %s (%s); no latency is reported"
              % (RESULT_NO_RESPONSE, res["failed"][0]))
        return res

    g, lat_f = gate(sc, ec, fps, floor_ms, search_ms, n_null=n_null, share=share, win_ms=win_ms)
    res["gate"] = g
    res["pairs"] = g["pairs"]
    if g.get("stats_computed"):
        print("gate concentration: real %.2f of the pairs inside %.0f ms, shifted schedules max %.2f, "
              "need > that and >= %.2f: %s" % (g["real_peak_frac"], win_ms, g["null_peak_max"], share,
                                               "pass" if g["pass"]["concentration"] else "FAIL"))
        print("gate null median: real %.2f ms vs %d shifted schedules %.2f +- %.2f ms, rank p %.3f "
              "(need <= %.2f): %s" % (g["real_median_ms"], g["null_median_n"],
                                      g["null_median_mean"], g["null_median_sd"], g["null_median_p"],
                                      g["p_max"], "pass" if g["pass"]["null_median"] else "FAIL"))
    else:
        # too few pairs: the causal statistics were never computed, so report the refusal only
        print("gate: not evaluated (%s); no causal statistics computed" % g["failed"][0])

    if not g["response"]:
        res.update(response=False, result=RESULT_NO_RESPONSE)
        print("g2g RESULT: %s (gate failed: %s); no latency is reported"
              % (RESULT_NO_RESPONSE, ", ".join(g["failed"])))
        return res

    lat = np.asarray(lat_f, float) / fps * 1000.0
    st = dict(n=int(lat.size), min=float(lat.min()), mean=float(lat.mean()),
              median=float(np.median(lat)), p95=float(np.percentile(lat, 95)),
              max=float(lat.max()), sd=float(lat.std()), median_ci=boot_ci(lat))
    res.update(response=True, result=RESULT_RESPONSE, stats=st,
               latencies_ms=[float(v) for v in lat])
    print("g2g RESULT: %s" % RESULT_RESPONSE)
    print("g2g n=%d  min %.2f  mean %.2f  median %.2f  p95 %.2f  max %.2f  sd %.2f ms  "
          "(median 95 %% CI %.2f-%.2f)" % (st["n"], st["min"], st["mean"], st["median"],
                                           st["p95"], st["max"], st["sd"], *st["median_ci"]))
    print("resolution: %.2f ms per frame (one camera frame); sub-frame interpolation used for "
          "the crossings" % frame_ms)
    print("panel rate: %s" % ("%.3f Hz (recorded with this number)" % panel_hz
                              if panel_hz else "not recorded (pass --panel-hz for a real run)"))
    if show_events:
        print("per event: " + " ".join("%.1f" % v for v in lat))
    return res


def _parse_roi(s):
    """Four comma-separated integers, or None when the region is not exactly that."""
    parts = s.split(",")
    if len(parts) != 4:
        return None
    try:
        return tuple(int(x) for x in parts)
    except ValueError:
        return None


def _input_error(msg):
    """One clear line about a bad input, and the exit code 2 that marks it."""
    print("g2g error: %s" % msg, file=sys.stderr)
    return 2


def main(argv=None):
    ap = argparse.ArgumentParser(description="Glass-to-glass latency from a video "
                                 "(stimulus region + eyepiece region).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("video", help="analyze a video file")
    v.add_argument("file")
    v.add_argument("--stim", required=True, help="stimulus ROI x,y,w,h (fixed)")
    v.add_argument("--eye", required=True, help="eyepiece ROI x,y,w,h (fixed)")
    v.add_argument("--fps", type=float, default=None, help="override the container frame rate")
    v.add_argument("--floor-ms", type=float, default=4.5, help="physical floor: a response "
                   "faster than this is an artefact")
    v.add_argument("--search-ms", type=float, default=250.0, help="pairing window after the floor; "
                   "wide on purpose so the window never excludes a slow response (causality is "
                   "decided by the concentration test, not by this window)")
    v.add_argument("--null", type=int, default=40, help="number of shifted schedules")
    v.add_argument("--share", type=float, default=0.5, help="min share of pairs in one window")
    v.add_argument("--win-ms", type=float, default=10.0, help="concentration window")
    v.add_argument("--panel-hz", type=float, default=None, help="panel rate to record with the number")
    v.add_argument("--stim-name", default="", help="label of the stimulus region")
    v.add_argument("--eye-name", default="", help="label of the eyepiece region")
    v.add_argument("--events", action="store_true", help="print the per-event latencies")
    v.add_argument("--json", default=None, help="write the full result as JSON")
    a = ap.parse_args(argv)
    stim = _parse_roi(a.stim)
    if stim is None:
        return _input_error("--stim needs four numbers x,y,w,h, got %r" % a.stim)
    eye = _parse_roi(a.eye)
    if eye is None:
        return _input_error("--eye needs four numbers x,y,w,h, got %r" % a.eye)
    if not os.path.isfile(a.file):
        return _input_error("video file not found: %r" % a.file)
    if shutil.which("ffmpeg") is None:
        return _input_error("ffmpeg is not installed (it is needed to read the video)")
    res = analyze(a.file, stim, eye, fps=a.fps, floor_ms=a.floor_ms,
                  search_ms=a.search_ms, n_null=a.null, share=a.share, win_ms=a.win_ms,
                  panel_hz=a.panel_hz, stim_name=a.stim_name, eye_name=a.eye_name,
                  show_events=a.events)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(_clean(res), f, indent=1)
    return 0 if res.get("response") else 1


if __name__ == "__main__":
    sys.exit(main())
