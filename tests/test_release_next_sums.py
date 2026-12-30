# SPDX-License-Identifier: AGPL-3.0-or-later
"""release/next must pass its own checksum gate on a clean clone.

`host_gate` in release/next/analog_common.sh refuses to touch the goggles when a file differs from SHA256SUMS.txt or is
missing. A change to a listed file without a new sum, or a hook that `*.bin` in .gitignore kept out of the commit, makes
every fresh copy refuse. No goggles needed.
"""
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NEXT = ROOT / "release" / "next"
LINE = re.compile(r"^([0-9a-f]{64}) [ *](.+)$")


def problems(folder):
    out = []
    for line in (folder / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        m = LINE.match(line)
        if not m:
            out.append("bad line: %r" % line)
            continue
        p = folder / m.group(2)
        if not p.is_file():
            out.append("missing: " + m.group(2))
        elif hashlib.sha256(p.read_bytes()).hexdigest() != m.group(1):
            out.append("differs: " + m.group(2))
    return out


def test_every_listed_file_matches():
    assert problems(NEXT) == []


def test_every_listed_file_is_in_git():
    """On the maintainer's disk an ignored file is there and the first test passes; a clean clone does not have it."""
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    tracked = subprocess.run(["git", "-C", str(NEXT), "ls-files", "."], capture_output=True, text=True, check=True)
    names = [LINE.match(x).group(2) for x in (NEXT / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()]
    assert sorted(set(names) - set(tracked.stdout.splitlines())) == []


def test_negative_control(tmp_path):
    """The check really finds both faults."""
    (tmp_path / "a.sh").write_bytes(b"new\n")
    (tmp_path / "SHA256SUMS.txt").write_text(
        "%s *a.sh\n%s *hooks/b.bin\n" % (hashlib.sha256(b"old\n").hexdigest(), "0" * 64), encoding="utf-8")
    assert problems(tmp_path) == ["differs: a.sh", "missing: hooks/b.bin"]
