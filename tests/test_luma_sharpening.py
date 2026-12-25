# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the daemon_r13gw FM-CVBS demodulator's optional luma edge peaking
(port of tinkglass-mod-analog PR #60, AGPL-3.0).

The peaking pass (fm_cvbs_demod.c peak_luma_row) is an integer horizontal high-boost
out = clamp(c + ((amt * (2c - left - right) + 32) >> 6)) with amt in {0, 14, 26, 42}/64,
off by default.  These tests feed the real decoder (compiled from
release/next/source/daemon_r13gw/fm_cvbs_demod.c) a synthetic luma-only NTSC colour-bar
signal through demod/synth/sharpen_probe.c and assert:
  * the default (sharpen = 0) decode is deterministic,
  * peaking leaves flat regions of the picture bit-identical (it is a no-op on DC),
  * every changed pixel sits at a bar edge (the high-frequency detail it targets),
  * a higher level deviates at least as much as a lower one.
Needs a C compiler: $CC, else cc, clang, gcc or `python -m ziglang cc`; the tests
are skipped without one.

Run: python -X utf8 -I -m pytest -q tests      (or, without pytest: python -X utf8 -I tests/test_luma_sharpening.py)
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
_BARS = None

NSAMP = 700000
RATE = 15360000


def tmpdir():
    """Session temporary directory, created on first use and removed at exit (import must not allocate)."""
    global _TMP
    if _TMP is None:
        _TMP = tempfile.mkdtemp(prefix="luma_sharp_")
        atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
    return _TMP


def skip(msg):
    raise _Skip(msg)


def probe_bin():
    if _PROBE:
        return _PROBE[0]
    out = os.path.join(tmpdir(), "sharpen_probe")
    src = os.path.join(SYNTH, "sharpen_probe.c")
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
    skip("no C compiler for the luma-sharpening probe")


def bars_file():
    """Synthetic luma-only NTSC colour bars (no chroma, no burst: the composite is the
    pure bar luma, so the decoded flat bars are bit-exactly flat and the peaking no-op
    on DC can be asserted exactly), quantised to the FM-S8 int8 contract."""
    global _BARS
    if _BARS is None:
        vf, _ = chroma.gen_colorbars(NSAMP, chroma_rad=0.0, burst_rad=0.0)
        _BARS = os.path.join(tmpdir(), "bars.i8")
        chroma.quantise_int8(vf).tofile(_BARS)
    return _BARS


def run_probe(sharpen):
    """Run the decoder probe at the given sharpen level; return the rendered luma
    plane (out_h x 640, int32) of the ARGB8888 framebuffer."""
    out = os.path.join(tmpdir(), "fb_%d.fb" % sharpen)
    r = subprocess.run([probe_bin(), bars_file(), str(RATE), str(sharpen), out],
                       capture_output=True, text=True, check=True)
    assert "sharpen_probe:" in r.stdout, r.stdout
    fb = np.fromfile(out, dtype=np.uint32)
    h = fb.size // 640
    assert h > 0 and fb.size == h * 640
    return ((fb.reshape(h, 640) >> 8) & 0xff).astype(np.int32)   # mono: r == g == b == luma


def test_sharpen_default_is_deterministic():
    a = run_probe(0)
    b = run_probe(0)
    assert np.array_equal(a, b)


def test_sharpen_peaks_edges_and_leaves_flat_untouched():
    base = run_probe(0)
    sharp = run_probe(1)
    assert not np.array_equal(base, sharp)              # peaking actually changes the picture

    # flat neighbourhoods: hp == 0, so the peak is a no-op and the pixels stay bit-identical
    flat = (base[:, 1:-1] == base[:, :-2]) & (base[:, 1:-1] == base[:, 2:])
    assert flat.sum() > 640 * 100                       # the bars really are mostly flat
    assert np.array_equal(sharp[:, 1:-1][flat], base[:, 1:-1][flat])

    # every changed pixel sits within one pixel of a bar edge (the 3-tap peak window)
    diff = sharp != base
    assert diff.sum() > 0
    grad = np.abs(np.diff(base, axis=1)) > 0            # (h, 639): gradient between x and x+1
    edge = np.zeros_like(diff)
    edge[:, :-1] |= grad
    edge[:, 1:] |= grad
    edge_d = edge.copy()                                # dilate by one: the window reaches out
    edge_d[:, 1:] |= edge[:, :-1]
    edge_d[:, :-1] |= edge[:, 1:]
    assert (diff & ~edge_d).sum() == 0


def test_sharpen_higher_level_deviates_at_least_as_much():
    base = run_probe(0)
    low = int(np.abs(run_probe(1) - base).sum())
    high = int(np.abs(run_probe(3) - base).sum())
    assert high >= low and high > 0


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