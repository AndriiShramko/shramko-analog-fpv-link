# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the --dc-a / --dc-b check of demod/synth/gen_iq.py (issue #286): a wrong value is rejected at read time
with a short message naming the option and an example that works, exit code 2. --fs, --duration and --switch-s are
covered in test_synth_iq.py (#313). The signal for correct options is unchanged (test_synth_iq.py covers it and must pass untouched).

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


def test_wrong_dc_values_are_rejected_with_an_example():
    for opt in ("--dc-a", "--dc-b"):
        for value in ("5", "1,2,3", "a,b", "", "nan,1", "1,inf"):
            err = _rejected(f"{opt}={value}")
            assert opt in err and "--dc-a=-40,10" in err and "Traceback" not in err, (opt, value, err)


def test_the_example_in_the_message_works():
    code, err = _run("--dc-a=-40,10", "--duration", "0.001", "--start-line", "200", "--seed", "1")
    assert code == 0, (code, err)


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