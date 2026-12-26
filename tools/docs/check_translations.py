#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_translations.py — compare the translated pilot pages with their English originals.

Standard library only. For every docs/pilots/i18n/<PAGE>.<code>.md the script
compares it with docs/pilots/<PAGE>.md:
  1. stale — the first line names the commit the page was translated from
     (Translated from <PAGE>.md at commit `<hash>`); commits that changed the
     English page after it (git log) are a WARNING, a missing or unknown hash
     is an error;
  2. diagram — with the label text (text in double quotes) removed, a mermaid
     block that differs from the English one, or a missing block, is an error;
  3. structure — a different number of headings than the English page
     (ignoring fenced code) is an error.
Exit code 1 on errors, 0 otherwise.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import sys
from typing import Optional

_HEADER_RE = re.compile(
    r"^Translated from\s+(?P<page>\S+\.md)\s+at commit\s+`?(?P<hash>[0-9a-fA-F]{4,40})`?\s*$"
)
_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*(\w*)\s*$")
_ATX_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}(?:[ \t]|$)")
_MERMAID_LABEL_RE = re.compile(r'"[^"]*"')


@dataclass(frozen=True)
class Finding:
    source: str
    severity: str  # "warning" or "error"
    message: str


@dataclass(frozen=True)
class CheckResult:
    translations_checked: int
    findings: list[Finding]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def _scan(text: str) -> tuple[int, list[str]]:
    """Count ATX headings and collect mermaid block bodies; other fenced code is ignored."""
    headings = 0
    mermaid: list[str] = []
    fence_char = ""
    fence_len = 0
    in_mermaid = False
    block: list[str] = []
    for line in text.splitlines():
        m = _FENCE_RE.match(line)
        if m and not fence_char:
            fence_char = m.group(1)[0]
            fence_len = len(m.group(1))
            in_mermaid = m.group(2).lower() == "mermaid"
            block = []
            continue
        if fence_char and m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len:
            if in_mermaid:
                mermaid.append("\n".join(block))
            fence_char = ""
            fence_len = 0
            in_mermaid = False
            continue
        if fence_char:
            if in_mermaid:
                block.append(line)
            continue
        if _ATX_HEADING_RE.match(line):
            headings += 1
    return headings, mermaid


def _normalize_mermaid(block: str) -> str:
    """Remove the label text (text in double quotes); node names and arrows stay."""
    return _MERMAID_LABEL_RE.sub('""', block)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def _check_stale(
    root: Path, source: str, page: str, hash_value: str, findings: list[Finding]
) -> None:
    verify = _git(root, "rev-parse", "--verify", "--quiet", f"{hash_value}^{{commit}}")
    if verify.returncode != 0:
        findings.append(
            Finding(source, "error", f"unknown commit hash `{hash_value}` in the first line")
        )
        return
    log = _git(root, "log", "--format=%h %s", f"{hash_value}..HEAD", "--", f"docs/pilots/{page}")
    if log.returncode != 0:
        findings.append(Finding(source, "error", f"git log failed: {log.stderr.strip()}"))
        return
    commits = [ln for ln in log.stdout.splitlines() if ln.strip()]
    if commits:
        findings.append(
            Finding(
                source,
                "warning",
                f"stale: docs/pilots/{page} changed after `{hash_value}`: " + "; ".join(commits),
            )
        )


def check_repo(root: Path) -> CheckResult:
    root = root.resolve()
    i18n_dir = root / "docs" / "pilots" / "i18n"
    findings: list[Finding] = []
    checked = 0
    if not i18n_dir.is_dir():
        return CheckResult(translations_checked=checked, findings=findings)
    for tr_path in sorted(i18n_dir.glob("*.md")):
        source = f"docs/pilots/i18n/{tr_path.name}"
        page_stem, _, _code = tr_path.stem.rpartition(".")
        if not page_stem:
            findings.append(
                Finding(source, "error", "cannot derive the English page name from the file name")
            )
            continue
        checked += 1
        tr_text = _read(tr_path)
        lines = tr_text.splitlines()
        m = _HEADER_RE.match(lines[0]) if lines else None
        if not m:
            findings.append(
                Finding(
                    source,
                    "error",
                    "missing or malformed first line "
                    "(expected: Translated from <PAGE>.md at commit `<hash>`)",
                )
            )
            continue
        page = m.group("page")
        if page != f"{page_stem}.md":
            findings.append(
                Finding(
                    source,
                    "error",
                    f"the first line names {page} but the file name says {page_stem}.md",
                )
            )
            continue
        en_path = root / "docs" / "pilots" / page
        if not en_path.is_file():
            findings.append(Finding(source, "error", f"the English page docs/pilots/{page} does not exist"))
            continue
        _check_stale(root, source, page, m.group("hash"), findings)
        en_headings, en_mermaid = _scan(_read(en_path))
        tr_headings, tr_mermaid = _scan(tr_text)
        if tr_headings != en_headings:
            findings.append(
                Finding(
                    source,
                    "error",
                    f"structure: {tr_headings} headings, the English page has {en_headings}",
                )
            )
        if len(tr_mermaid) != len(en_mermaid):
            findings.append(
                Finding(
                    source,
                    "error",
                    f"diagram: {len(tr_mermaid)} mermaid blocks, the English page has "
                    f"{len(en_mermaid)} (a block is missing or extra)",
                )
            )
        else:
            for idx, (en_block, tr_block) in enumerate(zip(en_mermaid, tr_mermaid), start=1):
                if _normalize_mermaid(en_block) != _normalize_mermaid(tr_block):
                    findings.append(
                        Finding(
                            source,
                            "error",
                            f"diagram: mermaid block {idx} differs from the English one "
                            "(label text removed)",
                        )
                    )
    return CheckResult(translations_checked=checked, findings=findings)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check the translated pilot pages against the English originals."
    )
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent.parent),
        help="Repository root directory (default: repo root).",
    )
    args = parser.parse_args(argv)

    root = Path(args.root)
    if not root.is_dir():
        print(f"error: root directory not found: {root}", file=sys.stderr)
        return 2

    result = check_repo(root)
    errors = 0
    warnings = 0
    for item in result.findings:
        print(f"{item.source}: {item.severity}: {item.message}")
        if item.severity == "error":
            errors += 1
        else:
            warnings += 1
    print(
        f"Checked {result.translations_checked} translation(s); "
        f"{errors} error(s), {warnings}warning(s)."
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())