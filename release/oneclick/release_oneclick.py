#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the reproducible one-click release zip, verify its SHA-256, and write provenance.

Usage:
    python -X utf8 -I release/oneclick/release_oneclick.py --tag v0.3.1-alpha-oneclick --out dist
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
TAG_RE = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.]+)?-oneclick$")

INPUT_PATHS = (
    "release/oneclick/build_oneclick_zip.py",
    "release/oneclick/release_oneclick.py",
    "release/oneclick/src/_oneclick/tools.json",
    "release/oneclick/src/_oneclick/launcher.ps1",
    "release/oneclick/src/_oneclick/oneclick_run.sh",
    "release/v0.3.1/SHA256SUMS.txt",
)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def git_out(repo_dir: str, *args: str) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", "-C", repo_dir, *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout.strip()


def check_main_ancestry(repo_dir: str, main_ref: str) -> str:
    rc, head_sha = git_out(repo_dir, "rev-parse", "HEAD")
    if rc != 0 or not re.fullmatch(r"[0-9a-f]{40}", head_sha):
        raise RuntimeError(f"cannot resolve HEAD commit in {repo_dir}")
    rc_main, main_sha = git_out(repo_dir, "rev-parse", main_ref)
    if rc_main != 0 or not re.fullmatch(r"[0-9a-f]{40}", main_sha):
        raise RuntimeError(f"cannot resolve main ref {main_ref!r}")
    rc_anc, _ = git_out(repo_dir, "merge-base", "--is-ancestor", head_sha, main_sha)
    if rc_anc != 0:
        raise RuntimeError(
            f"REFUSED: commit {head_sha} is not an ancestor of {main_ref} ({main_sha})"
        )
    return main_sha


def build_and_write_provenance(
    *,
    repo_dir: str,
    tag: str,
    out_dir: str,
    main_ref: str,
    skip_main_check: bool,
    allow_dirty: bool,
    run_url: str,
    workflow_ref: str,
) -> dict[str, str]:
    if not TAG_RE.fullmatch(tag):
        raise ValueError(f"invalid one-click release tag {tag!r}")

    rc, head_sha = git_out(repo_dir, "rev-parse", "HEAD")
    if rc != 0 or not re.fullmatch(r"[0-9a-f]{40}", head_sha):
        raise RuntimeError(f"cannot resolve HEAD commit in {repo_dir}")

    if not allow_dirty:
        rc_st, status_out = git_out(repo_dir, "status", "--porcelain")
        if rc_st != 0 or status_out:
            raise RuntimeError("REFUSED: working tree is not clean")

    main_note = "skipped"
    if not skip_main_check:
        main_sha = check_main_ancestry(repo_dir, main_ref)
        main_note = f"{main_ref} ({main_sha})"

    expected_version = tag[: -len("-oneclick")]
    zip_name = f"Shramko-Analog-FPV-Link-oneclick-{expected_version}.zip"
    zip_path = os.path.join(out_dir, zip_name)

    builder_path = os.path.join(repo_dir, "release", "oneclick", "build_oneclick_zip.py")
    os.makedirs(out_dir, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-I", builder_path, out_dir],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"build_oneclick_zip.py failed ({proc.returncode}): {proc.stdout} {proc.stderr}")

    if not os.path.isfile(zip_path):
        raise RuntimeError(
            f"REFUSED: tag {tag!r} expects {zip_name}, which build_oneclick_zip.py did not produce"
        )

    sha_path = zip_path + ".sha256"
    if not os.path.isfile(sha_path):
        raise RuntimeError(f"missing checksum file {sha_path}")

    actual_sha = sha256_file(zip_path)
    with open(sha_path, encoding="utf-8") as fh:
        sha_line = fh.read().strip()
    expected_line = f"{actual_sha} *{zip_name}"
    if sha_line != expected_line:
        raise RuntimeError(f"checksum mismatch in {sha_path}: {sha_line!r} != {expected_line!r}")

    with zipfile.ZipFile(zip_path, "r") as zf:
        pkg_sums_candidates = [n for n in zf.namelist() if n.endswith("/_oneclick/PACKAGE-SHA256SUMS.txt")]
        if len(pkg_sums_candidates) != 1:
            raise RuntimeError("PACKAGE-SHA256SUMS.txt missing inside output zip")
        pkg_sums_sha = hashlib.sha256(zf.read(pkg_sums_candidates[0])).hexdigest()

    input_lines = []
    for rel in INPUT_PATHS:
        full = os.path.join(repo_dir, rel)
        if os.path.isfile(full):
            input_lines.append(f"  {sha256_file(full)}  {rel}")
    input_lines.append(f"  {pkg_sums_sha}  zip:_oneclick/PACKAGE-SHA256SUMS.txt")

    prov_path = zip_path + ".provenance.txt"
    prov_lines = [
        "# Shramko Analog FPV Link — One-Click Release Provenance",
        f"tag: {tag}",
        f"package_zip: {zip_name}",
        f"package_sha256: {actual_sha}",
        f"package_bytes: {os.path.getsize(zip_path)}",
        f"source_commit: {head_sha}",
        f"main_ref_verified: {main_note}",
        f"workflow_run_url: {run_url}",
        f"workflow_ref: {workflow_ref}",
        f"python_version: {sys.version.split()[0]}",
        "builder: release/oneclick/build_oneclick_zip.py",
        "build_inputs:",
        *input_lines,
        "",
    ]
    with open(prov_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(prov_lines))

    return {
        "zip_path": zip_path,
        "sha_path": sha_path,
        "prov_path": prov_path,
        "sha256": actual_sha,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build one-click release zip with SHA-256 and provenance.")
    ap.add_argument("--tag", required=True, help="Release tag (e.g. v0.3.1-alpha-oneclick)")
    ap.add_argument("--out", required=True, help="Output directory for zip, .sha256, and .provenance.txt")
    ap.add_argument("--repo", default=REPO, help="Repository root (default: repo root of this script)")
    ap.add_argument("--main-ref", default="origin/main", help="Ref that HEAD must be an ancestor of")
    ap.add_argument("--skip-main-check", action="store_true", help="Skip main ancestry check (local test only)")
    ap.add_argument("--allow-dirty", action="store_true", help="Allow dirty working tree (local test only)")
    ap.add_argument("--run-url", default="local", help="Workflow run URL (or local)")
    ap.add_argument(
        "--workflow-ref",
        default=".github/workflows/release-oneclick.yml",
        help="Workflow identifier recorded in provenance",
    )
    args = ap.parse_args(argv)
    try:
        res = build_and_write_provenance(
            repo_dir=os.path.abspath(args.repo),
            tag=args.tag,
            out_dir=os.path.abspath(args.out),
            main_ref=args.main_ref,
            skip_main_check=args.skip_main_check,
            allow_dirty=args.allow_dirty,
            run_url=args.run_url,
            workflow_ref=args.workflow_ref,
        )
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    print(f"OK zip={os.path.basename(res['zip_path'])} sha256={res['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
