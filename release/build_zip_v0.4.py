#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the release zip of v0.4.2-alpha and print its SHA-256.

    python -X utf8 -I release/build_zip_v0.4.py <output folder>

The zip holds analog-v0.4.2-alpha/v0.4 and analog-v0.4.2-alpha/v0.3.1 (v0.4 uses v0.3.1's start-up and restore code).
It takes the files git tracks, as committed at HEAD (so a checkout's line endings cannot change it), and it is
reproducible: sorted names, a fixed date, mode 0755 for scripts and programs, 0644 for the rest. It refuses to build
when a program differs from the SHA-256 pinned in analog_v04.sh or a v0.3.1 file differs from its SHA256SUMS.txt.
"""
import hashlib
import os
import subprocess
import sys
import zipfile

NAME = "analog-v0.4.2-alpha"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATE = (2026, 12, 13, 0, 0, 0)


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True).stdout


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 64
    entries = {}
    for folder in ("v0.3.1", "v0.4"):
        for path in git("ls-files", "-z", f"release/{folder}").decode("utf-8").split("\0"):
            if path:
                entries[path[len("release/"):]] = git("cat-file", "blob", f"HEAD:{path}")
    script = entries["v0.4/analog_v04.sh"].decode("utf-8")
    bad = [n for n in ("analog_view", "radio_hook.bin", "libshramko_gui.so")
           if sha256(entries["v0.4/bin/" + n]) not in script]
    for line in entries["v0.3.1/SHA256SUMS.txt"].decode("utf-8").split("\n"):
        parts = line.split()
        if len(parts) == 2 and sha256(entries.get("v0.3.1/" + parts[1].lstrip("*"), b"")) != parts[0]:
            bad.append("v0.3.1/" + parts[1].lstrip("*"))
    if bad:
        print("REFUSED: differs from its pinned SHA-256: " + ", ".join(bad))
        return 1
    os.makedirs(sys.argv[1], exist_ok=True)
    zpath = os.path.join(sys.argv[1], NAME + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(entries):
            info = zipfile.ZipInfo(NAME + "/" + f, DATE)
            mode = 0o755 if f.endswith((".sh", ".py")) or "/bin/" in f else 0o644
            info.external_attr = (0o100000 | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, entries[f])
    with open(zpath, "rb") as fh:
        print(f"{sha256(fh.read())}  {zpath}  ({len(entries)} files, {os.path.getsize(zpath)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
