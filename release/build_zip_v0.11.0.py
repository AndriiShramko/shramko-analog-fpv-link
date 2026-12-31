#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the release zip of v0.11.0-alpha and print its SHA-256.

    python -X utf8 -I release/build_zip_v0.11.0.py <output folder>
    python -X utf8 -I release/build_zip_v0.11.0.py --write-sums      write the package's two SHA256SUMS.txt again, then commit

The zip holds analog-v0.11.0-alpha/v0.11.0 (analog in the goggles' own menu, firmware 01.00.1600; plus the N3 and
Goggles 2 Try packages under models/). It takes the files git tracks, as committed at HEAD (so a checkout's line
endings cannot change it), and it is reproducible: sorted names, a fixed date, mode 0755 for scripts, 0644 for the
rest. It refuses to build when a file differs from v0.11.0/SHA256SUMS.txt or the tinkerglass bundle differs from the
one named in menu/orchestrator/bundle_pin.py, the only place that names the bundle.
"""
import hashlib
import os
import re
import subprocess
import sys
import zipfile

NAME = "analog-v0.11.0-alpha"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATE = (2026, 12, 28, 0, 0, 0)
DIST = "menu/goggles-mods/dist-tinkerglass/"
PIN = "menu/orchestrator/bundle_pin.py"
NOT_LISTED = ("SHA256SUMS.txt", ".gitattributes")


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True).stdout


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_pin(text):
    """The NAME = 'value' lines of bundle_pin.py."""
    return dict(re.findall(r"^([A-Z][A-Z0-9_]*) = '([^'\\\n]*)'$", text, re.M))


def write_sums():
    """The sums of the files git tracks (or has staged) in the package, as they are on the disk now."""
    pkg = os.path.join(ROOT, "release", "v0.11.0")

    def digest(name):
        with open(os.path.join(pkg, name), "rb") as f:
            return sha256(f.read())
    with open(os.path.join(pkg, PIN), encoding="utf-8") as f:
        name = read_pin(f.read())["ZIP"]
    tracked = git("ls-files", "-z", "release/v0.11.0").decode("utf-8").split("\0")
    names = sorted(p[len("release/v0.11.0/"):] for p in tracked if p and not p.endswith(NOT_LISTED))
    for folder, rows in ((DIST, [(digest(DIST + name), name)]), ("", [(digest(n), n) for n in names])):
        with open(os.path.join(pkg, folder, "SHA256SUMS.txt"), "wb") as f:
            f.write("".join(f"{sha} *{n}\n" for sha, n in rows).encode("utf-8"))
    print(f"{len(names)} files listed")
    return 0


def main():
    if sys.argv[1:] == ["--write-sums"]:
        return write_sums()
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        print(__doc__)
        return 64
    entries = {}
    for path in git("ls-tree", "-r", "-z", "--name-only", "HEAD", "release/v0.11.0").decode("utf-8").split("\0"):
        if path:
            entries[path[len("release/"):]] = git("cat-file", "blob", f"HEAD:{path}")
    bad = []
    listed = set()
    for line in entries["v0.11.0/SHA256SUMS.txt"].decode("utf-8").split("\n"):
        parts = line.split()
        if len(parts) == 2:
            name = "v0.11.0/" + parts[1].lstrip("*")
            listed.add(name)
            if sha256(entries.get(name, b"")) != parts[0]:
                bad.append(name)
    pin = read_pin(entries["v0.11.0/" + PIN].decode("utf-8"))
    bundles = [n for n in entries if n.startswith("v0.11.0/" + DIST) and n.endswith(".zip")]
    if bundles != ["v0.11.0/" + DIST + pin["ZIP"]] or sha256(entries[bundles[0]]) != pin["SHA256"]:
        bad.append(", ".join(bundles) or "no tinkerglass bundle")
    unlisted = [n for n in entries if n not in listed and not n.endswith(NOT_LISTED)]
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
