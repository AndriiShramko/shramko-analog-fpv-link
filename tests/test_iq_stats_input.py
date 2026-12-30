# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bad-input handling of demod/synth/iq_stats.py (issue #291).

A missing or too-short recording must give one line naming the file and the reason, a non-zero exit code, and no
normal output (so --json never leaves a script with half a result). A small good file must still be measured.

Run: python -X utf8 -I -m pytest -q tests/test_iq_stats_input.py   (or, without pytest:
python -X utf8 -I tests/test_iq_stats_input.py)
"""
import contextlib
import importlib.util
import io
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IQ_STATS = os.path.join(ROOT, "demod", "synth", "iq_stats.py")


def have_numpy():
    """iq_stats.py imports numpy; without it even a good file cannot be measured."""
    try:
        return importlib.util.find_spec("numpy") is not None
    except (ImportError, ValueError):
        return False


def run_iq(*args):
    return subprocess.run([sys.executable, "-X", "utf8", "-I", IQ_STATS, *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


@unittest.skipUnless(have_numpy(), "numpy is required by iq_stats.py")
class TestIqStatsInput(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="iq_stats_input_")
        self.addCleanup(shutil.rmtree, self.dir)

    def path(self, name):
        return os.path.join(self.dir, name)

    def write(self, name, data):
        path = self.path(name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def assert_rejected(self, path, reason):
        for extra in ((), ("--json",)):
            r = run_iq(path, "single", *extra)
            self.assertNotEqual(r.returncode, 0, (extra, r.stdout, r.stderr))
            self.assertEqual(r.stdout, "", (extra, r.stdout))
            lines = [line for line in r.stderr.splitlines() if line.strip()]
            self.assertEqual(len(lines), 1, (extra, r.stderr))
            self.assertIn(os.path.basename(path), lines[0])
            self.assertIn(reason, lines[0].lower())
            self.assertNotIn("Traceback", r.stderr)

    def test_empty_file_is_reported(self):
        self.assert_rejected(self.write("empty.iq", b""), "empty")

    def test_two_byte_file_is_reported(self):
        # 2 bytes hold half a complex sample, not the two samples the discriminator needs
        self.assert_rejected(self.write("two.iq", b"\x01\x02"), "too short")

    def test_missing_file_is_reported(self):
        path = self.path("missing.iq")
        self.assertFalse(os.path.exists(path))
        self.assert_rejected(path, "missing")

    def test_name_with_a_line_break_stays_on_one_line(self):
        path = self.path("no\nsuch.iq")
        for extra in ((), ("--json",)):
            r = run_iq(path, "single", *extra)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(r.stdout, "")
            self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
            self.assertIn("no\\nsuch.iq", r.stderr)

    def test_one_byte_short_of_two_samples_per_lane_is_rejected(self):
        for layout, size in (("single", 6), ("single", 7), ("pair", 8), ("pair", 15)):
            path = self.write("short.iq", bytes(range(1, size + 1)))
            for extra in ((), ("--json",)):
                with self.subTest(layout=layout, size=size, extra=extra):
                    r = run_iq(path, layout, *extra)
                    self.assertEqual(r.returncode, 1, r.stderr)
                    self.assertEqual(r.stdout, "")
                    self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
                    self.assertIn("too short: %d bytes" % size, r.stderr)

    def test_exactly_two_samples_per_lane_is_accepted(self):
        for layout, values in (("single", (100, 200, -300, 50)),
                               ("pair", (100, 200, -70, 15, -300, 50, 900, -400))):
            path = self.write("two.iq", struct.pack("<%dh" % len(values), *values))
            for extra in ((), ("--json",)):
                with self.subTest(layout=layout, extra=extra):
                    r = run_iq(path, layout, *extra)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual(r.stderr, "")
                    if extra:
                        self.assertEqual(json.loads(r.stdout)["samples"], 2)
                    else:
                        self.assertIn("lane 0", r.stdout)

    def test_not_a_regular_file_is_reported(self):
        path = self.path("folder.iq")
        os.mkdir(path)
        self.assert_rejected(path, "not a regular file")

    def test_read_errors_are_reported(self):
        # Simulated: file permissions cannot make a file unreadable on every system.
        spec = importlib.util.spec_from_file_location("iq_stats_under_test", IQ_STATS)
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        path = self.write("data.iq", bytes(16))
        for owner, name, error in ((tool.os.path, "getsize", OSError(13, "Permission denied")),
                                   (tool.np, "fromfile", OSError(13, "Permission denied")),
                                   (tool.np, "fromfile", ValueError("partial element"))):
            with self.subTest(call=name, error=type(error).__name__):
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.object(owner, name, side_effect=error), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = tool.main([path, "single", "--json"])
                self.assertEqual(code, 1)
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(len(err.getvalue().splitlines()), 1, err.getvalue())
                self.assertIn("cannot read:", err.getvalue())

    def test_small_good_file_still_works(self):
        values = []
        for k in range(128):                              # 128 complex samples, a well-formed little recording
            values += [int(round(800 * math.sin(2 * math.pi * k / 17))),
                       int(round(600 * math.cos(2 * math.pi * k / 13))) + 100]
        path = self.write("good.iq", struct.pack("<%dh" % len(values), *values))

        r = run_iq(path, "single")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        self.assertIn("good.iq", r.stdout)
        self.assertIn("lane 0", r.stdout)
        self.assertIn("rms_z=", r.stdout)

        rj = run_iq(path, "single", "--json")
        self.assertEqual(rj.returncode, 0, rj.stderr)
        result = json.loads(rj.stdout)
        self.assertEqual(result["samples"], 128)
        self.assertEqual(len(result["lanes"]), 1)
        self.assertEqual(result["lanes"][0]["peak"], max(abs(v) for v in values))


if __name__ == "__main__":
    unittest.main()
