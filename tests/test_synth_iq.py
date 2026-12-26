# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for demod/synth/gen_iq.py (issue #17): synthetic I/Q against the real snapshot decoder.

The decoder is the unchanged demod/cvbs_snap/cvbs_snap.c, compiled into demod/synth/snap_probe.c, which reports every
H pulse it found (sub-sample position), the row it wrote, and — with the optional pic_out argument — dumps the picture
it wrote (raw uint8, out_h x 640), so the pixel-identity test reads the decoder's OUTPUT, not the input signal.
Needs a C compiler: $CC, else cc, clang, gcc or `python -m ziglang cc`.  The decoder tests are skipped only when no
C compiler exists at all; a compiler that is found but fails to build the probe FAILS them with the compiler's message.

Run: python -X utf8 -I -m pytest -q tests      (or, without pytest: python -X utf8 -I tests/test_synth_iq.py)
"""
import atexit
import contextlib
import hashlib
import importlib.util
import io
import json
import math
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
_PROBE_FAIL = []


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
    """Compile the decoder probe once.  Skips only when no C compiler exists at all; when compilers are found but
    none of them builds the probe, the decoder tests must FAIL with the compiler's message, not skip."""
    if _PROBE:
        return _PROBE[0]
    if _PROBE_FAIL:
        raise AssertionError(_PROBE_FAIL[0])
    out = os.path.join(tmpdir(), "snap_probe" + (".exe" if os.name == "nt" else ""))
    src = os.path.join(SYNTH, "snap_probe.c")
    inc = os.path.join(ROOT, "demod", "cvbs_snap")
    cands = []
    if os.environ.get("CC"):
        cands.append(os.environ["CC"].split())
    cands += [[c] for c in ("cc", "clang", "gcc") if shutil.which(c)]
    try:
        if importlib.util.find_spec("ziglang") is not None:
            cands.append([sys.executable, "-m", "ziglang", "cc"])
    except (ImportError, ValueError):
        pass
    # count only compilers that exist: a $CC that points at nothing is not "a compiler that fails to build",
    # it is no compiler at all
    cands = [cc for cc in cands if shutil.which(cc[0])]
    if not cands:
        skip("no C compiler for the decoder probe")
    errs = []
    for cc in cands:
        try:
            r = subprocess.run(cc + ["-O2", "-I", inc, "-o", out, src], capture_output=True, text=True, timeout=120)
        except OSError as e:
            errs.append(f"{' '.join(cc)}: {e}")
            continue
        except subprocess.TimeoutExpired:
            errs.append(f"{' '.join(cc)}: timed out after 120 s")
            continue
        if r.returncode == 0 and os.path.exists(out):
            _PROBE.append(out)
            return out
        errs.append(f"{' '.join(cc)}: exit {r.returncode}\n{(r.stderr or r.stdout or '').strip()}")
    _PROBE_FAIL.append("C compiler(s) found, but every one failed to build the decoder probe:\n"
                       + "\n\n".join(errs))
    raise AssertionError(_PROBE_FAIL[0])


def gen(name, *args):
    path = os.path.join(tmpdir(), name)
    assert gen_iq.main([path, *args]) == 0
    with open(path + ".json") as f:
        return path, json.load(f)


def decode(path, layout, lane="0", fs_hint=0, pic=None):
    cmd = [probe_bin(), path, layout, str(lane), str(int(fs_hint))]
    if pic is not None:
        cmd.append(pic)                                  # optional: dump the picture the decoder wrote
    r = subprocess.run(cmd, capture_output=True, text=True, check=True)
    dec = json.loads(r.stdout)
    if pic is not None:
        dec["pic"] = np.fromfile(pic, dtype=np.uint8).reshape(dec["out_h"], 640)   # CVBS_SNAP_W = 640
    return dec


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


def gray_to_bin(gray):
    code, sh = gray, gray >> 1
    while sh:
        code ^= sh
        sh >>= 1
    return code


def check_row_pixels(name, args, std):
    """Decoded pixel identity, read from the picture the decoder WROTE (snap_probe's pic dump) — never from the
    input signal, never trusting the decoder's row stamp: for every picture row written this snapshot, the
    Gray-code blocks in that row of the decoder's own output must decode to the row itself (prow == picture row
    index) and to an unexcused truth line whose 0H sits at the H pulse that wrote there.  A decoder that writes a
    line into the wrong picture row fails here even when its stamp looks right.  Coverage: at least the 95 % of
    the fully in-file truth lines that placement() expects must be written (the per-line quality gate may still
    drop a few).  Negative control: with the expected picture row shifted by one the same comparison must match
    nothing."""
    path, truth = gen(name, *args)
    fs = truth["runs"][0]["fs"]
    pal = std == "pal"
    v0 = 10.5 if pal else 10.0                            # generator: active video starts here
    a0, ad = 10.5 if pal else 9.5, 52.0 if pal else 52.6  # decoder: picture pixel 0 at a0 us, row spans ad us
    nbits = 10 if pal else 9
    bw = 52.0 / (nbits + 3)                               # one bit block, us (nbits code blocks, grey, ramp)
    us = fs * 1e-6
    rows = truth["rows"]
    line_len = fs / truth["line_rate_hz"]
    dec = decode(path, "single", "0", 0, pic=os.path.join(tmpdir(), name + ".pic"))
    img = dec["pic"]
    wrote = {e[3]: e[0] for e in dec["h"] if e[4] == 1}   # picture row -> H pulse position that wrote it
    assert set(wrote) == set(dec["rows_written"]), (sorted(wrote), dec["rows_written"])
    half = 0.5 * fs / (4433618.75 if pal else 3579545.45)
    n = truth["samples"] - 1                              # discriminator length
    exp = {x[4] for x in truth["lines"]                   # rows placement() expects inside the snapshot
           if x[4] >= 0 and not x[7] and x[0] - 0.5 >= 2 * us and x[0] - 0.5 + (a0 + ad) * us + half + 2 < n}
    assert len(exp) > 50, len(exp)
    assert len(set(dec["rows_written"]) & exp) >= 0.95 * len(exp), (sorted(set(dec["rows_written"]) & exp), len(exp))
    ok = shifted = unmatched = 0
    for r, pos in wrote.items():                          # every written picture row, none skipped
        gray = 0
        for b in range(nbits):                            # sample inside each block, clear of the 0.25 us edges
            xa = int(round((v0 + b * bw + 0.8 - a0) / ad * 640))
            xb = int(round((v0 + (b + 1) * bw - 0.8 - a0) / ad * 640))
            gray = (gray << 1) | (1 if float(np.mean(img[r, xa:xb])) > 100.0 else 0)
        pfield, prow = divmod(gray_to_bin(gray), rows)    # the (field, row) the decoder's own picture encodes
        ok += int(prow == r)
        shifted += int(prow == r + 1)                     # negative control: expected picture row shifted by one
        # the decoded identity must be a real unexcused truth line, at the time of the pulse that wrote this row
        unmatched += int(not any(x[3] == pfield and x[4] == prow and not x[7]
                                 and abs(x[0] - 0.5 - pos) <= 0.25 * line_len for x in truth["lines"]))
    assert len(wrote) > 50, len(wrote)
    assert ok == len(wrote), (ok, len(wrote), shifted, unmatched)   # picture row index == the row its pixels encode
    assert unmatched == 0, unmatched                      # and that row's truth line is where the pulse is
    assert shifted == 0, shifted                          # rows off by one are rejected


def test_row_pixels_carry_gray_code_ntsc():
    check_row_pixels("pix_ntsc.iq", ["--start-line", "200", "--seed", "21"], "ntsc")


def test_row_pixels_carry_gray_code_pal():
    check_row_pixels("pix_pal.iq", ["--standard", "pal", "--start-line", "250", "--seed", "22"], "pal")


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


def eia_bar_angles():
    """Standard 75 % colour-bar vector angles, derived here from the colour-difference coefficients — not read
    from gen_iq's BARS table: Y = .299R + .587G + .114B, U = .4921 (B-Y), V = .8772 (R-Y), angle = atan2(V, U)
    for C = A cos(wt + angle) (phasor U + jV).  Bar order in the pattern: white, yellow, cyan, green, magenta,
    red, blue, black; white and black carry no chroma.  The burst is on -(B-Y), i.e. 180 deg (NTSC), or +-135 deg
    alternating with the V switch (PAL)."""
    bars = (("yellow", .75, .75, .0), ("cyan", .0, .75, .75), ("green", .0, .75, .0),
            ("magenta", .75, .0, .75), ("red", .75, .0, .0), ("blue", .0, .0, .75))
    out = []
    for name, r, g, b in bars:
        y = .299 * r + .587 * g + .114 * b
        out.append((name, math.degrees(math.atan2(.8772 * (r - y), .4921 * (b - y))) % 360.0))
    return out


def fit_tone_phase(y, t, f_hz):
    """Least-squares phase (deg) and amplitude of the f_hz tone in y(t):  y ~ c0 + A cos(2 pi f t + phi)."""
    A = np.column_stack([np.ones_like(t), np.cos(2 * np.pi * f_hz * t), np.sin(2 * np.pi * f_hz * t)])
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    return math.degrees(math.atan2(-coef[2], coef[1])) % 360.0, float(math.hypot(coef[1], coef[2]))


def check_burst_to_bar_phase(name, args, std):
    """Burst-to-bar phase measured on the FM discriminator of a noiseless bars file, against the standard vector
    diagram (eia_bar_angles) — the generator's own formula is not used anywhere in the check.  Within one line the
    burst and each bar are fitted against the same continuous subcarrier, so the expected difference is the
    difference of the two vector angles: NTSC beta - 180 deg on every line, PAL +-(beta - 135 deg) alternating
    with the V switch (line parity).  Before the reference fix the burst was rotated by 2 pi fsc v0 against the
    bars (286.4 deg NTSC, 199.1 deg PAL) and this failed by hundreds of degrees."""
    path, truth = gen(name, *args)
    fs = truth["runs"][0]["fs"]
    pal = std == "pal"
    fsc = 4433618.75 if pal else 3579545.45          # the standards' subcarrier frequencies
    nl = 625 if pal else 525
    v0 = 10.5 if pal else 10.0                       # active video starts here (both standards' bars patterns)
    us = fs * 1e-6
    z = iq_stats.read_lanes(path, "single")[0][0]
    # raw difference phase, not iq_stats.discriminator: this file is generated with --dc-a 0,0, zero I/Q
    # imbalance and a constant envelope, so d[k] = arg(z[k+1] conj z[k]) holds the video, chroma included,
    # exactly at t = (k + 0.5) / fs; removing the mean would tilt every fitted phase by a signal-dependent
    # fraction of a degree
    d = np.angle(z[1:] * np.conj(z[:-1]))
    par = {0: 0, 1: 0}
    for x in truth["lines"]:
        if x[4] < 0 or x[7]:
            continue
        k0 = x[0] - 0.5                              # 0H on the discriminator index
        if k0 < 2 * us or k0 + (v0 + 52.0) * us + 3 >= len(d):
            continue
        line = (x[2] // 2) * nl + x[1]               # absolute line number -> V-switch parity
        vsw = -1.0 if (pal and line % 2) else 1.0

        def fit(u_a, u_b):
            ka, kb = int(round(k0 + u_a * us)), int(round(k0 + u_b * us))
            t = (np.arange(ka, kb) + 0.5) / fs
            return fit_tone_phase(d[ka:kb], t, fsc)

        ph_burst, amp_burst = fit(5.85, 7.70)        # inside the plateau of the 5.6..7.9 us burst window
        assert amp_burst > 0.12, (std, line, amp_burst)
        burst_ref = 180.0 if not pal else vsw * 135.0
        for bi, (bname, beta) in enumerate(eia_bar_angles(), start=1):
            ph, amp = fit(v0 + bi * 6.5 + 0.5, v0 + (bi + 1) * 6.5 - 0.5)
            assert amp > 0.25, (std, line, bname, amp)
            delta = (ph - ph_burst + 180.0) % 360.0 - 180.0
            want = (vsw * beta - burst_ref + 180.0) % 360.0 - 180.0
            assert abs(delta - want) < 0.75, (std, line, bname, delta, want)   # the table rounds to whole degrees
        par[line % 2] += 1
    assert par[0] > 20 and par[1] > 20, par          # both line parities (both V-switch states for PAL) measured


def test_bars_burst_to_bar_phase_ntsc():
    check_burst_to_bar_phase("bars_ph_ntsc.iq", ["--pattern", "bars", "--start-line", "200", "--seed", "31",
                                                 "--cn-a", "80", "--dc-a", "0,0", "--iq-amp-a", "0",
                                                 "--iq-phase-a", "0"], "ntsc")


def test_bars_burst_to_bar_phase_pal():
    check_burst_to_bar_phase("bars_ph_pal.iq", ["--pattern", "bars", "--standard", "pal", "--start-line", "250",
                                                "--seed", "32", "--cn-a", "80", "--dc-a", "0,0", "--iq-amp-a", "0",
                                                "--iq-phase-a", "0"], "pal")


def test_invalid_cli_values_rejected():
    # invalid --fs / --duration / --switch-s must be a clear argparse error (exit 2) naming the option, not a
    # traceback later (float('banana')), not an infinite loop (--switch-s 0), not an empty file (--duration 0)
    bad = ((["--fs", "banana"], "--fs"), (["--fs", "0"], "--fs"), (["--fs", "-3"], "--fs"),
           (["--fs", "nan"], "--fs"), (["--fs", "20e6"], "--fs"),
           (["--duration", "0"], "--duration"), (["--duration", "-1"], "--duration"),
           (["--duration", "x"], "--duration"), (["--duration", "inf"], "--duration"),
           (["--switch-s", "0"], "--switch-s"), (["--switch-s", "-0.25"], "--switch-s"),
           (["--switch-s", "nan"], "--switch-s"))
    for args, needle in bad:
        out = os.path.join(tmpdir(), "bad.iq")
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                gen_iq.main([out, *args])
        except SystemExit as e:
            assert e.code == 2, (args, e.code)
        else:
            raise AssertionError(f"gen_iq accepted invalid arguments {args}")
        msg = err.getvalue()
        assert needle in msg and "error:" in msg, (args, msg)
        assert not os.path.exists(out) and not os.path.exists(out + ".json"), args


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
