#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T0 — offline decoder test on the recorded I/Q inputs in demod/data/.

Builds decode_data from demod/data/decode_data.c + demod/cvbs_snap/cvbs_snap.c
with whatever C compiler is available, runs the five documented cases and
checks the printed line/click counts against demod/data/README.md.

Usage (from the repository root):
    python tester/run_t0_offline.py

Exit code 0 if every case matches, 1 otherwise.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "demod", "data")
CVBS = os.path.join(ROOT, "demod", "cvbs_snap")

# Expected results, from demod/data/README.md (decoder at commit 1aa4056).
# (filename, layout, env, expected_lines, expected_clicks_pm)
CASES = [
    ("s8_1.iq", "single", {}, 156, 0),
    ("s8_6.iq", "single", {}, 149, 0),
    ("s4_3.iq", "single", {}, 0, 26),
    ("t_a0c.iq", "pair", {"LANE": "mrc"}, 142, 0),
    ("b5_0c.iq", "pair", {"LANE": "div", "FS_AUTO": "1"}, 62, 0),
]
# Combined case: s8_1 + s8_6 in one run must fill a whole field.
COMBINED_EXPECT = "field rows filled 240/240"
# The first `zig cc` build also builds the compiler's own libraries: minutes, 10 on a busy PC.
BUILD_TIMEOUT_S = 1800

USAGE = "Usage: python tester/run_t0_offline.py [--help]"
HELP = USAGE + """

Checks the recorded I/Q inputs in demod/data against SHA256SUMS.txt,
decodes them and reports PASS or FAIL.

Options:
  -h, --help   show this help message and exit
"""


def one_line(text):
    """Show line breaks as escapes, so a message stays on one line."""
    return "".join(repr(c)[1:-1] if c.splitlines() != [c] else c for c in text)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sumfile(data_dir=None):
    """Verify the recordings against SHA256SUMS.txt in data_dir.

    A missing or empty SHA256SUMS.txt, or a recording from CASES that has no
    well-formed entry (a hash and a filename) in it, is a failure that names
    the file. Every well-formed entry is checked (a wrong hash is not masked by
    a later correct one); lines with fewer than two fields are skipped.
    Filenames are compared on their base name, so `./s8_1.iq` matches
    `s8_1.iq`. Returns True only when every CASES recording has a well-formed
    entry and every well-formed entry matches.
    """
    if data_dir is None:
        data_dir = DATA
    sums_path = os.path.join(data_dir, "SHA256SUMS.txt")
    if not os.path.exists(sums_path):
        print("[sha256] FAIL: SHA256SUMS.txt not found")
        return False

    listed = set()
    ok = True
    with open(sums_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            # format: "<sha256>  <filename>"
            parts = line.split()
            if len(parts) < 2:
                continue
            want = parts[0]
            name = os.path.basename(parts[1].lstrip("*"))
            listed.add(name)
            path = os.path.join(data_dir, name)
            if not os.path.exists(path):
                print(f"[sha256] FAIL: MISSING {name}")
                ok = False
                continue
            got = sha256_of(path)
            if got != want:
                print(f"[sha256] FAIL: MISMATCH {name}: want {want} got {got}")
                ok = False

    if not listed:
        print("[sha256] FAIL: SHA256SUMS.txt is empty")
        return False

    for name, _layout, _env, _lines, _clicks in CASES:
        if name not in listed:
            print(f"[sha256] FAIL: {name} not listed in SHA256SUMS.txt")
            ok = False

    if ok:
        print("[sha256] all recorded inputs match SHA256SUMS.txt")
    return ok


def find_compiler():
    """Return a command list that compiles C, or None."""
    candidates = [
        [sys.executable, "-m", "ziglang", "cc"],
        ["gcc"],
        ["clang"],
        ["cc"],
    ]
    print("[build] looking for a C compiler; the first time can take 10 minutes", flush=True)
    with tempfile.TemporaryDirectory(prefix="t0_probe_") as probe_dir:
        source = os.path.join(probe_dir, "probe.c")
        # Never the name of the source: gcc refuses to write over its input.
        result = os.path.join(probe_dir, "probe.exe" if os.name == "nt" else "probe")
        with open(source, "w") as f:
            f.write("int main(void){return 0;}\n")
        for cmd in candidates:
            if shutil.which(cmd[0]) is None and cmd[0] != sys.executable:
                continue
            try:
                r = subprocess.run(cmd + ["-o", result, source],
                                   capture_output=True, timeout=BUILD_TIMEOUT_S)
                if r.returncode == 0:
                    print(f"[build] compiler: {' '.join(cmd)}")
                    return cmd
            except Exception:
                continue
    return None


def build_decode_data(compiler, out_dir):
    exe = os.path.join(out_dir, "decode_data.exe" if os.name == "nt" else "decode_data")
    cmd = compiler + ["-O2", "-I", CVBS, "-o", exe,
                      os.path.join(DATA, "decode_data.c"),
                      os.path.join(CVBS, "cvbs_snap.c")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=BUILD_TIMEOUT_S)
    if r.returncode != 0:
        print("[build] FAILED:")
        print(r.stdout)
        print(r.stderr)
        return None
    print(f"[build] ok: {exe}")
    return exe


def run_case(exe, out_dir, files, env_extra):
    """Run decode_data on the given (path, layout) pairs. Returns stdout."""
    env = dict(os.environ)
    env.update(env_extra)
    out_pgm = os.path.join(out_dir, "t0_out.pgm")
    argv = [exe, out_pgm]
    for path, layout in files:
        argv += [path, layout]
    r = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=300, cwd=out_dir)
    if r.returncode != 0:
        print(f"[run] FAILED rc={r.returncode}")
        print(r.stdout)
        print(r.stderr)
        return None
    return r.stdout


def parse_lines_and_clicks(stdout):
    """Parse the last decode line: returns (lines, clicks_pm) or (None, None)."""
    m = None
    for line in stdout.splitlines():
        mm = re.search(r"clicks=(\d+)/1000 lines=(\d+)", line)
        if mm:
            m = mm
    if not m:
        return None, None
    return int(m.group(2)), int(m.group(1))


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    unknown = [arg for arg in argv if arg not in ("-h", "--help")]
    if unknown:
        print(one_line(f"unknown option: {unknown[0]}"))
        return 2
    if argv:
        print(HELP)
        return 0

    print("T0 — offline decoder test on demod/data recordings")
    print("=" * 60)

    if not check_sumfile():
        print("RESULT: FAIL (recorded inputs do not match SHA256SUMS.txt)")
        return 1

    compiler = find_compiler()
    if compiler is None:
        print("[build] no C compiler found. Install one of:")
        print("        python -m pip install ziglang   (then rerun)")
        print("        gcc / clang on PATH")
        print("RESULT: FAIL (no compiler)")
        return 1

    with tempfile.TemporaryDirectory(prefix="t0_") as out_dir:
        exe = build_decode_data(compiler, out_dir)
        if exe is None:
            print("RESULT: FAIL (build)")
            return 1

        all_ok = True
        for name, layout, env_extra, want_lines, want_clicks in CASES:
            path = os.path.join(DATA, name)
            stdout = run_case(exe, out_dir, [(path, layout)], env_extra)
            if stdout is None:
                print(f"[case] {name} {env_extra}: RUN FAILED")
                all_ok = False
                continue
            lines, clicks = parse_lines_and_clicks(stdout)
            ok = (lines == want_lines and clicks == want_clicks)
            status = "PASS" if ok else "FAIL"
            print(f"[case] {name:10s} {str(env_extra):30s} "
                  f"lines={lines} (want {want_lines}) clicks={clicks}‰ (want {want_clicks}‰) -> {status}")
            if not ok:
                all_ok = False
                print("       full output:")
                for l in stdout.splitlines():
                    print("       | " + l)

        # Combined case: s8_1 + s8_6 fill one field.
        stdout = run_case(exe, out_dir,
                          [(os.path.join(DATA, "s8_1.iq"), "single"),
                           (os.path.join(DATA, "s8_6.iq"), "single")], {})
        if stdout is None:
            print("[case] s8_1+s8_6 combined: RUN FAILED")
            all_ok = False
        elif COMBINED_EXPECT in stdout:
            print(f"[case] s8_1+s8_6 combined: {COMBINED_EXPECT} -> PASS")
        else:
            print(f"[case] s8_1+s8_6 combined: expected '{COMBINED_EXPECT}' -> FAIL")
            for l in stdout.splitlines():
                print("       | " + l)
            all_ok = False

    print("=" * 60)
    print("RESULT: " + ("PASS" if all_ok else "FAIL"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
