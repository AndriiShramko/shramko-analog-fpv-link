#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_links.py — check relative and main-branch Markdown links in the repository.

Standard library only. Walks every .md file in git (or on disk when outside git),
ignores fenced code blocks and inline code spans, verifies local files and
GitHub-style #section heading anchors, counts external web links without opening
them, and exits with status 1 if any broken link is found.
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Optional
import unicodedata
from urllib.parse import unquote

MAIN_BLOB_PREFIXES = (
    "https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/",
    "http://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/",
)
MAIN_TREE_PREFIXES = (
    "https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/main/",
    "http://github.com/AndriiShramko/shramko-analog-fpv-link/tree/main/",
)

_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_ATX_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+[ \t]*)?$")
_SETEXT_EQ_RE = re.compile(r"^\s{0,3}=+\s*$")
_SETEXT_DASH_RE = re.compile(r"^\s{0,3}-+\s*$")
_HTML_ANCHOR_RE = re.compile(r"""<a\b[^>]*\b(?:id|name)\s*=\s*["']([^"']+)["']""", re.I)
_REF_DEF_RE = re.compile(r"^\s{0,3}\[([^\]]+)\]:\s*(\S+)", re.M)

_SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:")
_SKIP_WALK_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    ".ruff_cache",
    "_work",
    "dist",
}


@dataclass(frozen=True)
class BrokenLink:
    source: str
    line: int
    link: str
    reason: str


@dataclass(frozen=True)
class CheckResult:
    files_checked: int
    internal_links: int
    external_links: int
    broken: list[BrokenLink]


def _blank_fenced_and_inline_code(text: str) -> str:
    """Replace fenced code blocks and inline code spans with spaces, keeping newlines intact."""
    lines = text.splitlines(keepends=True)
    out_lines: list[str] = []
    fence_char = ""
    fence_len = 0

    for raw_line in lines:
        stripped_no_nl = raw_line.rstrip("\r\n")
        nl = raw_line[len(stripped_no_nl) :]
        m_fence = _FENCE_RE.match(stripped_no_nl)
        if m_fence:
            marker = m_fence.group(1)
            if not fence_char:
                fence_char = marker[0]
                fence_len = len(marker)
                out_lines.append((" " * len(stripped_no_nl)) + nl)
                continue
            if (
                marker[0] == fence_char
                and len(marker) >= fence_len
                and stripped_no_nl.strip() == marker
            ):
                fence_char = ""
                fence_len = 0
                out_lines.append((" " * len(stripped_no_nl)) + nl)
                continue
        if fence_char:
            out_lines.append((" " * len(stripped_no_nl)) + nl)
            continue
        out_lines.append(raw_line)

    masked = "".join(out_lines)
    chars = list(masked)
    i = 0
    n = len(chars)
    while i < n:
        if chars[i] == "`":
            tick_len = 0
            j = i
            while j < n and chars[j] == "`":
                tick_len += 1
                j += 1
            k = j
            while k < n:
                if chars[k] == "\n" and k + 1 < n and chars[k + 1] == "\n":
                    # Do not let an unclosed backtick span across a blank line
                    i = j
                    break
                if chars[k] == "`":
                    close_len = 0
                    m = k
                    while m < n and chars[m] == "`":
                        close_len += 1
                        m += 1
                    if close_len == tick_len:
                        for p in range(i, m):
                            if chars[p] not in ("\r", "\n"):
                                chars[p] = " "
                        i = m
                        break
                    k = m
                else:
                    k += 1
            else:
                i = j
        else:
            i += 1
    return "".join(chars)


def _strip_heading_markdown(raw: str) -> str:
    """Reduce inline Markdown in a heading to plain visible text (GitHub style)."""
    s = raw.strip()
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"`+([^`]*)`+", r"\1", s)
    for pat in (r"\*\*(.+?)\*\*", r"__(.+?)__", r"~~(.+?)~~"):
        s = re.sub(pat, r"\1", s)
    s = re.sub(r"(?<!\w)\*(?!\*)(.+?)(?<!\*)\*(?!\w)", r"\1", s)
    s = re.sub(r"<[^>]+>", "", s)
    return s


def github_slug(heading_text: str) -> str:
    """Convert heading text into GitHub's anchor slug."""
    plain = _strip_heading_markdown(heading_text).strip().lower()
    out: list[str] = []
    for ch in plain:
        if ch == " ":
            out.append("-")
        elif ch in ("-", "_"):
            out.append(ch)
        else:
            cat = unicodedata.category(ch)
            if cat[0] in ("L", "N", "M"):
                out.append(ch)
    return "".join(out)


def extract_anchors(text: str) -> set[str]:
    """Extract all GitHub heading anchors (including duplicate -1, -2 suffixes) and HTML anchors."""
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    lines = text.splitlines()

    fence_char = ""
    fence_len = 0
    prev_nonempty_line = ""
    prev_was_heading_candidate = False

    def _add_heading(raw_heading: str) -> None:
        base = github_slug(raw_heading)
        if not base:
            return
        idx = counts.get(base, 0)
        if idx == 0:
            anchors.add(base)
        else:
            anchors.add(f"{base}-{idx}")
        counts[base] = idx + 1

    for line in lines:
        m_fence = _FENCE_RE.match(line)
        if m_fence:
            marker = m_fence.group(1)
            if not fence_char:
                fence_char = marker[0]
                fence_len = len(marker)
                prev_was_heading_candidate = False
                continue
            if marker[0] == fence_char and len(marker) >= fence_len and line.strip() == marker:
                fence_char = ""
                fence_len = 0
                prev_was_heading_candidate = False
                continue

        if fence_char:
            continue

        for m_html in _HTML_ANCHOR_RE.finditer(line):
            anchors.add(m_html.group(1).strip().lower())

        m_atx = _ATX_HEADING_RE.match(line)
        if m_atx:
            _add_heading(m_atx.group(1))
            prev_was_heading_candidate = False
            continue

        if prev_was_heading_candidate and (_SETEXT_EQ_RE.match(line) or _SETEXT_DASH_RE.match(line)):
            _add_heading(prev_nonempty_line)
            prev_was_heading_candidate = False
            continue

        stripped = line.strip()
        if stripped and not stripped.startswith(("#", ">", "-", "*", "+", "|", "<")):
            prev_nonempty_line = stripped
            prev_was_heading_candidate = True
        else:
            prev_was_heading_candidate = False

    return anchors


def _parse_dest(raw_dest: str) -> str:
    s = raw_dest.strip()
    if s.startswith("<"):
        end = s.find(">")
        if end != -1:
            return s[1:end].strip()
    parts = s.split(None, 1)
    return parts[0] if parts else ""


def _extract_links_with_offsets(masked_text: str) -> list[tuple[int, str]]:
    """Find `(char_offset, link_target)` for `[label](target)` and `[id]: target`."""
    results: list[tuple[int, str]] = []
    n = len(masked_text)
    i = 0
    while i < n:
        if masked_text[i] == "\\" and i + 1 < n:
            i += 2
            continue
        if masked_text[i] == "[":
            depth = 1
            j = i + 1
            crossed_blank_line = False
            while j < n and depth > 0:
                if masked_text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if masked_text[j] == "\n" and j + 1 < n and masked_text[j + 1] == "\n":
                    crossed_blank_line = True
                    break
                if masked_text[j] == "[":
                    depth += 1
                elif masked_text[j] == "]":
                    depth -= 1
                j += 1
            if not crossed_blank_line and depth == 0 and j < n and masked_text[j] == "(":
                pdepth = 1
                k = j + 1
                in_angle = k < n and masked_text[k] == "<"
                while k < n and pdepth > 0:
                    if masked_text[k] == "\\" and k + 1 < n:
                        k += 2
                        continue
                    if masked_text[k] == "\n":
                        break
                    if masked_text[k] == ">" and in_angle:
                        in_angle = False
                    elif not in_angle:
                        if masked_text[k] == "(":
                            pdepth += 1
                        elif masked_text[k] == ")":
                            pdepth -= 1
                    k += 1
                if pdepth == 0:
                    dest = _parse_dest(masked_text[j + 1 : k - 1])
                    if dest:
                        results.append((j + 1, dest))
                    i = k
                    continue
        i += 1

    for m_ref in _REF_DEF_RE.finditer(masked_text):
        dest = _parse_dest(m_ref.group(2))
        if dest:
            results.append((m_ref.start(2), dest))

    return results


def list_markdown_files(root: Path) -> list[Path]:
    """Return all .md/.markdown files tracked in git, falling back to walking disk."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True,
            check=True,
        )
        raw = proc.stdout.decode("utf-8", errors="replace")
        files: list[Path] = []
        for rel in raw.split("\0"):
            if not rel:
                continue
            p = root / rel
            if p.suffix.lower() in {".md", ".markdown"} and p.is_file():
                files.append(p)
        if files:
            return sorted(files)
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        pass

    found: list[Path] = []
    for p in root.rglob("*"):
        if any(part in _SKIP_WALK_DIRS for part in p.relative_to(root).parts):
            continue
        if p.is_file() and p.suffix.lower() in {".md", ".markdown"}:
            found.append(p)
    return sorted(found)


def _line_starts(text: str) -> list[int]:
    starts = [0]
    for idx, ch in enumerate(text):
        if ch == "\n":
            starts.append(idx + 1)
    return starts


def _case_only_difference(root_resolved: Path, rel_target: Path) -> Optional[str]:
    """Return the on-disk relative path when `rel_target` differs from the real names
    in the folders only by letter case, else None.

    Walks every path component against the actual directory entries
    (case-insensitively) instead of asking the filesystem, so the answer is identical
    on Windows, macOS and Linux — GitHub serves files case-sensitively, so a link whose
    case does not match the real file is dead even where a local filesystem forgives it.
    """
    current = root_resolved
    real_parts: list[str] = []
    differed = False
    for part in rel_target.parts:
        if not current.is_dir():
            return None
        try:
            names = {p.name: p for p in current.iterdir()}
        except OSError:
            return None
        if part in names:
            current = names[part]
            real_parts.append(part)
            continue
        lowered = part.casefold()
        for name, entry in names.items():
            if name.casefold() == lowered:
                current = entry
                real_parts.append(name)
                differed = True
                break
        else:
            # No entry at all: leave the normal "does not exist" reporting alone.
            return None
    if not differed:
        return None
    return "/".join(real_parts)


def _lexical_relative(root_resolved: Path, target_path: Path) -> Optional[Path]:
    """Return `target_path` relative to `root_resolved` as written in the link.

    Purely lexical — normalised for "." and ".." only — so no symlink is followed
    and no name is rewritten to its on-disk letter case. Path.resolve() hands the
    names back in the on-disk case on Windows (ntpath realpath goes through
    GetFinalPathNameByHandle), which would hide a case fault from
    _case_only_difference. None when the lexical path leaves the repository root.
    """
    root_norm = os.path.normpath(root_resolved)
    target_norm = os.path.normpath(target_path)
    if target_norm == root_norm:
        return Path(".")
    prefix = root_norm if root_norm.endswith(os.sep) else root_norm + os.sep
    if not target_norm.startswith(prefix):
        return None
    return Path(target_norm[len(prefix) :])


def check_repo(root: Path) -> CheckResult:
    root_resolved = root.resolve()
    md_files = list_markdown_files(root_resolved)
    anchor_cache: dict[Path, set[str]] = {}

    def get_anchors(path: Path) -> set[str]:
        if path not in anchor_cache:
            try:
                content = path.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                anchor_cache[path] = set()
            else:
                anchor_cache[path] = extract_anchors(content)
        return anchor_cache[path]

    internal_links = 0
    external_links = 0
    broken: list[BrokenLink] = []

    for md_path in md_files:
        rel_src = md_path.relative_to(root_resolved).as_posix()
        try:
            text = md_path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            broken.append(BrokenLink(rel_src, 1, rel_src, f"cannot read file: {exc}"))
            continue

        if md_path not in anchor_cache:
            anchor_cache[md_path] = extract_anchors(text)

        starts = _line_starts(text)
        masked = _blank_fenced_and_inline_code(text)
        extracted = _extract_links_with_offsets(masked)
        extracted.sort(key=lambda pair: pair[0])

        for offset, link in extracted:
            lineno = bisect_right(starts, offset)
            lower = link.lower()
            if any(lower.startswith(scheme) for scheme in _SKIP_SCHEMES):
                continue

            repo_rel_target: Optional[str] = None
            for prefix in MAIN_BLOB_PREFIXES + MAIN_TREE_PREFIXES:
                if link.startswith(prefix):
                    repo_rel_target = link[len(prefix) :]
                    break

            if repo_rel_target is None and (
                lower.startswith("http://") or lower.startswith("https://")
            ):
                external_links += 1
                continue

            internal_links += 1

            if repo_rel_target is not None:
                if "#" in repo_rel_target:
                    path_part, fragment = repo_rel_target.split("#", 1)
                else:
                    path_part, fragment = repo_rel_target, ""
                path_part = path_part.split("?", 1)[0]
                target_path = root_resolved / unquote(path_part)
            else:
                if "#" in link:
                    path_part, fragment = link.split("#", 1)
                else:
                    path_part, fragment = link, ""
                path_part = path_part.split("?", 1)[0]
                if not path_part:
                    target_path = md_path
                elif path_part.startswith("/"):
                    target_path = root_resolved / unquote(path_part.lstrip("/"))
                else:
                    target_path = md_path.parent / unquote(path_part)

            try:
                target_resolved = target_path.resolve()
            except OSError:
                broken.append(BrokenLink(rel_src, lineno, link, "invalid target path"))
                continue

            try:
                rel_target_path = target_resolved.relative_to(root_resolved)
            except ValueError:
                broken.append(
                    BrokenLink(rel_src, lineno, link, "path escapes repository root")
                )
                continue

            written_rel = _lexical_relative(root_resolved, target_path)
            case_diff = (
                _case_only_difference(root_resolved, written_rel)
                if written_rel is not None
                else None
            )
            if case_diff is not None:
                broken.append(
                    BrokenLink(
                        rel_src,
                        lineno,
                        link,
                        f"upper or lower case differs, the file is {case_diff}",
                    )
                )
                continue

            if not target_resolved.exists():
                broken.append(BrokenLink(rel_src, lineno, link, "target file does not exist"))
                continue

            if fragment:
                frag_clean = unquote(fragment).strip().lower()
                if target_resolved.is_file() and target_resolved.suffix.lower() in {
                    ".md",
                    ".markdown",
                }:
                    if frag_clean not in get_anchors(target_resolved):
                        rel_target = target_resolved.relative_to(root_resolved).as_posix()
                        broken.append(
                            BrokenLink(
                                rel_src,
                                lineno,
                                link,
                                f"section '#{fragment}' not found in {rel_target}",
                            )
                        )

    return CheckResult(
        files_checked=len(md_files),
        internal_links=internal_links,
        external_links=external_links,
        broken=broken,
    )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check relative and main-branch Markdown links in the repository."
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
    for item in result.broken:
        print(f"{item.source}:{item.line}: {item.link} ({item.reason})")

    print(
        f"Checked {result.files_checked} markdown files, "
        f"{result.internal_links} internal links, "
        f"{result.external_links} external web links (not opened); "
        f"{len(result.broken)} dead link(s)."
    )
    return 1 if result.broken else 0


if __name__ == "__main__":
    sys.exit(main())
