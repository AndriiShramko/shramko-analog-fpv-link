#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_stimulus_lock.py -- M8 test: our decoder locks completely on free-visor's ESP32-S3
colour-bar stimulus. Runs the whole chain with no hardware:

  1. gen_stimulus.py builds the vendored bars_frame generator and writes the stimulus at
     15.36 MS/s (single format, the same as demod/data/*.iq);
  2. builds demod/data/decode_data.c against demod/cvbs_snap (zig by repo convention, or gcc);
  3. decodes the stimulus and asserts the decoder's summary line shows a full lock:
     the rate is detected as 15.36 MS/s, the line length is the NTSC one (~976 samples),
     the vertical sync is found, the synthetic (noiseless) stimulus decodes with 0 clicks,
     and at least 200 field rows are written.

Exit 0 = PASS, non-zero = FAIL. Usage:  python demod/testtx/test_stimulus_lock.py
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


def _cc() -> list[str]:
    """Same convention as gen_stimulus.py: zig first, then gcc/cc/clang from PATH."""
    r = subprocess.run([sys.executable, "-m", "ziglang", "version"], capture_output=True, text=True)
    if r.returncode == 0:
        return [sys.executable, "-m", "ziglang", "cc"]
    for cand in ("gcc", "cc", "clang"):
        if shutil.which(cand):
            return [cand]
    raise SystemExit("no C compiler found: `python -m pip install ziglang` or put gcc on PATH")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="testtx_lock_")
    iq = os.path.join(tmp, "stim.iq")
    pgm = os.path.join(tmp, "field.pgm")
    exe = os.path.join(tmp, "decode_data")
    try:
        # 1. The stimulus, from the vendored generator.
        r = subprocess.run([sys.executable, os.path.join(HERE, "gen_stimulus.py"), iq, "2"],
                           capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode != 0:
            sys.stderr.write(r.stderr)
            print("FAIL: gen_stimulus.py did not run")
            return 1

        # 2. The reference snapshot decoder (the same tool demod/data/README.md documents).
        cmd = _cc() + ["-O2", "-I", os.path.join(REPO, "demod", "cvbs_snap"), "-o", exe,
                       os.path.join(REPO, "demod", "data", "decode_data.c"),
                       os.path.join(REPO, "demod", "cvbs_snap", "cvbs_snap.c")]
        subprocess.run(cmd, check=True)

        # 3. Decode and assert the full lock.
        r = subprocess.run([exe, pgm, iq, "single"], capture_output=True, text=True)
        out = r.stdout
        sys.stdout.write(out)
        m = re.search(r"fs=(\d+)\s+L=([\d.]+).*?vref=(\d+)\s+clicks=(\d+)/1000\s+lines=(\d+)\s+rej=(\d+)", out)
        if not m:
            print("FAIL: no decoder summary line in the output")
            return 1
        fs, L, vref, clicks, lines, rej = m.groups()
        rows = re.search(r"field rows filled (\d+)/(\d+)", out)
        ok = (fs == "15360000"
              and 970.0 <= float(L) <= 982.0
              and vref == "1"
              and clicks == "0"
              and int(lines) >= 200
              and rej == "0"
              and (rows is None or int(rows.group(1)) >= 200))
        print("TEST stimulus lock: fs=%s L=%s vref=%s clicks=%s/1000 lines=%s rej=%s -> %s"
              % (fs, L, vref, clicks, lines, rej, "PASS" if ok else "FAIL"))
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())