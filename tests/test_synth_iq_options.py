# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for demod/synth/gen_iq.py option validation (issue #286): a wrong option value is rejected at read time
with the tool's usual short message naming the option and a good-value example, exit code 2 — the way --start-line
already behaves. The signal for correct options is unchanged (test_synth_iq.py covers it and must pass untouched).

Run: python -X utf8 -I -m pytest -q tests/test_synth_iq_options.py   (or, without pytest:
python -X utf8 -I tests/test_synth_iq_options.py)
"""
import contextlib
import io
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNTH = os.path.join(ROOT, "demod", "synth")
sys.path.insert(0, SYNTH)
import gen_iq  # noqa: E402

try:
    import pytest  # noqa: F401  (kept for parity with the other synth tests)
except ImportError:
    pytest = None


def _run(*args):
    """Run gen_iq.main with a throwaway output path; return (exit_code, stderr_text). exit_code is 0 when main
    returned normally, otherwise the SystemExit code (ap.error / argparse exits with 2)."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o.iq")
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                rc = gen_iq.main([out, *args])
        except SystemExit as e:
            return e.code, err.getvalue()
        return rc, err.getvalue()


def _rejected(*args):
    code, err = _run(*args)
    assert code == 2, (args, code, err)
    return err


def test_dc_a_with_one_number_is_rejected():
    err = _rejected("--dc-a", "5")
    assert "--dc-a" in err and "-40,10" in err, err


def test_dc_b_with_one_number_is_rejected():
    err = _rejected("--dc-b", "5")
    assert "--dc-b" in err and "10,-30" in err, err


def test_fs_that_is_not_a_number_is_rejected():
    err = _rejected("--fs", "abc")
    assert "--fs" in err and "15.36e6" in err, err


def test_fs_zero_is_rejected():
    err = _rejected("--fs", "0")
    assert "--fs" in err and "15.36e6" in err, err


def test_duration_zero_is_rejected():
    err = _rejected("--duration", "0")
    assert "--duration" in err and "0.01" in err, err


def test_a_normal_call_still_works():
    code, err = _run("--duration", "0.001", "--start-line", "200", "--seed", "1")
    assert code == 0, (code, err)


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            print("PASS", name)
        except Exception as e:                        # noqa: BLE001
            failed += 1
            print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if failed else 0)