#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the release zip of v0.8.0-alpha and print its SHA-256.

    python -X utf8 -I release/build_zip_v0.8.0.py <output folder>

The zip holds analog-v0.8.0-alpha/v0.8.0 (analog in the goggles' own menu, firmware 01.00.1600; plus the N3 and
Goggles 2 Try packages under models/). It takes the files git tracks, as committed at HEAD (so a checkout's line
endings cannot change it), and it is reproducible: sorted names, a fixed date, mode 0755 for scripts, 0644 for the
rest. It refuses to build when a file differs from v0.8.0/SHA256SUMS.txt or the tinkerglass bundle differs from the
SHA-256 pinned in menu/orchestrator/analog_menu.py.
"""
import hashlib
import os
import re
import subprocess
import sys
import zipfile

NAME = "analog-v0.8.0-alpha"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATE = (2026, 12, 28, 0, 0, 0)
BUNDLE = "v0.8.0/menu/goggles-mods/dist-tinkerglass/tinkerglass-0.5.0-dev-0274146-zv902-shramko2.zip"


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True).stdout


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 64
    entries = {}
    for path in git("ls-tree", "-r", "-z", "--name-only", "HEAD", "release/v0.8.0").decode("utf-8").split("\0"):
        if path:
            entries[path[len("release/"):]] = git("cat-file", "blob", f"HEAD:{path}")
    bad = []
    listed = set()
    for line in entries["v0.8.0/SHA256SUMS.txt"].decode("utf-8").split("\n"):
        parts = line.split()
        if len(parts) == 2:
            name = "v0.8.0/" + parts[1].lstrip("*")
            listed.add(name)
            if sha256(entries.get(name, b"")) != parts[0]:
                bad.append(name)
    pinned = re.search(r"PINNED_SHA256 = '([0-9a-f]{64})'",
                       entries["v0.8.0/menu/orchestrator/analog_menu.py"].decode("utf-8")).group(1)
    if sha256(entries[BUNDLE]) != pinned:
        bad.append(BUNDLE)
    unlisted = [n for n in entries if n not in listed and not n.endswith(("SHA256SUMS.txt", ".gitattributes"))]
    if bad or unlisted:
        print("REFUSED: differs from its pinned SHA-256: " + ", ".join(bad) + "; not in SHA256SUMS.txt: "
              + ", ".join(unlisted))
        return 1
    os.makedirs(sys.argv[1], exist_ok=True)
    zpath = os.path.join(sys.argv[1], NAME + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(entries):
            info = zipfile.ZipInfo(NAME + "/" + f, DATE)
            mode = 0o755 if f.endswith((".sh", ".py", ".ps1")) else 0o644
            info.external_attr = (0o100000 | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, entries[f])
    with open(zpath, "rb") as fh:
        print(f"{sha256(fh.read())}  {zpath}  ({len(entries)} files, {os.path.getsize(zpath)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
