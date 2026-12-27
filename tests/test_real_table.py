"""Tests for real_table.py input handling (issue #330)."""
import json
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "demod", "synth", "real_table.py")


def _run(*files):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", TOOL, *map(str, files)],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )

def test_no_file():
    r = _run()
    assert r.returncode != 0
    assert "Usage" in r.stderr
    assert r.stdout == ""


def test_missing_file(tmp_path):
    f = tmp_path / "missing.json"
    r = _run(f)
    assert r.returncode != 0
    assert "cannot read" in r.stderr
    assert r.stdout == ""



@pytest.mark.parametrize(
    ("path", "encoding"),
    [
        (r"C:\Users\John Smith\recordings\test.iq", "utf-8"),
        ("/home/john/recordings/test.iq", "utf-8"),
        (r"C:\Users\John Smith\recordings\test.iq", "utf-16"),
    ],
)
def test_valid_file(tmp_path, path, encoding):
    f = tmp_path / "valid.json"
    data = {
        "file": path,
        "fs": 20000000,
        "lanes": [{"peak": 42}],
    }
    f.write_text(json.dumps(data), encoding=encoding)

    r = _run(f)
    assert r.returncode == 0
    assert r.stderr == ""
    assert "| test.iq | 20.00 | 0 | – | 42 |" in r.stdout
    assert "John Smith" not in r.stdout
    assert "/home/john" not in r.stdout


@pytest.mark.parametrize("content", ["{invalid", "{}", "[]", "null"])
def test_invalid_file(tmp_path, content):
    f = tmp_path / "invalid.json"
    f.write_text(content, encoding="utf-8")

    r = _run(f)
    assert r.returncode != 0
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1
    assert "Traceback" not in r.stderr




def test_no_partial_table(tmp_path):
    f = tmp_path / "valid.json"
    data = {
        "file": "test.iq",
        "fs": 20000000,
        "lanes": [{"peak": 42}],
    }
    f.write_text(json.dumps(data), encoding="utf-8")

    r = _run(f, tmp_path / "missing.json")
    assert r.returncode != 0
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1
