# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for demod/synth/gen_iq.py (issue #17): synthetic I/Q against the real snapshot decoder.

The decoder is the unchanged demod/cvbs_snap/cvbs_snap.c, compiled into demod/synth/snap_probe.c, which reports every
H pulse it found (sub-sample position) and the row it wrote.  Needs a C compiler: $CC, else cc, clang, gcc or
`python -m ziglang cc`; the decoder tests are skipped without one.

Run: python -X utf8 -I -m pytest -q tests      (or, without pytest: python -X utf8 -I tests/test_synth_iq.py)
"""
import atexit
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNTH = os.path.join(ROOT, "demod", "synth")
sys.path.insert(0, SYNTH)
import gen_iq  # noqa: E402
import iq_stats  # noqa: E402

try:
    import pytest
    _Skip = pytest.skip.Exception
except ImportError:                                    # plain runner
    pytest = None

    class _Skip(Exception):
        pass

_TMP = None
_PROBE = []


def tmpdir():
    """Session temporary directory, created on first use and removed at exit.

    Importing this module must not allocate anything: pytest imports test modules at collection time and the
    maintainer's review found an abandoned 305 MB tree left behind by the old import-time mkdtemp.
    """
    global _TMP
    if _TMP is None:
        _TMP = tempfile.mkdtemp(prefix="synth_iq_")
        atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
    return _TMP


def skip(msg):
    raise _Skip(msg)


def probe_bin():
    if _PROBE:
        return _PROBE[0]
    out = os.path.join(tmpdir(), "snap_probe")
    src = os.path.join(SYNTH, "snap_probe.c")
    inc = os.path.join(ROOT, "demod", "cvbs_snap")
    cands = []
    if os.environ.get("CC"):
        cands.append(os.environ["CC"].split())
    cands += [[c] for c in ("cc", "clang", "gcc") if shutil.which(c)]
    cands.append([sys.executable, "-m", "ziglang", "cc"])
    for cc in cands:
        try:
            r = subprocess.run(cc + ["-O2", "-I", inc, "-o", out, src], capture_output=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0 and os.path.exists(out):
            _PROBE.append(out)
            return out
    skip("no C compiler for the decoder probe")


def gen(name, *args):
    path = os.path.join(tmpdir(), name)
    assert gen_iq.main([path, *args]) == 0
    with open(path + ".json") as f:
        return path, json.load(f)


def decode(path, layout, lane="0", fs_hint=0):
    r = subprocess.run([probe_bin(), path, layout, str(lane), str(int(fs_hint))], capture_output=True, text=True,
                       check=True)
    return json.loads(r.stdout)


def placement(truth, dec, fs):
    """lines the decoder can place inside the snapshot, how many it placed in the right row, and the sync errors"""
    pal = truth["standard"] == "pal"
    us = fs * 1e-6
    act0, actd = (10.5 if pal else 9.5) * us, (52.0 if pal else 52.6) * us
    half = 0.5 * fs / (4433618.75 if pal else 3579545.45)
    n = truth["samples"] - 1                          # discriminator length
    lines = [x for x in truth["lines"] if x[4] >= 0 and not x[7]]
    # the line's sync and active part lie inside the snapshot (a sync cut by the file start is not a full pulse)
    window = [x for x in lines if x[0] - 0.5 >= 2 * us and x[0] - 0.5 + act0 + actd + half + 2 < n]
    h = np.array([x[0] for x in dec["h"]]) if dec["h"] else np.zeros(0)
    placed, errs = 0, []
    line_len = fs / truth["line_rate_hz"]
    for x in window:
        disc = x[0] - 0.5                             # the 0H edge on the discriminator index
        if len(h) == 0:
            continue
        j = int(np.argmin(np.abs(h - disc)))
        if abs(h[j] - disc) > 0.25 * line_len:
            continue
        _, _, _, row, written = dec["h"][j]
        if written and row == x[4]:
            placed += 1
            errs.append(float(h[j] - disc))
    return len(window), placed, np.array(errs)


def check_clean(name, args, layout, max_err):
    path, truth = gen(name, *args)
    fs = truth["runs"][0]["fs"]
    dec = decode(path, layout, "0", 0)                # rate auto-detect
    assert dec["fs"] == int(fs)
    assert bool(dec["is_pal"]) == (truth["standard"] == "pal")
    assert dec["vref"] == 1
    nwin, placed, errs = placement(truth, dec, fs)
    assert nwin > 50
    assert placed >= 0.95 * nwin, (placed, nwin)
    assert np.max(np.abs(errs)) <= max_err, np.max(np.abs(errs))
    return nwin, placed, errs


def test_clean_ntsc_decodes():
    check_clean("ntsc.iq", ["--standard", "ntsc", "--start-line", "200", "--seed", "11"], "single", 1.0)


def test_clean_pal_decodes():
    check_clean("pal.iq", ["--standard", "pal", "--start-line", "250", "--seed", "12"], "single", 1.0)


def test_clean_ntsc_pair_30m72_decodes():
    # 1 sample at 15.36 MS/s = 2 samples at 30.72 MS/s: same time tolerance (65 ns); at 30.72 MS/s the
    # discriminator noise per sample is higher and the sync slope per sample half as steep
    check_clean("n30.iq", ["--fs", "30.72e6", "--layout", "pair", "--start-line", "230", "--duration", "0.00547",
                           "--seed", "13"], "pair", 2.0)


def test_noiseless_sync_has_no_bias():
    path, truth = gen("n0.iq", "--cn-a", "80", "--start-line", "200", "--seed", "14")
    nwin, placed, errs = placement(truth, decode(path, "single", "0", 15360000), 15.36e6)
    assert placed == nwin
    assert abs(errs.mean()) < 0.05 and errs.std() < 0.1 and np.max(np.abs(errs)) < 0.3


def test_overloaded_and_clean_lane_rho():
    path, truth = gen("ov.iq", "--layout", "pair", "--level-a", "1750", "--level-b", "1100", "--seed", "15")
    st = iq_stats.stats(path, "pair", 15.36e6)
    over, clean = st["lanes"]
    assert truth["lanes"][0]["overloaded_at_nominal"] and not truth["lanes"][1]["overloaded_at_nominal"]
    assert over["rho_raw"] > 0.3, over["rho_raw"]
    assert clean["rho_raw"] < 0.03, clean["rho_raw"]
    # the overloaded lane also looks like the recorded ones: herringbone-study rms and image rejection ranges
    assert over["rms_z"] >= 1509 and clean["rms_z"] <= 1251
    assert 4.0 <= over["irr_db"] <= 15.0 and clean["irr_db"] >= 38.0


def test_rho_metric_on_real_recordings():
    data = os.path.join(ROOT, "demod", "data")
    for name, layout, lane, lo, hi in (("s8_1.iq", "single", 0, 0, 0.03), ("s8_6.iq", "single", 0, 0, 0.03),
                                        ("s4_3.iq", "single", 0, 0.3, 1), ("t_a0c.iq", "pair", 0, 0.3, 1),
                                        ("b5_0c.iq", "pair", 0, 0.3, 1), ("b5_0c.iq", "pair", 1, 0, 0.03)):
        lanes, _ = iq_stats.read_lanes(os.path.join(data, name), layout)
        rho = iq_stats.moments(lanes[lane])["rho_raw"]
        assert lo <= rho < hi, (name, lane, rho)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def test_same_seed_byte_identical():
    args = ["--layout", "pair", "--duration", "0.03", "--clicks", "300", "--fades", "20", "--holes", "2",
            "--level-a", "1700", "--scan", "--scan-period", "0.01"]
    p1, _ = gen("d1.iq", *args, "--seed", "5")
    p2, _ = gen("d2.iq", *args, "--seed", "5")
    p3, _ = gen("d3.iq", *args, "--seed", "6")
    assert sha(p1) == sha(p2)
    t1, t2 = json.load(open(p1 + ".json")), json.load(open(p2 + ".json"))
    t1.pop("file"), t2.pop("file")
    assert t1 == t2
    assert sha(p1) != sha(p3)


def test_int16_format_and_12_bit_range():
    path, truth = gen("fmt.iq", "--layout", "pair", "--level-a", "2400", "--duration", "0.005", "--seed", "16")
    v = np.fromfile(path, dtype="<i2")
    assert len(v) == truth["samples"] * 4
    assert np.max(np.abs(v)) <= 2047


def test_scan_cycle_and_lane_state():
    # a 0.1 s scan period keeps 4 whole high/low/dead cycles (40/20/40 % exactly, independent of the random phase)
    # in 0.4 s instead of one second: same state machine, same truth checks, about a quarter of the samples.
    path, truth = gen("scan.iq", "--layout", "pair", "--duration", "0.4", "--scan", "--scan-period", "0.1",
                      "--seed", "17", "--level-a", "1100", "--level-b", "900")
    v = np.fromfile(path, dtype="<i2").reshape(-1, 4).astype(np.float64)
    fs = 15.36e6
    for li, lane in enumerate(truth["lanes"]):
        ms = np.array(lane["state_per_ms"])
        shares = [np.mean(ms[:, 1] == k) for k in (0, 1, 2)]
        assert abs(shares[0] - 0.4) < 0.02 and abs(shares[1] - 0.2) < 0.02 and abs(shares[2] - 0.4) < 0.02, shares
        # the samples agree with the truth: power of each 1 ms by state (high > low >> dead)
        z = v[:, 2 * li] + 1j * v[:, 2 * li + 1]
        pw = {0: [], 1: [], 2: []}
        for m, s, _, _ in ms[2:-2]:
            k = int(m * fs / 1000)
            seg = z[k + 200: k + int(fs / 1000) - 200]    # stay clear of the 1 ms edges
            nxt = ms[ms[:, 0] == m + 1]
            if len(seg) and len(nxt) and nxt[0][1] == s:
                pw[int(s)].append(np.mean(np.abs(seg - seg.mean()) ** 2))
        high, low, dead = (np.median(pw[k]) for k in (0, 1, 2))
        assert high > 4 * low and low > 2 * dead, (high, low, dead)


def test_scan_overload_truth_follows_applied_state():
    # issue #17 review H1: an overloaded lane through high / low / dead and fades. The truth must describe what was
    # applied to the samples: no overload and no carrier level while dead, overload exactly where the transfer was used.
    # kept at 1.0 s: with this fade rate only about a quarter of the high ms cross the knee, so the > 50 ms
    # overloaded / > 50 ms clean assertions in this test need the longer file (0.4 s leaves 41 overloaded ms)
    path, truth = gen("scanov.iq", "--layout", "pair", "--duration", "1.0", "--scan", "--fades", "3", "--seed", "18",
                      "--level-a", "1900", "--level-b", "900")
    v = np.fromfile(path, dtype="<i2").reshape(-1, 4).astype(np.float64)
    fs, knee = 15.36e6, truth["args"]["knee"]
    for li, lane in enumerate(truth["lanes"]):
        st = [r[1] for r in lane["state_per_ms"]]
        assert 2 in st, "the scan must include dead ms"
        z = v[:, 2 * li] + 1j * v[:, 2 * li + 1]
        rho = {0: [], 1: []}
        dead_pw, live_pw = [], []
        for m, s, lvl, ov in lane["state_per_ms"]:
            if s == 2:
                assert lvl is None and ov == 0, (li, m, lvl, ov)
            else:
                assert lvl is not None and ov == int(lane["level"] * 10 ** (lvl / 20.0) > knee), (li, m, lvl, ov)
            k = int(m * fs / 1000)
            seg = z[k + 1500: k + 2500]          # 1000 samples well inside the 1 ms (the state is sampled at its start)
            if len(seg) < 1000:
                continue
            seg = seg - seg.mean()
            p = np.sum(np.abs(seg) ** 2)
            (dead_pw if s == 2 else live_pw).append(p / len(seg))
            if s != 2:
                rho[ov].append(abs(np.sum(seg ** 2)) / p)
        assert np.median(live_pw) > 5 * np.median(dead_pw), (np.median(live_pw), np.median(dead_pw))
        if li == 0:
            assert len(rho[1]) > 50 and len(rho[0]) > 50, (len(rho[0]), len(rho[1]))   # high is over, low is under
            assert np.median(rho[1]) > 0.3 and np.median(rho[0]) < 0.1, (np.median(rho[1]), np.median(rho[0]))
        else:
            assert not rho[1] and np.median(rho[0]) < 0.1


def test_rate_switch_runs_and_holes():
    path, truth = gen("sw.iq", "--fs", "switch", "--duration", "0.6", "--holes", "3", "--seed", "18")
    runs = truth["runs"]
    assert sum(r["samples"] for r in runs) == truth["samples"]
    rates = [r["fs"] for r in runs]
    assert set(rates) == {15.36e6, 30.72e6}
    # rate changes at 0.25 s and 0.5 s
    changes = [r["t_s"] for a, r in zip(runs, runs[1:]) if a["fs"] != r["fs"]]
    assert np.allclose(changes, [0.25, 0.5])
    # each hole starts a run, at the recorded file sample, and the time jumps by the dropped span
    starts = {r["first_sample"]: r for r in runs}
    assert len(truth["holes"]) >= 1
    for hole in truth["holes"]:
        r = starts[hole["at_sample"]]
        assert abs(r["t_s"] - (hole["t_s"] + hole["dropped_samples"] / hole["fs"])) < 1e-9
    # a snapshot from each rate decodes at its own rate (auto-detect)
    v = np.fromfile(path, dtype="<i2")
    for r in runs:
        if r["samples"] < 200000:
            continue
        cut = os.path.join(tmpdir(), "cut.iq")
        k = r["first_sample"] + 1000
        v[2 * k: 2 * (k + 167936)].tofile(cut)
        assert decode(cut, "single", "0", 0)["fs"] == int(r["fs"])


def test_clicks_land_at_truth_times():
    # the same file with and without the explicit clicks (noise, carrier and video come from other seeds' streams)
    args = ["--duration", "0.02", "--cn-a", "30", "--seed", "19"]
    path, truth = gen("ck.iq", *args, "--clicks", "2000")
    ref, _ = gen("ck0.iq", *args)
    z1 = iq_stats.read_lanes(path, "single")[0][0]
    z0 = iq_stats.read_lanes(ref, "single")[0][0]
    d1 = iq_stats.discriminator(z1)
    slip = np.angle(z1 * np.conj(z0))                  # the injected phase slip, sample by sample
    ck = truth["lanes"][0]["clicks_t_s"]
    assert len(ck) > 10
    fs = 15.36e6
    near = np.zeros(len(slip), bool)
    for t in ck:
        k = int(round(t * fs))
        # a 2 pi slip with a raised-cosine shape 2 samples wide: at the nearest sample it is 0.15..0.85 of 2 pi
        assert np.max(np.abs(slip[max(0, k - 2): k + 3])) > 0.9, (t, slip[max(0, k - 2): k + 3])
        near[max(0, k - 2): k + 3] = True
    assert np.max(np.abs(slip[~near])) < 0.1           # nothing changed away from the clicks (12-bit rounding)
    # how many of them cvbs_snap's |d| > 2.6 test sees depends on the video level under the click
    seen = sum(bool((np.abs(d1[max(0, int(t * fs) - 4): int(t * fs) + 4]) > 2.6).any()) for t in ck)
    assert seen > 0


def test_bars_pattern_keeps_sync():
    path, truth = gen("bars.iq", "--pattern", "bars", "--start-line", "200", "--seed", "20")
    dec = decode(path, "single", "0", 0)
    nwin, placed, errs = placement(truth, dec, 15.36e6)
    assert placed >= 0.95 * nwin


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            print("PASS", name)
        except _Skip as e:
            print("SKIP", name, e)
        except Exception as e:                        # noqa: BLE001
            failed += 1
            print("FAIL", name, type(e).__name__, e)
    if _TMP is not None:
        shutil.rmtree(_TMP, ignore_errors=True)
    sys.exit(1 if failed else 0)
