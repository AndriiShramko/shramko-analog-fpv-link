#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the release zip of release/v0.3.1 and print its SHA-256.

    python -X utf8 -I release/build_zip_v0.3.1.py <output folder>
    python -X utf8 -I release/build_zip_v0.3.1.py --sums      (rewrite v0.3.1/SHA256SUMS.txt from the files)

The zip is reproducible: sorted names, a fixed date, mode 0755 for scripts and programs, 0644 for the rest.
It holds the folder as analog-v0.3.1-alpha/... . It refuses to build when a file differs from SHA256SUMS.txt
or when a Python cache folder is in the release folder. The zip goes to the output folder, never into git.
"""
import hashlib
import os
import sys
import zipfile

NAME = "analog-v0.3.1-alpha"
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "v0.3.1")
DATE = (2026, 12, 11, 0, 0, 0)
EXEC = (".sh", ".py")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def listing():
    files = []
    for dirpath, _dirs, names in os.walk(SRC):
        for n in names:
            files.append(os.path.relpath(os.path.join(dirpath, n), SRC).replace(os.sep, "/"))
    files.sort()
    return files


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 64
    files = listing()
    cache = [f for f in files if "__pycache__/" in f or f.endswith(".pyc")]
    if cache:
        print("REFUSED: Python cache files in the release folder: " + ", ".join(cache))
        return 1
    if sys.argv[1] == "--sums":
        lines = [f"{sha256(os.path.join(SRC, f))} *{f}\n" for f in files if f != "SHA256SUMS.txt"]
        with open(os.path.join(SRC, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as fh:
            fh.writelines(lines)
        print(f"SHA256SUMS.txt: {len(lines)} files")
        return 0
    out_dir = sys.argv[1]
    sums = {}
    with open(os.path.join(SRC, "SHA256SUMS.txt"), encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) == 2:
                sums[parts[1].lstrip("*")] = parts[0]
    bad = [f for f in files if f != "SHA256SUMS.txt" and sums.get(f) != sha256(os.path.join(SRC, f))]
    missing = [f for f in sums if f not in files]
    if bad or missing:
        print("REFUSED: not in SHA256SUMS.txt or different: " + ", ".join(bad + missing))
        return 1
    os.makedirs(out_dir, exist_ok=True)
    zpath = os.path.join(out_dir, NAME + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in files:
            info = zipfile.ZipInfo(NAME + "/" + f, DATE)
            mode = 0o755 if f.endswith(EXEC) or f.startswith("bin/") else 0o644
            info.external_attr = (0o100000 | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(os.path.join(SRC, f), "rb") as fh:
                z.writestr(info, fh.read())
    print(f"{sha256(zpath)}  {zpath}  ({len(files)} files, {os.path.getsize(zpath)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
