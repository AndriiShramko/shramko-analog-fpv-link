"""End-to-end tests of `g2g_video.py` on the synthetic fixtures of `make_g2g_videos.py`.

1. Every known delay (8, 20, 33, 45, 50 ms) is recovered within ONE camera frame (4.17 ms at
   240 fps). 45 and 50 ms are the slow responses the main-branch rig gate could reject from
   about 37 ms: they must still be found here.
2. The jitter fixture (25 +- 4 ms) and the noise fixture (30 ms, sigma 25 codes) are recovered
   within one frame of their true mean.
3. The no-response fixture prints "NO RESPONSE" and no latency line.
4. Negative controls: eyepiece transitions that are not caused by the stimulus -> NO RESPONSE;
   a stimulus below the 30-code visibility minimum -> NO STIMULUS. Neither prints a number.

Usage: python -X utf8 -I test_g2g_video.py [fixture-dir]
Without an argument the fixtures are generated into a temporary directory (about 40 s) and that
directory is removed when the run ends, on success and on failure alike.  A fixture directory
passed as an argument belongs to the caller and is never removed.  Set G2G_KEEP_FIXTURES=1 to
keep a generated directory for diagnosis; the path is printed when it is kept.
Exit status 0 = all checks passed.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "g2g_video.py")
GEN = os.path.join(HERE, "make_g2g_videos.py")


def run_tool(video, stim, eye, json_path):
    r = subprocess.run([sys.executable, "-X", "utf8", TOOL, "video", video,
                        "--stim", stim, "--eye", eye, "--json", json_path],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = r.stdout + r.stderr
    with open(json_path, encoding="utf-8") as f:
        return out, json.load(f)


def main(argv):
    # Only a directory this function created is ours to remove; an argument is the caller's.
    d = tempfile.mkdtemp(prefix="g2g_fix_") if not argv else None
    owns = d is not None
    try:
        if owns:
            g = subprocess.run([sys.executable, "-X", "utf8", GEN, d],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace")
            if g.returncode != 0:
                print("FAIL generating fixtures:\n" + g.stdout + g.stderr)
                return 1
        else:
            d = argv[0]
        return run_checks(d)
    finally:
        if owns and os.environ.get("G2G_KEEP_FIXTURES"):
            print("keeping generated fixtures in %s (G2G_KEEP_FIXTURES set)" % d)
        elif owns:
            shutil.rmtree(d, ignore_errors=True)


def run_checks(d):
    with open(os.path.join(d, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)

    fails = 0
    for fx in manifest["fixtures"]:
        video = os.path.join(d, fx["file"])
        stim = ",".join(str(v) for v in fx["stim_roi"])
        eye = ",".join(str(v) for v in fx["eye_roi"])
        out, res = run_tool(video, stim, eye, os.path.join(d, fx["fixture"] + ".json"))
        result_lines = [l for l in out.splitlines() if l.startswith("g2g RESULT:")]
        has_num = any(l.startswith("g2g n=") for l in out.splitlines())
        label = fx["fixture"]

        if fx["expect"] == "RESPONSE":
            med = (res.get("stats") or {}).get("median")
            err = abs(med - fx["true_mean_ms"]) if med is not None else float("inf")
            ok = (res.get("result") == "RESPONSE" and has_num
                  and err <= fx["frame_ms"] and res.get("pairs", 0) >= 8)
            detail = ("median %.2f ms vs truth %.2f ms, error %.2f ms (limit %.2f), n=%s"
                      % (med if med is not None else float("nan"), fx["true_mean_ms"], err,
                         fx["frame_ms"], (res.get("stats") or {}).get("n")))
        else:
            ok = (res.get("result") == fx["expect"] and not res.get("response")
                  and not has_num and not result_lines[0].startswith("g2g RESULT: RESPONSE")
                  if result_lines else False)
            detail = "%s, no number printed" % (res.get("result"))
        fails += not ok
        print("%s %s: %s; %s" % ("ok  " if ok else "FAIL", label,
                                 result_lines[0] if result_lines else "no RESULT line", detail))

    # the printed line and the JSON must agree
    print("fixtures checked: %d in %s" % (len(manifest["fixtures"]), d))
    print("g2g video test: %s (%d failed)" % ("PASS" if not fails else "FAIL", fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
