# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the daemon_r13gw FM-CVBS demodulator's progressive chroma stage (issue #73).

The progressive chroma (ported from OpenDJI's fm_cvbs_demod.c, MIT) replaces the all-or-nothing colour
gate with an SNR-driven degradation: a smoothed burst SNR estimate picks a chroma stage (0 = full
chroma, 1/2 = progressive U/V line averaging, 3 = chroma off) with +2 dB hysteresis.  These tests feed
the real decoder (compiled from release/next/source/daemon_r13gw/fm_cvbs_demod.c) synthetic NTSC colour
bars at rising noise through demod/synth/progressive_probe.c and assert the SNR estimate falls and the
chroma stage rises.  Needs a C compiler: $CC, else cc, clang, gcc or `python -m ziglang cc`; the tests
are skipped without one.

Run: python -X utf8 -I -m pytest -q tests      (or, without pytest: python -X utf8 -I tests/test_progressive_chroma.py)
"""
import atexit
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNTH = os.path.join(ROOT, "demod", "synth")
CHROMA = os.path.join(ROOT, "demod", "dsp", "chroma")
DEMOD = os.path.join(ROOT, "release", "next", "source", "daemon_r13gw")
sys.path.insert(0, CHROMA)
import chroma  # noqa: E402

try:
    import pytest
    _Skip = pytest.skip.Exception
except ImportError:                                    # plain runner
    pytest = None

    class _Skip(Exception):
        pass

_TMP = None
_PROBE = []

NSAMP = 700000
RATE = 15360000


def tmpdir():
    """Session temporary directory, created on first use and removed at exit (import must not allocate)."""
    global _TMP
    if _TMP is None:
        _TMP = tempfile.mkdtemp(prefix="prog_chroma_")
        atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
    return _TMP


def skip(msg):
    raise _Skip(msg)


def probe_bin():
    if _PROBE:
        return _PROBE[0]
    out = os.path.join(tmpdir(), "progressive_probe")
    src = os.path.join(SYNTH, "progressive_probe.c")
    demod_c = os.path.join(DEMOD, "fm_cvbs_demod.c")
    cands = []
    if os.environ.get("CC"):
        cands.append(os.environ["CC"].split())
    cands += [[c] for c in ("cc", "clang", "gcc") if shutil.which(c)]
    cands.append([sys.executable, "-m", "ziglang", "cc"])
    for cc in cands:
        try:
            r = subprocess.run(cc + ["-O2", "-I", DEMOD, "-o", out, src, demod_c],
                               capture_output=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0 and os.path.exists(out):
            _PROBE.append(out)
            return out
    skip("no C compiler for the progressive-chroma probe")


def run_probe(noise):
    """Synthetic NTSC colour bars (burst_rad calibrated so the burst lands mid colour-killer window),
    Gaussian phase noise at `noise` rad/sample, quantised to the FM-S8 int8 contract, through the decoder
    probe.  Returns the parsed lock / SNR / chroma-stage diagnostics."""
    vf, _ = chroma.gen_colorbars(NSAMP, burst_rad=0.7)
    if noise > 0.0:
        rng = np.random.default_rng(1000 + int(noise * 100))
        vf = vf + rng.normal(0.0, noise, NSAMP)
    path = os.path.join(tmpdir(), "prog_%03d.i8" % int(noise * 1000))
    chroma.quantise_int8(vf).tofile(path)
    r = subprocess.run([probe_bin(), path, str(RATE)], capture_output=True, text=True, check=True)
    diag = {}
    for tok in r.stdout.replace("progressive_probe:", "").split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            diag[k] = v
    return {"color_locked": int(diag["color_locked"]),
            "est_snr_db": float(diag["est_snr_db"]),
            "chroma_stage": int(diag["chroma_stage"])}


def test_clean_signal_locks_color_at_full_chroma():
    d = run_probe(0.0)
    assert d["color_locked"] == 1, d
    assert d["chroma_stage"] == 0, d          # clean signal -> full chroma, no U/V line averaging
    assert d["est_snr_db"] > 20.0, d          # the smoothed burst SNR estimate is high on a clean signal


def test_progressive_chroma_degrades_with_noise():
    clean = run_probe(0.0)
    mid = run_probe(0.15)
    heavy = run_probe(0.35)
    # the smoothed burst SNR estimate falls as the noise rises ...
    assert clean["est_snr_db"] > mid["est_snr_db"] > heavy["est_snr_db"], (clean, mid, heavy)
    # ... and the chroma stage rises with it (progressive degradation; it never improves under noise)
    assert clean["chroma_stage"] <= mid["chroma_stage"] <= heavy["chroma_stage"], (clean, mid, heavy)
    assert clean["chroma_stage"] == 0 and heavy["chroma_stage"] >= 1, (clean, heavy)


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