# -*- coding: utf-8 -*-
"""Tests for tools/analyze_sparrow2/scan_images.py (issue #300).

The tool must refuse a folder that holds none of the known images instead of
writing an all-"absent" report. Only small made-up files are used; no firmware.
"""

import contextlib
import hashlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "tools", "analyze_sparrow2", "scan_images.py")


class ScanImagesInvalidFolderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="scan-images-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.report = os.path.join(self.tmp, "report.md")

    def run_tool(self, image_dir):
        return subprocess.run(
            [sys.executable, "-X", "utf8", "-I", SCRIPT, image_dir, "-o", self.report],
            capture_output=True, text=True, encoding="utf-8", timeout=60,
        )

    def output(self, proc):
        return (proc.stdout or "") + (proc.stderr or "")

    def test_empty_folder_exits_2_and_writes_no_report(self):
        folder = os.path.join(self.tmp, "empty")
        os.makedirs(folder)
        proc = self.run_tool(folder)
        self.assertEqual(proc.returncode, 2, self.output(proc))
        self.assertIn(folder, self.output(proc))
        self.assertFalse(os.path.exists(self.report), "report must not be created")

    def test_missing_folder_exits_2_and_writes_no_report(self):
        folder = os.path.join(self.tmp, "no-such-folder")
        proc = self.run_tool(folder)
        self.assertEqual(proc.returncode, 2, self.output(proc))
        self.assertIn(folder, self.output(proc))
        self.assertFalse(os.path.exists(self.report), "report must not be created")

    def test_folder_name_with_a_line_break_stays_on_one_line(self):
        folder = os.path.join(self.tmp, "no\nsuch")
        proc = self.run_tool(folder)
        self.assertEqual(proc.returncode, 2, self.output(proc))
        self.assertEqual(len(proc.stderr.splitlines()), 1, self.output(proc))
        self.assertIn("no\\nsuch", self.output(proc))
        self.assertFalse(os.path.exists(self.report), "report must not be created")

    def test_no_known_images_message_stays_on_one_line(self):
        # Windows cannot create a folder with a line break in its name, so call
        # main() and only pretend that this folder exists.
        spec = importlib.util.spec_from_file_location("scan_images_under_test", SCRIPT)
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        folder = os.path.join(self.tmp, "no\nimages")
        err = io.StringIO()
        with mock.patch.object(sys, "argv", ["scan_images.py", folder]), \
                mock.patch.object(tool.os.path, "isdir", return_value=True), \
                contextlib.redirect_stderr(err), \
                self.assertRaises(SystemExit) as raised:
            tool.main()
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(len(err.getvalue().splitlines()), 1, err.getvalue())
        self.assertIn("no known", err.getvalue())
        self.assertIn("no\\nimages", err.getvalue())

    def test_invalid_folder_leaves_an_existing_report_unchanged(self):
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        for folder in (empty, os.path.join(self.tmp, "no-such-folder")):
            with open(self.report, "wb") as fh:
                fh.write(b"earlier report\n")
            proc = self.run_tool(folder)
            self.assertEqual(proc.returncode, 2, self.output(proc))
            with open(self.report, "rb") as fh:
                self.assertEqual(fh.read(), b"earlier report\n", folder)

    def test_folder_with_made_up_cp_img_still_scans(self):
        folder = os.path.join(self.tmp, "images")
        os.makedirs(folder)
        data = b"hello analog channel 5658 plain text\n"
        with open(os.path.join(folder, "cp.img"), "wb") as fh:
            fh.write(data)
        proc = self.run_tool(folder)
        self.assertEqual(proc.returncode, 0, self.output(proc))
        self.assertTrue(os.path.exists(self.report), "report must be created")
        with open(self.report, encoding="utf-8") as fh:
            report = fh.read()
        self.assertIn("| cp.img | %s |" % hashlib.sha256(data).hexdigest(), report)
        self.assertNotIn("| cp.img | *absent*", report)


if __name__ == "__main__":
    unittest.main()
