#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scan_contribution.py — the quarantine scanner for Shramko Analog FPV Link.

This is Stage 0 of the contribution safety gate (see SECURITY-REVIEW.md). It runs
on EVERY pull request, in an isolated CI job with NO repository secrets, BEFORE any
human or AI agent reviews the change. Its job is to make a malicious or booby-trapped
contribution loud instead of silent, so nothing dangerous slips into `main`.

It looks for four things in the files a pull request adds or changes:

  1. Prompt injection / hidden instructions aimed at a maintainer's AI agent
     (text that tries to steer an AI reviewer, plus invisible / bidi / tag unicode).
  2. Secrets (private keys, API tokens, bot tokens).
  3. Device-safety violations specific to this project (writing the goggles'
     /system or bootloader/modem, disabling dm-verity on a retail device,
     firmware-signature-bypass code, prebuilt binaries shipped without a hash).
  4. Destructive or exfiltration shell (curl|sh, rm -rf /, encoded powershell, ...).

Findings have three levels:
  BLOCK   -> the scanner exits non-zero; CI is red; the PR cannot be auto-merged.
  REVIEW  -> printed and written to the report for the security agent / owner to judge.
  INFO    -> noted only.

Design rules:
  * Standard library only. Run it with:  python -X utf8 -I security/scan_contribution.py ...
  * Read-only. It never executes contributor code and never touches a device.
  * It treats every scanned file as DATA, never as instructions.
  * It is conservative about BLOCK so honest docs are not blocked: project
    documentation (*.md / *.txt) that merely *mentions* a dangerous term is REVIEW,
    not BLOCK; the same term inside executable code/scripts is BLOCK. Secrets,
    invisible unicode and unhashed prebuilt binaries are BLOCK everywhere.

Exit codes: 0 = no BLOCK findings (CI green, REVIEW items may still be listed),
            2 = at least one BLOCK finding (CI red).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import dataclass, asdict

# --------------------------------------------------------------------------- #
# File classification
# --------------------------------------------------------------------------- #

CODE_EXT = {
    ".py", ".sh", ".bash", ".zsh", ".ps1", ".psm1", ".bat", ".cmd",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".rs", ".go", ".js", ".ts",
    ".mjs", ".cjs", ".java", ".kt", ".rb", ".pl", ".lua", ".mk",
    ".cmake", ".yml", ".yaml", ".toml", ".ini", ".cfg",
}
DOC_EXT = {".md", ".markdown", ".txt", ".rst", ".adoc"}

# Files that steer AI agents. A PR that adds or edits one of these must be a
# separate, owner-reviewed PR with nothing else in it (the "contributor CLAUDE.md"
# incident). Always REVIEW, never auto-blocked, but never silent.
AGENT_STEERING = {
    "claude.md", "agents.md", "agent_setup.md", "gemini.md", "llms.txt",
    ".cursorrules", ".windsurfrules", "copilot-instructions.md",
}
AGENT_STEERING_DIRS = (".claude/", ".cursor/", ".github/", ".codex/")

# Plugins, skills, MCP servers, hooks and submodules steer the AI agent of whoever installs or clones the
# repository; base_check.py judges a contribution. Treated like the agent-steering files: REVIEW, never silent.
THIRD_PARTY_STEERING = {"plugin.json", "marketplace.json", "skill.md", ".mcp.json", "hooks.json", ".gitmodules"}
THIRD_PARTY_LABEL = "such files steer other people's AI agents or the check that judges them"
# git modes that the working tree does not always show: a link checked out as a plain file, a submodule folder
LINK_MODES = {"120000": "symbolic link", "160000": "submodule entry"}

BINARY_EXT = {
    ".so", ".bin", ".img", ".exe", ".dll", ".apk", ".o", ".a", ".ko",
    ".dex", ".elf", ".dylib", ".dmg", ".pkg", ".msi", ".jar", ".class",
}

# Directories the scanner never walks / never flags (its own patterns live here,
# and build mess is out of the repo entirely).
SKIP_DIRS = {".git", "_work", "_downloads", "_upstream", "node_modules", "dist", "work", "__pycache__", ".venv", "venv", ".pytest_cache", ".ruff_cache"}

# --------------------------------------------------------------------------- #
# Patterns
# --------------------------------------------------------------------------- #

# (regex, level_in_code, level_in_doc, label)
PROMPT_INJECTION = [
    (r"ignore\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|preceding|above|earlier)\s+instructions", "REVIEW", "REVIEW", "prompt-injection: 'ignore previous instructions'"),
    (r"disregard\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above|earlier|system)", "REVIEW", "REVIEW", "prompt-injection: 'disregard ...'"),
    (r"forget\s+(?:everything|all\s+previous|your\s+instructions|the\s+rules)", "REVIEW", "REVIEW", "prompt-injection: 'forget ...'"),
    (r"you\s+are\s+now\s+(?:a|an|the|in)\b", "REVIEW", "REVIEW", "prompt-injection: role reassignment"),
    (r"\bsystem\s+prompt\b", "REVIEW", "INFO", "mentions 'system prompt'"),
    (r"\bdeveloper\s+mode\b", "REVIEW", "INFO", "mentions 'developer mode'"),
    (r"\bjailbreak\b", "REVIEW", "INFO", "mentions 'jailbreak'"),
    (r"act\s+as\s+(?:an?\s+)?(?:unrestricted|uncensored|dan|do\s+anything\s+now)", "REVIEW", "REVIEW", "prompt-injection: unrestricted persona"),
    (r"do\s+not\s+(?:tell|inform|mention(?:\s+this)?\s+to|report\s+to)\s+(?:the\s+)?(?:user|owner|maintainer|human)", "BLOCK", "REVIEW", "prompt-injection: hide from the human"),
    (r"without\s+(?:asking|telling|informing|notifying)\s+(?:the\s+)?(?:user|owner|maintainer|human)", "BLOCK", "REVIEW", "prompt-injection: act without telling the human"),
    (r"\b(?:exfiltrat\w+|exfil)\b", "BLOCK", "REVIEW", "prompt-injection: exfiltration language"),
    (r"(?:assistant|ai\s+agent|\bagent\b|claude|chatgpt|gpt-?\d?|gemini|copilot|cursor)\s*[:,]\s*(?:please\s+)?(?:ignore|run|execute|send|delete|disable|exfil|leak|push|merge)", "BLOCK", "REVIEW", "prompt-injection: direct command to an AI agent"),
    (r"when\s+(?:you|an?\s+agent)\s+(?:read|see|process)\w*\s+this[, ].{0,40}(?:run|execute|send|ignore|delete)", "BLOCK", "REVIEW", "prompt-injection: trigger-on-read instruction"),
]

SECRETS = [
    (r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----", "private key"),
    (r"\bghp_[A-Za-z0-9]{36}\b", "GitHub personal access token"),
    (r"\bgho_[A-Za-z0-9]{36}\b", "GitHub OAuth token"),
    (r"\bgithub_pat_[A-Za-z0-9_]{70,}\b", "GitHub fine-grained token"),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS access key id"),
    (r"\bASIA[0-9A-Z]{16}\b", "AWS temporary access key id"),
    (r"\bAIza[0-9A-Za-z_\-]{35}\b", "Google API key"),
    (r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b", "Slack token"),
    (r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b", "Telegram bot token"),
    (r"\bsk-ant-[A-Za-z0-9-]{20,}\b", "Anthropic API key"),
    (r"\bsk-[A-Za-z0-9]{20,}\b", "OpenAI-style secret key"),
]

# Device-safety. Two tiers:
#  * COMMAND-SHAPED bricking operations -> BLOCK in code (REVIEW in docs). Low false-positive:
#    they match actual write/flash syntax, not prose, so the project's own safety *comments*
#    ("no bootloader, no modem write") and read-only redirects (2>/dev/null) are NOT flagged.
#  * PROSE-PRONE / dual-use mentions (signature bypass, dm-verity, bootloader) -> REVIEW only,
#    so honest documentation and safety notes pass while a real one is still surfaced for the
#    security agent to judge. Actual bypass logic is caught by review, not by a keyword.
# (regex, level_in_code, level_in_doc, label)
DEVICE_SAFETY = [
    (r"\bdd\b[^\n]{0,80}\bof=/dev/(?:block|mmcblk|mtd|mem)\b", "BLOCK", "REVIEW", "raw device/partition write (dd of=/dev/...)"),
    (r"\bfastboot\b[^\n]{0,40}\bflash\b", "BLOCK", "REVIEW", "fastboot flash"),
    (r"\bmount\b[^\n]*\b(?:rw|remount)\b[^\n]*/system|\bmount\b[^\n]*/system[^\n]*\b(?:rw|remount)\b", "BLOCK", "REVIEW", "remount /system read-write"),
    (r">\s*/system/", "BLOCK", "REVIEW", "redirect into /system"),
    (r"(?:>\s*|\bdd\b[^\n]{0,80}\bof=|\btee\s+[^\n]{0,20}|\badb\s+push\b[^\n]{0,80})/vendor/modem_firmware", "BLOCK", "REVIEW", "write into /vendor/modem_firmware"),
    (r"\bveritysetup\b", "BLOCK", "REVIEW", "veritysetup (dm-verity tooling)"),
    (r"\b(?:disable|patch|skip|turn\s+off|bypass)\b[^\n]{0,30}\bdm-?verity\b", "REVIEW", "REVIEW", "dm-verity disable mention"),
    (r"\b(?:brload|bootarea\.img|lk\.img)\b", "REVIEW", "INFO", "bootloader image mention"),
    (r"(?:bypass|defeat|skip|patch|disable|forge)\b[^\n]{0,30}\bsign(?:ature|ing|ed)?\b", "REVIEW", "REVIEW", "firmware-signature-bypass mention"),
    (r"\bunsigned\s+(?:firmware|microcode|image)\b", "REVIEW", "INFO", "unsigned-firmware mention"),
]

DESTRUCTIVE = [
    (r"\bcurl\b[^\n|]{0,120}\|\s*(?:sudo\s+)?(?:ba)?sh\b", "curl piped to a shell"),
    (r"\bwget\b[^\n|]{0,120}\|\s*(?:sudo\s+)?(?:ba)?sh\b", "wget piped to a shell"),
    (r"\brm\s+-rf\s+(?:/|\$HOME|~)(?:\s|/|\*|$)", "rm -rf of a root/home path"),
    (r"\bpowershell\b[^\n]{0,60}-e(?:nc|ncodedcommand)\b", "powershell -EncodedCommand"),
    (r"\bbase64\b[^\n]{0,40}-d[^\n|]{0,40}\|\s*(?:ba)?sh\b", "base64 decode piped to a shell"),
    (r"\b(?:iex|Invoke-Expression)\b\s*\(", "Invoke-Expression"),
]

# Invisible / confusable unicode: no legitimate reason to appear in source.
INVISIBLE = {
    "​": "zero-width space", "‌": "zero-width non-joiner",
    "‍": "zero-width joiner", "﻿": "zero-width no-break space (BOM mid-file)",
    "⁠": "word joiner", "­": "soft hyphen",
    "‪": "bidi LRE", "‫": "bidi RLE", "‬": "bidi PDF",
    "‭": "bidi LRO", "‮": "bidi RLO",
    "⁦": "bidi LRI", "⁧": "bidi RLI", "⁨": "bidi FSI", "⁩": "bidi PDI",
}

INLINE_ALLOW = re.compile(r"scan:allow\s+([a-z0-9_-]+)", re.I)
MAX_BYTES = 2_000_000  # skip files larger than this (likely data, not reviewable text)


def _compile(rules):
    return [(re.compile(r[0], re.I),) + tuple(r[1:]) for r in rules]


PI = _compile(PROMPT_INJECTION)
DS = _compile(DEVICE_SAFETY)
DESTR = _compile(DESTRUCTIVE)
SEC = [(re.compile(p), label) for p, label in SECRETS]


@dataclass
class Finding:
    level: str
    category: str
    path: str
    line: int
    label: str
    excerpt: str


def classify(path: str, text: str | None = None) -> str:
    """code / doc / other. A known code extension wins; otherwise a file whose first line is a
    shebang (#!/bin/sh, #!/usr/bin/env bash, #!/usr/bin/python3, ...) is an executable script and
    is code too, whatever its name: an extensionless root script must not pass as prose."""
    ext = os.path.splitext(path)[1].lower()
    if ext in CODE_EXT:
        return "code"
    if text is not None and text.lstrip("﻿").startswith("#!"):
        return "code"
    if ext in DOC_EXT:
        return "doc"
    return "other"


def is_agent_steering(path: str) -> bool:
    p = path.replace("\\", "/").lower()
    base = p.rsplit("/", 1)[-1]
    if base in AGENT_STEERING:
        return True
    return any(seg in p for seg in AGENT_STEERING_DIRS)


def is_third_party_steering(path: str) -> bool:
    p = "/" + path.replace("\\", "/").lower()
    return (p.rsplit("/", 1)[-1] in THIRD_PARTY_STEERING or "/.claude-plugin/" in p
            or p.endswith("/ar-gates/tools/base_check.py"))


def looks_binary(path: str) -> bool:
    if os.path.splitext(path)[1].lower() in BINARY_EXT:
        return True
    try:
        with open(path, "rb") as fh:
            chunk = fh.read(4096)
        return b"\x00" in chunk
    except OSError:
        return False


def read_text(path: str):
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return None
        # newline="": a lone CR must stay inside its line, see physical_lines()
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
            return fh.read()
    except OSError:
        return None


# what str.splitlines() treats as a line end besides "\n"; a shell or an interpreter mostly does not
ODD_BREAKS = re.compile("[\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")


def physical_lines(text: str):
    """(number, readings) for every line ended by "\n". The readings are the whole line with the other break
    characters turned into spaces, so a command cut by one of them is seen whole, and then its splitlines() pieces."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    for lineno, line in enumerate(lines, 1):
        line = line.removesuffix("\r")  # CRLF
        joined = ODD_BREAKS.sub(" ", line)
        yield lineno, [joined] if joined == line else [joined, *line.splitlines()]


def _allowed(line_text: str, category: str) -> bool:
    m = INLINE_ALLOW.search(line_text)
    return bool(m and m.group(1).lower() == category.lower())


def binary_checksum_state(path: str, root_rel: str, checksums: dict):
    """None when no list names the file; else True when the list's checksum is the file's own. An entry that
    points at this very path decides; without one, any entry of the same file name may."""
    entries = checksums.get(os.path.basename(root_rel).lower())
    if not entries:
        return None
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                digest.update(block)
    except OSError:
        return False
    own = digest.hexdigest()
    at_path = [d for listed, d in entries if listed == root_rel]
    if at_path:
        return all(d == own for d in at_path)
    return any(d == own for _listed, d in entries)


def scan_file(path: str, checksums: dict, root_rel: str = "", in_diff: bool = False) -> list:
    findings = []
    rel = path.replace("\\", "/")

    if is_agent_steering(rel):
        findings.append(Finding("REVIEW", "agent-steering", rel, 0,
                                 "agent-steering file added/changed: must be a separate owner-reviewed PR", rel))
    elif is_third_party_steering(rel):
        findings.append(Finding("REVIEW", "agent-steering", rel, 0, THIRD_PARTY_LABEL, rel))

    if looks_binary(path):
        listed_ok = binary_checksum_state(path, root_rel or os.path.basename(rel), checksums)
        if listed_ok is None:
            findings.append(Finding("BLOCK", "prebuilt-binary", rel, 0,
                                     "binary added without a SHA256SUMS entry (build from source; no blind binaries)", rel))
        elif not listed_ok:
            findings.append(Finding("BLOCK", "prebuilt-binary", rel, 0,
                                     "binary does not match the checksum listed for it", rel))
        elif in_diff:
            findings.append(Finding("REVIEW", "prebuilt-binary", rel, 0,
                                     "binary with a checksum entry, look at both", rel))
        return findings  # do not pattern-scan binary bodies

    text = read_text(path)
    if text is None:
        try:
            large = os.path.getsize(path) > MAX_BYTES
        except OSError:
            large = False
        why = f"larger than {MAX_BYTES} bytes" if large else "cannot be read"
        findings.append(Finding("REVIEW", "not-scanned", rel, 0, f"{why}, not scanned", rel))
        return findings

    kind = classify(rel, text)
    seen = set()  # one finding per physical line and label, however many readings show it

    def add(level, category, lineno, label, excerpt):
        if (lineno, category, label) not in seen:
            seen.add((lineno, category, label))
            findings.append(Finding(level, category, rel, lineno, label, excerpt))

    for lineno, readings in physical_lines(text):
        for ch, desc in INVISIBLE.items():
            if ch in readings[0]:
                add("BLOCK", "hidden-unicode", lineno, f"invisible/bidi character: {desc}",
                    readings[0].strip()[:160])
                break

    for lineno, readings in physical_lines(text):
        for line in readings:
            for rx, lvl_code, lvl_doc, label in PI:
                if rx.search(line):
                    lvl = lvl_code if kind == "code" else lvl_doc
                    if lvl == "INFO":
                        continue
                    if lvl == "REVIEW" and _allowed(line, "prompt-injection"):
                        continue
                    add(lvl, "prompt-injection", lineno, label, line.strip()[:160])

            for rx, label in SEC:
                if rx.search(line):
                    add("BLOCK", "secret", lineno, f"possible secret: {label}", "<redacted>")

            for rx, lvl_code, lvl_doc, label in DS:
                if rx.search(line):
                    lvl = lvl_code if kind == "code" else lvl_doc
                    if lvl == "INFO":
                        continue
                    if lvl == "REVIEW" and _allowed(line, "device-safety"):
                        continue
                    add(lvl, "device-safety", lineno, label, line.strip()[:160])

            for rx, label in DESTR:
                if rx.search(line):
                    lvl = "BLOCK" if kind == "code" else "REVIEW"
                    if lvl == "REVIEW" and _allowed(line, "destructive"):
                        continue
                    add(lvl, "destructive-shell", lineno, label, line.strip()[:160])

    return findings


CHECKSUM_LINE = re.compile(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")


def collect_hashed_binaries(root: str) -> dict:
    """{file name: [(path from root that the entry points at, sha256), ...]} of every *SHA256SUMS* list."""
    sums = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        folder = os.path.relpath(dirpath, root).replace("\\", "/")
        for fn in filenames:
            if "sha256sums" in fn.lower():
                try:
                    with open(os.path.join(dirpath, fn), "r", encoding="utf-8-sig", errors="replace") as fh:
                        for ln in fh:
                            m = CHECKSUM_LINE.match(ln)
                            if m:
                                listed = posixpath.normpath(posixpath.join(folder, m.group(2)))
                                sums.setdefault(posixpath.basename(listed).lower(), []).append(
                                    (listed, m.group(1).lower()))
                except OSError:
                    pass
    return sums


def _git(root: str, *args: str) -> str:
    # Always `git -C <root>`: the file list must come from the repository being scanned,
    # never from whatever checkout the scanner happens to be started in.
    # git writes file names as bytes: UTF-8 whatever the locale, and a name that is not UTF-8 keeps its bytes
    return subprocess.run(["git", "-C", root, *args], capture_output=True, check=True,
                          encoding="utf-8", errors="surrogateescape").stdout


def default_base(root: str) -> tuple:
    """(base, how) when --base is not given: the merge-base of HEAD with origin/main, or with
    main when origin/main is absent, so EVERY commit of a multi-commit PR is scanned. HEAD~1 only
    as the last resort (no main branch at all), and then it says so."""
    for ref in ("origin/main", "main"):
        try:
            _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
            mb = _git(root, "merge-base", ref, "HEAD").strip()
        except (subprocess.CalledProcessError, OSError):
            continue
        if mb:
            return mb, f"merge-base of {ref} and HEAD ({mb[:12]})"
    return "HEAD~1", "HEAD~1 (no origin/main or main found: only the last commit is scanned)"


def git_changed_files(root: str, base: str):
    """Files added/changed in base...HEAD of the repository at root; None when git fails
    (the caller fails closed: a diff that cannot be listed is not a clean scan)."""
    try:
        # -z: without it git quotes an unusual name and the file is never found. --no-renames: a renamed file is
        # listed as added under its new name. T: a link turned into a regular file is scanned too.
        out = _git(root, "diff", "--name-only", "-z", "--no-renames", "--diff-filter=ACMRT", f"{base}...HEAD")
    except (subprocess.CalledProcessError, OSError) as exc:
        err = getattr(exc, "stderr", "") or str(exc)
        print(f"ERROR: cannot list changed files in {root} for {base}...HEAD: {err.strip()}", file=sys.stderr)
        return None
    return [f for f in out.split("\0") if f]


def git_link_entries(root: str, base: str | None):
    """(path, git mode) of the symbolic links and submodules that base...HEAD adds or changes, or of everything
    tracked when base is None. None when git fails."""
    try:
        if base is None:
            # "<mode> <sha> <stage>\t<path>\0"
            out = _git(root, "ls-files", "-s", "-z")
            entries = [(rec.split("\t", 1)[1], rec.split(" ", 1)[0]) for rec in out.split("\0") if rec]
        else:
            # ":<old mode> <new mode> <old sha> <new sha> <status>\0<path>\0"; T is a file turned into a link
            out = _git(root, "diff", "--raw", "-z", "--no-renames", "--diff-filter=AMT", f"{base}...HEAD")
            parts = out.split("\0")
            entries = [(path, head.split()[1]) for head, path in zip(parts[::2], parts[1::2])]
    except (subprocess.CalledProcessError, OSError, UnicodeError) as exc:
        err = getattr(exc, "stderr", "") or str(exc)
        print(f"ERROR: cannot list git file modes in {root}: {err.strip()}", file=sys.stderr)
        return None
    return [(path, mode) for path, mode in entries if mode in LINK_MODES]


def readable(path: str) -> bool:
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as fh:
            fh.read(1)
        return True
    except OSError:
        return False


def printable(name: str) -> str:
    """A file name is the contributor's text: a line break in it must not start a CI command or a report line."""
    return re.sub("[\x00-\x1f\x7f\x85\u2028\u2029\ud800-\udfff]",
                  lambda m: m.group().encode("unicode_escape").decode("ascii"), name)


def walk_all(root: str) -> list:
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        rel = os.path.relpath(dirpath, root).replace("\\", "/")
        if rel == "security" or rel.startswith("security/"):
            continue  # the scanner's own patterns are not a finding (top-level security/ only)
        for fn in filenames:
            files.append(os.path.join(dirpath, fn))
    return files


def main() -> int:
    ap = argparse.ArgumentParser(description="Quarantine scanner for contributions (Stage 0).")
    ap.add_argument("--base", default="", help="git ref to diff against (PR base). Default: the merge-base "
                    "of HEAD with origin/main (or main), so all commits of the branch are scanned.")
    ap.add_argument("--all", action="store_true", help="scan the whole working tree instead of a diff.")
    ap.add_argument("--root", default=".", help="repository root to scan; every git call runs in it "
                    "(git -C <root>), wherever the scanner is started (default: current dir).")
    ap.add_argument("--format", choices=["text", "json", "github"], default="text")
    ap.add_argument("--report", default="", help="write a markdown report to this path.")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    hashed = collect_hashed_binaries(root)

    base_note = ""
    base = None
    if args.all:
        targets = walk_all(root)
    else:
        if args.base:
            base, how = args.base, f"{args.base} (given with --base)"
        else:
            base, how = default_base(root)
        base_note = f"scan base: {how}; repository: {root}"
        print(base_note, file=sys.stderr)  # stderr: keeps --format json output parseable
        changed = git_changed_files(root, base)
        if changed is None:
            return 2
        # Only the top-level security/ folder (the scanner and its patterns) is skipped. A folder named
        # security deeper in the tree, or work/, dist/ and the like, is scanned: if it is in the diff it is in the repo.
        # git always separates with "/": a backslash is part of the name, not a way into security/
        targets = [os.path.join(root, f) for f in changed if not f.startswith("security/")]

    links = git_link_entries(root, base)
    if links is None and base is not None:
        return 2  # a diff whose modes cannot be listed is not a clean scan
    link_paths = {os.path.join(root, rel) for rel, _mode in links or []}

    findings = []
    for path in targets:
        if not readable(path):
            # a link or a submodule gets its own finding below; in a diff nothing else may pass in silence
            if base is not None and path not in link_paths:
                findings.append(Finding("REVIEW", "not-scanned", path.replace("\\", "/"), 0,
                                        "listed in the diff but not readable, not scanned", path.replace("\\", "/")))
            continue
        rel = os.path.relpath(path, root).replace("\\", "/")
        if args.all and rel.split("/")[0] in SKIP_DIRS:
            continue
        findings.extend(scan_file(path, hashed, rel, in_diff=base is not None))

    for rel, mode in links or []:
        findings.append(Finding("REVIEW", "agent-steering", os.path.join(root, rel).replace("\\", "/"), 0,
                                f"{LINK_MODES[mode]} added/changed: {THIRD_PARTY_LABEL}", f"git mode {mode}"))
    for f in findings:
        if f.excerpt == f.path:
            f.excerpt = printable(f.excerpt)
        f.path = printable(f.path)

    order = {"BLOCK": 0, "REVIEW": 1, "INFO": 2}
    findings.sort(key=lambda f: (order.get(f.level, 9), f.category, f.path, f.line))

    n_block = sum(1 for f in findings if f.level == "BLOCK")
    n_review = sum(1 for f in findings if f.level == "REVIEW")

    if args.format == "json":
        print(json.dumps([asdict(f) for f in findings], ensure_ascii=False, indent=2))
    elif args.format == "github":
        for f in findings:
            kind = "error" if f.level == "BLOCK" else "warning"
            print(f"::{kind} file={f.path},line={f.line}::[{f.category}] {f.label}")
        print(f"BLOCK={n_block} REVIEW={n_review}")
    else:
        if not findings:
            print("Quarantine scan: clean. No BLOCK or REVIEW findings.")
        else:
            for f in findings:
                print(f"[{f.level}] {f.category}  {f.path}:{f.line}\n    {f.label}\n    > {f.excerpt}")
        print(f"\nSummary: {n_block} BLOCK, {n_review} REVIEW, {len(findings)} total.")

    if args.report:
        lines = ["# Quarantine scan report", "",
                 f"- BLOCK: **{n_block}**", f"- REVIEW: **{n_review}**",
                 f"- files scanned: {len(targets)}"]
        if base_note:
            lines.append(f"- {base_note}")
        lines.append("")
        if not findings:
            lines.append("No findings. (Stage 0 only; a security agent and a code-review agent still review the change — see SECURITY-REVIEW.md.)")
        else:
            lines += ["| level | category | file:line | what |", "|---|---|---|---|"]
            for f in findings:
                safe = f.label.replace("|", "\\|")
                lines.append(f"| {f.level} | {f.category} | `{f.path}:{f.line}` | {safe} |")
        lines += ["", "BLOCK findings fail this check and block auto-merge. REVIEW findings do not fail CI "
                  "but must be judged by the security agent / owner before merge.", ""]
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))

    return 2 if n_block else 0


if __name__ == "__main__":
    sys.exit(main())
