#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the one-click package zip of v0.4.2-alpha (Windows) and print its SHA-256.

    python -X utf8 -I release/oneclick-v0.4/build_zip.py <output folder>

The zip holds Shramko-Analog-FPV-Link-oneclick-v0.4.2-alpha/ with
    START-HERE-WINDOWS.cmd, READ-ME-FIRST.txt, SAFETY.md, DISCLAIMER.md
    _oneclick/     the launcher, the supervisor, the report collector, tools.json (release/oneclick-v0.4/src)
    _app/v0.3.1/   release/v0.3.1 (v0.4 uses its start-up and restore code)
    _app/v0.4/     release/v0.4 (it sources ../v0.3.1/)
Every file is the blob committed at HEAD, so a checkout's line endings cannot change it. It is reproducible: sorted
names, a fixed date, mode 0755 for scripts and programs and 0644 for the rest; .cmd, .ps1 and .txt of the package
itself get CRLF. It refuses to build when a program differs from the SHA-256 pinned in analog_v04.sh, a file differs
from a SHA256SUMS.txt, or the Goggles Link list of tools.json differs from the one in analog_v04.sh.
The zip goes to the output folder, never into git.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile

NAME = "Shramko-Analog-FPV-Link-oneclick-v0.4.2-alpha"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = "release/oneclick-v0.4/src/"
DATE = (2026, 12, 13, 0, 0, 0)
CRLF = (".cmd", ".ps1", ".txt")


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True).stdout


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def committed(folder):
    """(path below folder, blob at HEAD) of every file git tracks there."""
    for path in git("ls-tree", "-r", "-z", "--name-only", "HEAD", "--", folder).decode("utf-8").split("\0"):
        if path:
            yield path[len(folder):], git("cat-file", "blob", "HEAD:" + path)


def pinned_problems(entries):
    bad = []
    script = entries["_app/v0.4/analog_v04.sh"].decode("utf-8")
    for n in ("analog_view", "radio_hook.bin", "libshramko_gui.so"):
        if sha256(entries.get("_app/v0.4/bin/" + n, b"")) not in script:
            bad.append("v0.4/bin/" + n)
    for folder in ("v0.3.1", "v0.4"):
        for line in entries["_app/%s/SHA256SUMS.txt" % folder].decode("utf-8").splitlines():
            parts = line.split()
            if len(parts) != 2:
                continue
            name = folder + "/" + parts[1].lstrip("*")
            if sha256(entries.get("_app/" + name, b"")) != parts[0]:
                bad.append(name)
    listed = set(json.loads(entries["_oneclick/tools.json"])["goggles_link"].values())
    in_script = re.search(r'^GL_SHAS="([^"]*)"', script, re.M)
    if not in_script or set(in_script.group(1).split()) != listed:
        bad.append("the Goggles Link SHA-256 list (tools.json and analog_v04.sh differ)")
    return bad


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 64
    entries = {}   # name in the zip -> bytes
    for folder in ("v0.3.1", "v0.4"):
        for rel, data in committed("release/%s/" % folder):
            entries["_app/%s/%s" % (folder, rel)] = data
    for rel, data in committed(SRC):
        if rel.lower().endswith(CRLF):
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        entries[rel] = data
    for top in ("SAFETY.md", "DISCLAIMER.md"):   # next to the READ-ME, where _app/v0.4/README.md links them too
        entries[top] = git("cat-file", "blob", "HEAD:" + top)
    bad = pinned_problems(entries)
    if bad:
        print("REFUSED: differs from its pinned SHA-256: " + ", ".join(bad))
        return 1
    listing = "".join("%s *%s\n" % (sha256(entries[k]), k) for k in sorted(entries))
    entries["_oneclick/PACKAGE-SHA256SUMS.txt"] = listing.replace("\n", "\r\n").encode("utf-8")
    os.makedirs(sys.argv[1], exist_ok=True)
    out = os.path.join(sys.argv[1], NAME + ".zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for k in sorted(entries):
            info = zipfile.ZipInfo(NAME + "/" + k, DATE)
            info.create_system = 3
            mode = 0o755 if k.endswith((".sh", ".py")) or "/bin/" in k else 0o644
            info.external_attr = (0o100000 | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, entries[k], compresslevel=9)
    with open(out, "rb") as fh:
        digest = sha256(fh.read())
    with open(out + ".sha256", "w", encoding="utf-8", newline="\n") as fh:
        fh.write("%s *%s\n" % (digest, os.path.basename(out)))
    print("%s  %s  (%d files, %d bytes)" % (digest, out.replace(os.sep, "/"), len(entries), os.path.getsize(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
