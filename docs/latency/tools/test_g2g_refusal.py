"""Regression tests for the insufficient-pair refusal path (independent review, blocking B1).

The reviewed candidate crashed with `KeyError: 'real_peak_frac'` whenever a clip passed the
visibility checks (span >= 30 codes, >= 8 transitions in both regions) but produced fewer than
`min_events` (8) causally paired events. `gate()` returned early with an incomplete detail
dictionary while `analyze()` read the missing keys unconditionally, so the tool emitted a Python
traceback instead of the clean `NO RESPONSE` refusal the task requires.

Every case below is deterministic (fixed seeds) and asserts a CLEAN REFUSAL:

  * exit status 1,
  * a `g2g RESULT: NO RESPONSE` line and no `g2g n=` latency line,
  * no `Traceback` on stderr,
  * a JSON result with "result": "NO RESPONSE" and "response": false.

Cases: zero causal pairs; one to seven causal pairs; the eight-pair boundary; a sparse
eyepiece; responses outside the pairing window; wrong/overlapping ROI.

Usage: python -X utf8 -I test_g2g_refusal.py
Exit status 0 = all checks passed. Clips are generated into a temporary directory of this
test's own making and removed when the run ends, on success and on failure alike.  Set
G2G_KEEP_FIXTURES=1 to keep that directory for diagnosis; the path is printed when it is kept.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "g2g_video.py")

FPS, DUR, N_SUB = 240.0, 10.0, 16
W, H, BG, AMP = 160, 64, 20, 200
STIM_ROI, EYE_ROI = (16, 16, 32, 32), (112, 16, 32, 32)
MIN_SPAN, MIN_TRANS = 30.0, 8


def build(path, stim_tog, eye_ev, rng):
    """One 160x64 grey clip: stimulus square left, eyepiece square right, 360-degree shutter."""
    p = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray",
         "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    stim_tog, eye_ev = np.asarray(stim_tog, float), np.asarray(eye_ev, float)
    for k in range(int(DUR * FPS)):
        ts = (k + np.linspace(0, 1, N_SUB, endpoint=False)) / FPS
        s = (np.searchsorted(stim_tog, ts, side="right") % 2).mean()
        e = (np.searchsorted(eye_ev, ts, side="right") % 2).mean() if len(eye_ev) else 0.0
        img = np.full((H, W), BG, np.uint8)
        img[STIM_ROI[1]:STIM_ROI[1] + STIM_ROI[3], STIM_ROI[0]:STIM_ROI[0] + STIM_ROI[2]] = \
            int(round(BG + AMP * s))
        img[EYE_ROI[1]:EYE_ROI[1] + EYE_ROI[3], EYE_ROI[0]:EYE_ROI[0] + EYE_ROI[2]] = \
            int(round(BG + AMP * e))
        p.stdin.write(img.tobytes())
    p.stdin.close()
    p.wait()
    if p.returncode != 0:
        raise SystemExit("ffmpeg failed for %s" % path)


def stim_schedule(n, seed=4242):
    """Dithered stimulus toggles, ~400 ms apart so the 250 ms pairing windows do not overlap."""
    rng = np.random.default_rng(seed)
    t, out = 0.3, []
    for _ in range(n):
        out.append(t)
        t += rng.uniform(0.38, 0.42)
    return np.array(out)


def scenario_clips(d):
    """Build the deterministic scenarios. Returns [(label, path, stim_roi, eye_roi, pairs_expected)]."""
    out = []
    # k of the n eyepiece responses land 30 ms after their stimulus (paired); the rest land
    # 300 ms after, outside the 250 ms window and clear of every other window, so they pair
    # with nothing. Both regions keep >= 8 transitions, so visibility passes and the gate path
    # is what must refuse cleanly.
    for label, n, k in [("zero_pairs", 20, 0), ("few_pairs_1", 20, 1), ("few_pairs_3", 20, 3),
                        ("few_pairs_7", 20, 7), ("boundary_8_pairs", 20, 8)]:
        tog = stim_schedule(n)
        eye = np.array([t + (0.030 if i < k else 0.300) for i, t in enumerate(tog)])
        p = os.path.join(d, label + ".mp4")
        build(p, tog, eye, np.random.default_rng(1))
        out.append((label, p, STIM_ROI, EYE_ROI, k))
    # true delay just outside the pairing window (255 ms > 250 ms search)
    tog = stim_schedule(20)
    p = os.path.join(d, "outside_window_255ms.mp4")
    build(p, tog, tog + 0.255, np.random.default_rng(2))
    out.append(("outside_window_255ms", p, STIM_ROI, EYE_ROI, 0))
    # sparse eyepiece: only 10 transitions, all outside the window
    tog = stim_schedule(10)
    p = os.path.join(d, "sparse_eye.mp4")
    build(p, tog, tog + 0.300, np.random.default_rng(3))
    out.append(("sparse_eye", p, STIM_ROI, EYE_ROI, 0))
    # wrong / overlapping ROI: both regions on the eyepiece square -> identical series,
    # zero delay, so nothing can pair after the 4.5 ms physical floor
    tog = stim_schedule(20)
    p = os.path.join(d, "wrong_roi.mp4")
    build(p, tog, tog + 0.030, np.random.default_rng(4))
    out.append(("wrong_roi_overlap", p, EYE_ROI, EYE_ROI, 0))
    return out


def run_case(label, path, stim, eye, d):
    js = os.path.join(d, label + ".json")
    r = subprocess.run([sys.executable, "-X", "utf8", TOOL, "video", path,
                        "--stim", ",".join(str(v) for v in stim),
                        "--eye", ",".join(str(v) for v in eye), "--json", js],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out, err = r.stdout, r.stderr
    res = None
    if os.path.exists(js):
        with open(js, encoding="utf-8") as f:
            res = json.load(f)
    return out, err, r.returncode, res


def main():
    d = tempfile.mkdtemp(prefix="g2g_refusal_")
    try:
        return run_scenarios(d)
    finally:
        if os.environ.get("G2G_KEEP_FIXTURES"):
            print("keeping generated fixtures in %s (G2G_KEEP_FIXTURES set)" % d)
        else:
            shutil.rmtree(d, ignore_errors=True)


def run_scenarios(d):
    fails = 0
    for label, path, stim, eye, expect_pairs in scenario_clips(d):
        out, err, rc, res = run_case(label, path, stim, eye, d)
        result_lines = [l for l in out.splitlines() if l.startswith("g2g RESULT:")]
        crashed = any(t in err or t in out for t in ("Traceback", "SyntaxError", "KeyError",
                                                     "AttributeError", "TypeError"))
        has_num = any(l.startswith("g2g n=") for l in out.splitlines())

        if label == "boundary_8_pairs":
            # exactly at the boundary the gate must RUN (statistics computed) and stay
            # internally consistent; the verdict itself is the gate's to make
            ok = (not crashed and rc in (0, 1) and res is not None
                  and bool(result_lines)
                  and (res.get("result") == "RESPONSE") == (rc == 0)
                  and (res.get("result") == "RESPONSE") == has_num
                  and (res.get("gate") or {}).get("stats_computed") is True)
            detail = "result=%s rc=%d stats_computed=%s num=%s" % (
                (res or {}).get("result"), rc, (res or {}).get("gate", {}).get("stats_computed"),
                has_num)
        else:
            ok = (not crashed and rc == 1 and res is not None
                  and res.get("result") == "NO RESPONSE" and res.get("response") is False
                  and bool(result_lines) and "NO RESPONSE" in result_lines[0]
                  and not has_num and not res.get("stats") and not res.get("latencies_ms")
                  and (res.get("gate") or {}).get("stats_computed") is False)
            detail = "result=%s rc=%d pairs=%s stats_computed=%s num=%s%s" % (
                (res or {}).get("result"), rc, (res or {}).get("gate", {}).get("pairs"),
                (res or {}).get("gate", {}).get("stats_computed"), has_num,
                "  (no JSON written)" if res is None else "")
        fails += not ok
        print("%s %-24s expected_pairs=%d  %s%s" % ("ok  " if ok else "FAIL", label,
                                                     expect_pairs, detail,
                                                     "  TRACEBACK" if crashed else ""))

    print("g2g refusal test: %s (%d failed)" % ("PASS" if not fails else "FAIL", fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
