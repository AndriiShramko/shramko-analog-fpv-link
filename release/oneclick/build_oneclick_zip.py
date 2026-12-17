#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the one-click package zip of v0.3.1-alpha and print its SHA-256.

    python -X utf8 -I release/oneclick/build_oneclick_zip.py <output folder>

The zip holds Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha/ with
    START-HERE-WINDOWS.cmd, START-HERE-MAC.command, READ-ME-FIRST.txt, SAFETY.md, DISCLAIMER.md
    _oneclick/   the launchers, the supervisor, the report collector, tools.json (src/_oneclick)
    _app/        release/v0.3.1 byte for byte: the tested start script and its programs
It is reproducible (sorted names, a fixed date, modes 0755 for scripts and 0644 for the rest, LF in shell scripts,
CRLF in .cmd/.ps1/.txt). It refuses to build when a file of release/v0.3.1 differs from its SHA256SUMS.txt.
The zip goes to the output folder, never into git.
"""
import hashlib
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
APP = os.path.join(os.path.dirname(HERE), "v0.3.1")
NAME = "Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha"
DATE = (2026, 12, 12, 0, 0, 0)
CRLF = (".cmd", ".ps1", ".txt")
LF_TEXT = (".sh", ".command", ".py", ".json")
EXEC_NAMES = ("sha256sum", "timeout")
EXEC_EXT = (".sh", ".command", ".py")


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def files_of(root):
    out = []
    for dirpath, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for n in names:
            if n.endswith(".pyc"):
                continue
            out.append(os.path.relpath(os.path.join(dirpath, n), root).replace(os.sep, "/"))
    return sorted(out)


def normalise(rel, data):
    low = rel.lower()
    if low.endswith(CRLF):
        return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    if low.endswith(LF_TEXT) or os.path.basename(rel) in EXEC_NAMES:
        return data.replace(b"\r\n", b"\n")
    return data


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 64
    sums = {}
    with open(os.path.join(APP, "SHA256SUMS.txt"), encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) == 2:
                sums[parts[1].lstrip("*")] = parts[0]
    entries = {}   # name in zip -> bytes
    for rel in files_of(APP):
        with open(os.path.join(APP, rel), "rb") as fh:
            data = fh.read()
        if rel != "SHA256SUMS.txt" and rel in sums and sha256_bytes(data) != sums[rel]:
            print("REFUSED: release/v0.3.1/%s differs from its SHA256SUMS.txt" % rel)
            return 1
        entries["_app/" + rel] = data     # byte for byte: no line-ending change in the tested package
    for rel in files_of(SRC):
        with open(os.path.join(SRC, rel), "rb") as fh:
            entries[rel] = normalise(rel, fh.read())
    for top in ("SAFETY.md", "DISCLAIMER.md"):   # next to the READ-ME so a beginner sees them
        entries[top] = entries["_app/" + top]
    listing = "".join("%s *%s\n" % (sha256_bytes(entries[k]), k) for k in sorted(entries))
    entries["_oneclick/PACKAGE-SHA256SUMS.txt"] = listing.replace("\n", "\r\n").encode("utf-8")
    os.makedirs(sys.argv[1], exist_ok=True)
    out = os.path.join(sys.argv[1], NAME + ".zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for k in sorted(entries):
            zi = zipfile.ZipInfo(NAME + "/" + k, DATE)
            zi.create_system = 3
            execbit = k.endswith(EXEC_EXT) or os.path.basename(k) in EXEC_NAMES or "/bin/" in ("/" + k)
            zi.external_attr = (0o100755 if execbit else 0o100644) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, entries[k])
    with open(out, "rb") as fh:
        digest = sha256_bytes(fh.read())
    with open(out + ".sha256", "w", encoding="utf-8", newline="\n") as fh:
        fh.write("%s *%s\n" % (digest, os.path.basename(out)))
    print("%s  %s  (%d files, %d bytes)" % (digest, out.replace(os.sep, "/"), len(entries), os.path.getsize(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
