#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
r"""Build the one-click .exe of v0.3.1-alpha (issue #98) and print its SHA-256.

    python -X utf8 -I release/oneclick/build_oneclick_exe.py <output folder>

The .exe is START-HERE-WINDOWS.cmd as a single double-clickable file: a PyInstaller onefile build
of exe/launcher_exe.py whose payload is the same content the zip carries —
    _oneclick/   the launchers, the supervisor, the report collector, tools.json (src/_oneclick)
    _app/        release/v0.3.1 byte for byte: the tested start script and its programs
    SAFETY.md, DISCLAIMER.md next to them (the launcher's "R" option opens them)
At run time PyInstaller unpacks that payload next to itself and launcher_exe.py starts the very
same _oneclick\launcher.ps1 the .cmd starts — same questions, same checks, same restore, and the
same SHA-256-checked downloads and nothing new beyond them.

It needs PyInstaller on this machine (pip install pyinstaller) and must run on Windows. Like the
zip builder it refuses when a file of release/v0.3.1 differs from its SHA256SUMS.txt. The exe goes
to the output folder, never into git; the release pins the SHA-256 it prints here (an unsigned exe
shows the SmartScreen "Windows protected your PC" prompt — the README says so honestly).
"""
import hashlib
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
EXE = os.path.join(HERE, "exe")
APP = os.path.join(os.path.dirname(HERE), "v0.3.1")
NAME = "Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha"


def sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 64
    if os.name != "nt":
        print("REFUSED: the .exe must be built on Windows (PyInstaller builds for the host OS).")
        return 1
    sums = {}
    with open(os.path.join(APP, "SHA256SUMS.txt"), encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) == 2:
                sums[parts[1].lstrip("*")] = parts[0]
    for rel, want in sorted(sums.items()):
        p = os.path.join(APP, rel.replace("/", os.sep))
        if os.path.isfile(p) and sha256_file(p) != want:
            print("REFUSED: release/v0.3.1/%s differs from its SHA256SUMS.txt" % rel)
            return 1
    out = os.path.abspath(sys.argv[1])
    build = os.path.join(out, "_exe-build")
    os.makedirs(build, exist_ok=True)
    sep = ";"    # PyInstaller's --add-data separator on Windows
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--console",
           "--name", NAME,
           "--add-data", os.path.join(SRC, "_oneclick") + sep + "_oneclick",
           "--add-data", APP + sep + "_app",
           "--add-data", os.path.join(APP, "SAFETY.md") + sep + ".",
           "--add-data", os.path.join(APP, "DISCLAIMER.md") + sep + ".",
           "--distpath", out, "--workpath", os.path.join(build, "work"),
           "--specpath", build,
           os.path.join(EXE, "launcher_exe.py")]
    rc = subprocess.call(cmd)
    if rc != 0:
        print("REFUSED: PyInstaller failed (exit %d)." % rc)
        return rc
    exe = os.path.join(out, NAME + ".exe")
    digest = sha256_file(exe)
    with open(exe + ".sha256", "w", encoding="utf-8", newline="\n") as fh:
        fh.write("%s *%s\n" % (digest, NAME + ".exe"))
    print("%s  %s  (%d bytes)" % (digest, exe.replace(os.sep, "/"), os.path.getsize(exe)))
    print("Unsigned: first run shows the SmartScreen prompt; More info -> Run anyway (README says so).")
    return 0


if __name__ == "__main__":
    sys.exit(main())