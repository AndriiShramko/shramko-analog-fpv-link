"""layout_check.py must report a short recording instead of printing nan (issue #310)."""
import os
import subprocess
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "demod", "cvbs_snap", "tools", "layout_check.py")
LONG_IQ = os.path.join(REPO, "demod", "data", "t_a0c.iq")


def _run(*files):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", TOOL, *map(str, files)],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def test_short_file(tmp_path):
    f = tmp_path / "short.iq"
    np.ones((1000, 4), dtype="<i2").tofile(f)
    r = _run(f)
    assert r.returncode == 1
    assert "%s: recording too short: 1000 usable steps, need at least 65536" % f in r.stderr
    assert r.stdout == ""


def test_empty_file(tmp_path):
    f = tmp_path / "empty.iq"
    f.write_bytes(b"")
    r = _run(f)
    assert r.returncode == 1
    assert "0 usable steps" in r.stderr


def test_no_file():
    r = _run()
    assert r.returncode == 2
    assert len(r.stderr.splitlines()) == 1


def test_long_file_after_short_one(tmp_path):
    f = tmp_path / "empty.iq"
    f.write_bytes(b"")
    r = _run(f, LONG_IQ)
    assert r.returncode == 1
    assert "steps 102400" in r.stdout
    assert "rho=0.431 asym=-1.5dB hf=0.242 clk=38.5" in r.stdout


def test_missing_file_is_reported_and_later_files_are_checked(tmp_path):
    missing = tmp_path / "missing.iq"
    r = _run(missing, LONG_IQ)
    assert r.returncode == 1
    assert "cannot read file" in r.stderr
    assert "missing.iq" in r.stderr
    assert len(r.stderr.splitlines()) == 1
    assert "steps 102400" in r.stdout
    assert "rho=0.431 asym=-1.5dB hf=0.242 clk=38.5" in r.stdout
