# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for tester/run_t0_offline.py input checking (issue #314).

A missing or empty demod/data/SHA256SUMS.txt, or a recording from CASES that
is not listed in it, must be a FAIL that names the file. These tests use small
made-up files in a temporary folder and never need a C compiler, a radio, or
goggles. Written to run under both pytest and unittest.

The tests drive the module the way the script itself does: they point
`run_t0_offline.DATA` at the temporary folder and call `check_sumfile()` /
`main()` with no arguments (and `sys.argv` set for the option cases), so they
exercise the same interface in the old and the new code.
"""
import contextlib
import hashlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tester"))
import run_t0_offline as t0  # noqa: E402


class T0InputsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t0-inputs-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self._orig_data = t0.DATA
        self._orig_argv = sys.argv
        self.addCleanup(self._restore)

    def _restore(self):
        t0.DATA = self._orig_data
        sys.argv = self._orig_argv

    def make_data(self):
        """Create the five CASES recordings as small made-up files."""
        for name, _layout, _env, _lines, _clicks in t0.CASES:
            with open(os.path.join(self.tmp, name), "wb") as f:
                f.write(b"made-up-" + name.encode("utf-8"))
        t0.DATA = self.tmp

    def digest(self, name):
        with open(os.path.join(self.tmp, name), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def sums(self, names):
        """Write a SHA256SUMS.txt listing the given names with correct hashes."""
        lines = [f"{self.digest(name)}  {name}" for name in names]
        with open(os.path.join(self.tmp, "SHA256SUMS.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def check(self):
        """Run check_sumfile() against t0.DATA, capturing stdout."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            result = t0.check_sumfile()
        return result, buf.getvalue()

    def run_main(self, argv):
        """Run main() with the given args in sys.argv, capturing stdout."""
        sys.argv = ["run_t0_offline.py"] + argv
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = t0.main()
        return code, buf.getvalue()

    def test_missing_sumfile_fails(self):
        self.make_data()
        result, out = self.check()
        self.assertFalse(result)
        self.assertIn("SHA256SUMS.txt", out)

    def test_main_stops_at_a_missing_sumfile(self):
        self.make_data()
        with mock.patch.object(t0, "find_compiler") as find, \
                mock.patch.object(t0, "build_decode_data") as build, \
                mock.patch.object(t0, "run_case") as run_case:
            code, out = self.run_main([])
        self.assertEqual(code, 1, out)
        self.assertIn("SHA256SUMS.txt", out)
        self.assertIn("RESULT: FAIL", out)
        find.assert_not_called()
        build.assert_not_called()
        run_case.assert_not_called()

    def test_empty_sumfile_fails(self):
        self.make_data()
        open(os.path.join(self.tmp, "SHA256SUMS.txt"), "w", encoding="utf-8").close()
        result, out = self.check()
        self.assertFalse(result)
        self.assertIn("empty", out)

    def test_one_recording_not_listed_fails(self):
        self.make_data()
        names = [c[0] for c in t0.CASES]
        self.sums(names[:-1])  # drop the last recording (b5_0c.iq)
        result, out = self.check()
        self.assertFalse(result)
        self.assertIn(names[-1], out)

    def test_complete_list_passes(self):
        self.make_data()
        self.sums([c[0] for c in t0.CASES])
        result, _out = self.check()
        self.assertTrue(result)

    def test_duplicate_line_wrong_then_right_hash_fails(self):
        self.make_data()
        names = [c[0] for c in t0.CASES]
        lines = [f"{self.digest(name)}  {name}" for name in names]
        # A wrong-hash line for s8_1.iq before its correct line must still fail.
        lines.insert(0, "0" * 64 + "  s8_1.iq")
        with open(os.path.join(self.tmp, "SHA256SUMS.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        result, out = self.check()
        self.assertFalse(result)
        self.assertIn("s8_1.iq", out)

    def test_dot_slash_name_is_accepted(self):
        self.make_data()
        names = [c[0] for c in t0.CASES]
        lines = [f"{self.digest(name)}  {name}" for name in names]
        # `./s8_1.iq` must be treated as the base name `s8_1.iq`.
        lines[0] = f"{self.digest(names[0])}  ./{names[0]}"
        with open(os.path.join(self.tmp, "SHA256SUMS.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        result, out = self.check()
        self.assertTrue(result, out)

    def test_unknown_option_with_a_line_break_stays_on_one_line(self):
        code, out = self.run_main(["--bad\noption"])
        self.assertEqual(code, 2)
        self.assertEqual(len(out.splitlines()), 1, out)
        self.assertIn("--bad\\noption", out)

    def test_unknown_option_stops(self):
        code, out = self.run_main(["--bogus"])
        self.assertNotEqual(code, 0)
        self.assertIn("unknown option", out)

    def test_help_prints_usage(self):
        code, out = self.run_main(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("Usage", out)

    def test_help_then_unknown_stops(self):
        code, out = self.run_main(["--help", "--bogus"])
        self.assertNotEqual(code, 0)
        self.assertIn("unknown option", out)

    def test_unknown_then_help_stops(self):
        code, out = self.run_main(["--bogus", "--help"])
        self.assertNotEqual(code, 0)
        self.assertIn("unknown option", out)


if __name__ == "__main__":
    unittest.main()
