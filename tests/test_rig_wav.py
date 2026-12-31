"""rig_analyze.py wav must read 24-bit files and explain a file it cannot use (issue #309)."""
import os
import re
import subprocess
import sys
import wave

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "docs", "latency", "tools", "rig_analyze.py")
FS = 48000
DELAY_MS = 30


def _recording():
    """Two light sensors, -0.5..0.5: steps on the stimulus, the same steps DELAY_MS later on the eyepiece."""
    n = 6 * FS
    t = np.arange(n) / FS
    stim = (t % 0.5 >= 0.25) - 0.5
    eye = np.roll(stim, DELAY_MS * FS // 1000) + 0.02 * np.sin(2 * np.pi * 100 * t)
    return np.stack([stim, eye], axis=1)


def _run(path, x, bits, *args):
    if bits == 8:
        raw = (x * 200 + 128).astype(np.uint8).tobytes()
    else:
        s = (x * 1.6 * 2 ** (bits - 1)).astype("<i4")
        raw = s.view(np.uint8).reshape(-1, 4)[:, :bits // 8].tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(bits // 8)
        w.setframerate(FS)
        w.writeframes(raw)
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", TOOL, "wav", str(path), *args],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


@pytest.mark.parametrize("bits", [16, 24, 32])
def test_known_delay(tmp_path, bits):
    r = _run(tmp_path / "rec.wav", _recording(), bits)
    assert r.returncode == 0, r.stderr
    mid = re.search(r"mid\(50%\)\s+n=\s*(\d+) .*median\s+([\d.]+)", r.stdout)
    assert int(mid[1]) >= 20
    assert abs(float(mid[2]) - DELAY_MS) < 0.1
    assert r.stdout == _run(tmp_path / "ref.wav", _recording(), 16).stdout


def _assert_one_line(r, *parts):
    assert r.returncode == 1
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1
    for part in parts:
        assert part in r.stderr


def test_8_bit_is_refused(tmp_path):
    _assert_one_line(_run(tmp_path / "rec.wav", _recording(), 8), "rec.wav", "8-bit", "16, 24 or 32 bit")


def test_single_channel_is_refused(tmp_path):
    _assert_one_line(_run(tmp_path / "rec.wav", _recording()[:, :1], 16), "rec.wav", "1 channel", "--mono-mix")


def test_channel_past_the_end_is_refused(tmp_path):
    _assert_one_line(_run(tmp_path / "rec.wav", _recording(), 16, "--eye", "2"), "2 channel", "--eye 2")


def test_single_channel_with_mono_mix(tmp_path):
    stim, eye = _recording().T
    mono = np.where(stim > 0, -0.4, 0) + np.where(eye > 0, 0.4, 0)
    r = _run(tmp_path / "rec.wav", mono[:, None], 24, "--mono-mix")
    assert r.returncode == 0, r.stderr
    assert "eyepiece flicker peak" in r.stdout
