# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for demod/synth/analog_signal.py (vendored from neonlightzz, issue #227).

analog_signal.py is the standards-accurate reference I/Q source: it builds each sample
from continuous time, so a frame carries the exact fractional samples-per-line of the
standard (PAL 614400, NTSC 512512 at 15.36 MSPS) where gen_iq.py rounds every line to an
integer. The first group of tests pins that exact timing -- the whole point of vendoring
it -- plus the interleaved int16 I/Q format frame_to_iq() emits, so the two generators
stay interchangeable at the decoder seam.

The decoder seam (test_cvbs_snap_acquires_lines_from_analog_signal) also checks that
analog_signal's I/Q flows through the real cvbs_snap decoder: both PAL and NTSC are
acquired end to end (vertical reference found, lines written). NTSC needed a fix
(#228): analog_signal's original densely serrated NTSC vertical sync (1 us notches
every 4.7 us) chopped the sync into H-sized segments, so no pulse reached cvbs_snap's
>=18 us "broad" threshold (classify() in demod/cvbs_snap/cvbs_snap.c) and the vertical-
reference detection found no field anchor for NTSC. The vendored serration notch spacing
was widened to the half-line rate (~31.78 us, where gen_iq.py places its 27.1 us broad
pulses), so each vertical-sync half line keeps a >=18 us sync window and the decoder
acquires NTSC lines just as it does PAL's.

Run:  python -X utf8 -I -m pytest -q tests/test_analog_signal.py
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNTH = os.path.join(ROOT, "demod", "synth")
sys.path.insert(0, SYNTH)
import analog_signal  # noqa: E402

FS = 15.36e6

try:
    import pytest
    _Skip = pytest.skip.Exception
except ImportError:                                    # plain runner
    pytest = None

    class _Skip(Exception):
        pass


def test_pal_timing_is_the_exact_standard():
    # 625 lines * 64.00 us at 15.36 MSPS = 614400 samples, 983.04 per line -- exact.
    assert analog_signal.PAL.frame_samples == 614400
    assert analog_signal.PAL.line_samples == Fraction(614400, 625)
    assert float(analog_signal.PAL.line_samples) == 983.04
    assert analog_signal.PAL.fps == 25


def test_ntsc_timing_is_the_exact_standard():
    # 525/59.94 = 30000/1001 fps; the composite frame is exactly 512512 samples.
    assert analog_signal.NTSC.fps == Fraction(30000, 1001)
    assert analog_signal.NTSC.frame_samples == 512512
    assert analog_signal.NTSC.line_samples == Fraction(512512, 525)
    # The docstring's identity: the NTSC line rate is 2*fSC/455 = 15734.2657... Hz,
    # i.e. 976.2133... samples at 15.36 MSPS -- not 976.6, and not 976 on every line.
    assert analog_signal.NTSC.line_rate == 2 * analog_signal.NTSC_FSC / 455
    assert abs(float(analog_signal.NTSC.line_rate) - 15734.265734) < 1e-4
    assert abs(float(FS / analog_signal.NTSC.line_rate) - 512512 / 525) < 1e-9


def test_subcarrier_frequencies_are_the_exact_standards():
    assert analog_signal.NTSC_FSC == Fraction(315000000, 88)     # 3.579545454... MHz
    assert analog_signal.PAL_FSC == Fraction(443361875, 100)     # 4.43361875 MHz


def test_build_frame_respects_the_exact_frame_length():
    # The generator honours the fractional line boundaries: the frame is exactly
    # frame_samples long, no line forced to an integer length.
    pal = analog_signal.build_frame("pal", FS)
    ntsc = analog_signal.build_frame("ntsc", FS)
    assert pal.dtype == np.float32 and pal.size == 614400
    assert ntsc.dtype == np.float32 and ntsc.size == 512512
    # Levels stay inside the composite-video range the FM stage expects.
    assert float(pal.min()) >= 0.0 and float(pal.max()) <= 1.0
    assert float(ntsc.min()) >= 0.0 and float(ntsc.max()) <= 1.0


def test_frame_to_iq_emits_the_interleaved_int16_format():
    # The decoder seam: interleaved little-endian int16 [I,Q], 2 samples per frame sample,
    # the same layout gen_iq.py writes for a single lane.
    frame = analog_signal.build_frame("ntsc", FS)
    iq = analog_signal.frame_to_iq(frame, FS)
    assert iq.dtype == np.dtype("<i2")
    assert iq.size == 2 * 512512
    # Constant-envelope FM: |I,Q| stays at the requested amplitude (noiseless input).
    mag = np.sqrt(iq[0::2].astype(np.float64) ** 2 + iq[1::2].astype(np.float64) ** 2)
    assert abs(float(mag.mean()) - 12000) < 50


def test_add_noise_keeps_the_format_and_is_seeded():
    frame = analog_signal.build_frame("pal", FS)
    clean = analog_signal.frame_to_iq(frame, FS)
    noisy = analog_signal.add_noise(clean, FS, 30.0, seed=7)
    assert noisy.dtype == np.dtype("<i2") and noisy.size == clean.size
    again = analog_signal.add_noise(clean, FS, 30.0, seed=7)
    assert np.array_equal(noisy, again)          # same seed -> identical
    assert not np.array_equal(noisy, clean)      # noise actually changed it


# --- CLI input checks: refuse settings that would make a broken recording --------------

def _main_code(args):
    """Run analog_signal.main(args) quietly and return its exit code."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            return analog_signal.main(args)
        except SystemExit as e:
            return e.code


def _assert_refused(args, output):
    assert _main_code(args) == 2
    assert not os.path.exists(output)


def test_main_refuses_amplitude_above_int16_range():
    with tempfile.TemporaryDirectory() as d:
        output = os.path.join(d, "out.iq")
        _assert_refused(["pal", "--amplitude", "40000", "-o", output], output)


def test_main_refuses_zero_amplitude():
    with tempfile.TemporaryDirectory() as d:
        output = os.path.join(d, "out.iq")
        _assert_refused(["pal", "--amplitude", "0", "-o", output], output)


def test_main_refuses_deviation_above_half_sample_rate():
    with tempfile.TemporaryDirectory() as d:
        output = os.path.join(d, "out.iq")
        _assert_refused(["pal", "--deviation", "9e6", "-o", output], output)


def test_main_refuses_zero_sample_rate():
    with tempfile.TemporaryDirectory() as d:
        output = os.path.join(d, "out.iq")
        _assert_refused(["pal", "--fs", "0", "-o", output], output)


def test_main_refuses_missing_output_folder():
    with tempfile.TemporaryDirectory() as d:
        output = os.path.join(d, "missing", "out.iq")
        _assert_refused(["pal", "-o", output], output)


def test_main_accepts_usual_settings_with_plain_output_name():
    with tempfile.TemporaryDirectory() as d:
        old = os.getcwd()
        os.chdir(d)
        try:
            assert _main_code(["pal", "-o", "out.iq"]) == 0
            assert os.path.getsize("out.iq") == 2 * analog_signal.PAL.frame_samples * 2
        finally:
            os.chdir(old)


# --- the decoder seam: analog_signal I/Q through the real cvbs_snap decoder ------------

_PROBE = None


def _probe_bin():
    """Compile the cvbs_snap test seam (demod/synth/snap_probe.c); skip without a C compiler."""
    global _PROBE
    if _PROBE:
        return _PROBE
    out = os.path.join(tempfile.mkdtemp(prefix="asig_probe_"),
                       "snap_probe" + (".exe" if os.name == "nt" else ""))
    cands = []
    if os.environ.get("CC"):
        cands.append(os.environ["CC"].split())
    cands += [[c] for c in ("cc", "clang", "gcc") if shutil.which(c)]
    cands.append([sys.executable, "-m", "ziglang", "cc"])
    for cc in cands:
        try:
            r = subprocess.run(cc + ["-O2", "-I", os.path.join(ROOT, "demod", "cvbs_snap"),
                                     "-o", out, os.path.join(SYNTH, "snap_probe.c")],
                               capture_output=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0 and os.path.exists(out):
            _PROBE = out
            return out
    raise _Skip("no C compiler for the cvbs_snap decoder probe")


def _decode(std, deviation_hz=2.7e6):
    """Run the compiled cvbs_snap decoder over one analog_signal frame; return its JSON."""
    probe = _probe_bin()
    p = os.path.join(tempfile.mkdtemp(prefix="asig_iq_"), std + ".iq")
    analog_signal.frame_to_iq(analog_signal.build_frame(std, FS), FS,
                              deviation_hz=deviation_hz).tofile(p)
    r = subprocess.run([probe, p, "single", "0", "0"], capture_output=True, text=True, timeout=90)
    return json.loads(r.stdout)


def test_cvbs_snap_acquires_lines_from_analog_signal():
    # PAL end to end: the decoder finds the vertical reference and writes lines.
    pal = _decode("pal")
    assert pal["fs"] == int(FS) and bool(pal["is_pal"]) is True
    assert pal["vref"] == 1 and pal["lines"] > 0
    # NTSC end to end: with the half-line serration spacing (the #228 fix) the
    # decoder finds the vertical reference and writes lines, exactly as it does PAL.
    ntsc = _decode("ntsc")
    assert ntsc["fs"] == int(FS) and bool(ntsc["is_pal"]) is False
    assert ntsc["vref"] == 1 and ntsc["lines"] > 0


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
    sys.exit(1 if failed else 0)