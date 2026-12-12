"""Causality gate of `rig_analyze.py loop` (round 8), end to end through the command line.

1. Noise-only probe logs (window-2-like: ~4 events per flip in bursts, random polarity) -> "loop RESULT: NO RESPONSE"
   and no latency line (no "median").
2. The synthetic response of rig_analyze.loop_fake_logs -> "loop RESULT: RESPONSE" and a latency line.
3. Optional: real logs given as arguments (writer log, probe log, expected RESPONSE|NO_RESPONSE), e.g. the window-2
   flip_ntsc.log / probe_ntsc.log -> NO_RESPONSE.
Usage: python -X utf8 test_rig_gate.py [writer.log probe.log RESPONSE|NO_RESPONSE]
The scratch directory this test creates for its logs is removed when the run ends, on success
and on failure alike; a directory given as arguments is never touched.  Set G2G_KEEP_FIXTURES=1
to keep the scratch directory for diagnosis; the path is printed when it is kept.
"""
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RIG = os.path.join(HERE, "rig_analyze.py")
sys.path.insert(0, HERE)


def noise_logs(n=670, seed=3):
    rng = np.random.default_rng(seed)
    w = ["flip: hold 150 ms + U(0, 100 ms), split", "panel: vop 0 active mode 100.079187 Hz -> period 9992 us"]
    t, pol = 1.0e6, 1
    for i in range(n):
        t += 150000 + rng.integers(0, 100001)
        pol = -pol
        w.append("[ 1.000] flip %d: mono %d us pol %+d written 70 us, late 40 us, panel phase - (no pop grid)" % (i, t, pol))
    ev = np.sort(0.5e6 + rng.uniform(0, t - 0.3e6, n * 2))
    ev = np.sort(np.concatenate([ev, ev + rng.uniform(5e3, 40e3, len(ev))]))
    p = ["[ 1.000] probe %d: mono %d us rows 120-122 (seq 1 sync 1) pol %+d level 0.0 -> 15.0, row S 14.0" % (
        k, int(x), rng.choice([-1, 1])) for k, x in enumerate(ev)]
    return "\n".join(w) + "\n", "\n".join(p) + "\n"


def run(wpath, ppath):
    r = subprocess.run([sys.executable, "-X", "utf8", RIG, "loop", wpath, ppath], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout + r.stderr


def check(label, out, want):
    res = [l for l in out.splitlines() if l.startswith("loop RESULT:")]
    has_med = any(l.startswith("loop, all") for l in out.splitlines())
    if want == "NO_RESPONSE":
        ok = bool(res) and "NO RESPONSE" in res[0] and not has_med
    else:
        ok = bool(res) and res[0].startswith("loop RESULT: RESPONSE") and has_med
    print("%s %s: %s; latency line %s (want %s)" % ("ok  " if ok else "FAIL", label, res[0] if res else "no RESULT line",
                                                    "printed" if has_med else "absent", want))
    return 0 if ok else 1


def main(a):
    import rig_analyze as R
    fails = 0
    d = tempfile.mkdtemp(prefix="rig_gate_")
    try:
        for label, (wt, pt), want in (("noise-only probe", noise_logs(), "NO_RESPONSE"),
                                      ("synthetic response", R.loop_fake_logs()[:2], "RESPONSE")):
            wp, pp = os.path.join(d, "w.log"), os.path.join(d, "p.log")
            open(wp, "w", encoding="utf-8").write(wt)
            open(pp, "w", encoding="utf-8").write(pt)
            fails += check(label, run(wp, pp), want)
        if len(a) >= 3:
            fails += check("real logs " + os.path.basename(a[0]), run(a[0], a[1]), a[2])
    finally:
        if os.environ.get("G2G_KEEP_FIXTURES"):
            print("keeping scratch logs in %s (G2G_KEEP_FIXTURES set)" % d)
        else:
            shutil.rmtree(d, ignore_errors=True)
    print("rig gate test: %s (%d failed)" % ("PASS" if not fails else "FAIL", fails))
    return fails


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
