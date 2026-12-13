#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline tests for release/oneclick/release_oneclick.py and .github/workflows/release-oneclick.yml."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
RELEASE_PY = os.path.join(HERE, "release_oneclick.py")
WORKFLOW_YML = os.path.join(REPO, ".github", "workflows", "release-oneclick.yml")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class TestReleaseOneclick(unittest.TestCase):
    def test_reproducible_build_sha256_and_provenance(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            out1 = os.path.join(tmp, "out1")
            out2 = os.path.join(tmp, "out2")
            for idx, out in enumerate((out1, out2), 1):
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-X",
                        "utf8",
                        "-I",
                        RELEASE_PY,
                        "--tag",
                        "v0.3.1-alpha-oneclick",
                        "--out",
                        out,
                        "--repo",
                        REPO,
                        "--skip-main-check",
                        "--allow-dirty",
                        "--run-url",
                        f"https://example.invalid/runs/{idx}",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

            zips1 = [f for f in os.listdir(out1) if f.endswith(".zip")]
            self.assertEqual(len(zips1), 1)
            zname = zips1[0]
            z1 = os.path.join(out1, zname)
            z2 = os.path.join(out2, zname)
            self.assertEqual(sha256_file(z1), sha256_file(z2))

            with open(z1 + ".sha256", encoding="utf-8") as fh:
                sha_txt = fh.read().strip()
            self.assertEqual(sha_txt, f"{sha256_file(z1)} *{zname}")

            with open(z1 + ".provenance.txt", encoding="utf-8") as fh:
                prov_txt = fh.read()
            self.assertIn("tag: v0.3.1-alpha-oneclick\n", prov_txt)
            self.assertIn(f"package_sha256: {sha256_file(z1)}\n", prov_txt)
            self.assertIn("workflow_run_url: https://example.invalid/runs/1\n", prov_txt)
            self.assertIn("release/oneclick/build_oneclick_zip.py\n", prov_txt)
            self.assertIn("release/v0.3.1/SHA256SUMS.txt\n", prov_txt)
            self.assertIn("zip:_oneclick/PACKAGE-SHA256SUMS.txt\n", prov_txt)
            self.assertRegex(prov_txt, r"source_commit: [0-9a-f]{40}")

    def test_rejects_bad_and_mismatched_tags(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            for bad_tag in (
                "v0.3.1-alpha",
                "main",
                "v0.3.1-oneclick;id",
                "../evil-oneclick",
                "v0.3.2-alpha-oneclick",
            ):
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-X",
                        "utf8",
                        "-I",
                        RELEASE_PY,
                        "--tag",
                        bad_tag,
                        "--out",
                        tmp,
                        "--repo",
                        REPO,
                        "--skip-main-check",
                        "--allow-dirty",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(proc.returncode, 0, f"expected refusal for {bad_tag!r}")

    def test_main_ancestry_gate_in_temp_git_repo(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            fake_repo = os.path.join(tmp, "repo")
            shutil.copytree(os.path.join(REPO, "release"), os.path.join(fake_repo, "release"))

            def git(*args: str) -> str:
                p = subprocess.run(["git", "-C", fake_repo, *args], capture_output=True, text=True, check=True)
                return p.stdout.strip()

            git("init", "-b", "main")
            git("config", "user.name", "Test User")
            git("config", "user.email", "test@example.invalid")
            git("add", "release")
            git("commit", "-m", "base on main")
            git("tag", "v0.3.1-alpha-oneclick")

            out_main = os.path.join(tmp, "out_main")
            ok_proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    "-I",
                    os.path.join(fake_repo, "release", "oneclick", "release_oneclick.py"),
                    "--tag",
                    "v0.3.1-alpha-oneclick",
                    "--out",
                    out_main,
                    "--repo",
                    fake_repo,
                    "--main-ref",
                    "main",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok_proc.returncode, 0, ok_proc.stdout + ok_proc.stderr)

            git("checkout", "-b", "side-branch")
            with open(os.path.join(fake_repo, "release", "oneclick", "README.md"), "a", encoding="utf-8") as fh:
                fh.write("\n# off-main test\n")
            git("add", "release/oneclick/README.md")
            git("commit", "-m", "off main commit")
            git("tag", "v0.3.2-alpha-oneclick")

            out_side = os.path.join(tmp, "out_side")
            bad_proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    "-I",
                    os.path.join(fake_repo, "release", "oneclick", "release_oneclick.py"),
                    "--tag",
                    "v0.3.2-alpha-oneclick",
                    "--out",
                    out_side,
                    "--repo",
                    fake_repo,
                    "--main-ref",
                    "main",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_proc.returncode, 0)
            self.assertIn("not an ancestor of main", bad_proc.stderr)

    def test_workflow_security_rules(self) -> None:
        with open(WORKFLOW_YML, encoding="utf-8") as fh:
            text = fh.read()

        non_comment_lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
        non_comment = "\n".join(non_comment_lines)

        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("pull_request_target", non_comment)
        self.assertNotIn("pull_request:", non_comment)
        self.assertIn("persist-credentials: false", non_comment)
        self.assertIn("contents: read", non_comment)
        self.assertIn("contents: write", non_comment)
        self.assertNotIn("write-all", non_comment)
        self.assertIn("--prerelease", non_comment)
        self.assertNotIn("--latest", non_comment)
        self.assertIn("security/scan_contribution.py", non_comment)
        self.assertIn("test_oneclick.sh", non_comment)
        self.assertIn("test_release_workflow.py", non_comment)

        uses_lines = [line.strip() for line in non_comment_lines if "uses:" in line]
        self.assertGreaterEqual(len(uses_lines), 3)
        for line in uses_lines:
            self.assertRegex(
                line,
                r"uses:\s+[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}\b",
                f"unpinned action in workflow: {line}",
            )

        # No ${{ ... }} interpolation inside run: blocks (all inputs bound via env:)
        in_run = False
        run_indent = 0
        for lineno, raw in enumerate(text.splitlines(), 1):
            stripped = raw.lstrip()
            indent = len(raw) - len(stripped)
            if re.match(r"^(?:-\s*)?run:\s*\|?\s*$", stripped):
                in_run = True
                run_indent = indent
                continue
            if in_run:
                if stripped and indent <= run_indent:
                    in_run = False
                else:
                    self.assertNotIn(
                        "${{",
                        raw,
                        f"unsafe expression interpolation inside run block line {lineno}: {raw}",
                    )


if __name__ == "__main__":
    unittest.main()
