import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "docs" / "latency" / "tools" / "g2g_model.py"


def _run(*args):
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def test_n_zero_rejected():
    res = _run("--n", "0")
    assert res.returncode == 2
    assert "--n" in res.stderr
    assert "DISPLAY-ROUTE.md" not in res.stdout


def test_n_negative_rejected():
    res = _run("--n", "-5")
    assert res.returncode == 2
    assert "--n" in res.stderr
    assert "DISPLAY-ROUTE.md" not in res.stdout


def test_seed_negative_rejected():
    res = _run("--seed", "-1")
    assert res.returncode == 2
    assert "--seed" in res.stderr
    assert "DISPLAY-ROUTE.md" not in res.stdout


def test_n_one_succeeds():
    res = _run("--n", "1", "--seed", "1")
    assert res.returncode == 0
    assert "whole picture" in res.stdout