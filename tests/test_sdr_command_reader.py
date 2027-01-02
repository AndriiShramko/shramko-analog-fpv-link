# -*- coding: utf-8 -*-
"""The self-test of the command reader (demod/dsp/sdr_command_reader) builds and passes on this system (#414).

It used the Windows names of the file functions only, so it did not build on Linux and Mac. It is built here with
zig cc and run in a temporary folder, because it writes its journal files into the current one.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
READER = os.path.join(REPO, "demod", "dsp", "sdr_command_reader")


def test_command_reader_self_test(tmp_path):
    if importlib.util.find_spec("ziglang") is None:
        pytest.skip("ziglang is not installed")
    exe = str(tmp_path / ("reader.exe" if os.name == "nt" else "reader"))
    built = subprocess.run([sys.executable, "-m", "ziglang", "cc", "-O2", "-I", READER, "-o", exe,
                            os.path.join(READER, "test_sdr_command_reader.c")],
                           capture_output=True, text=True, cwd=REPO)
    assert built.returncode == 0, "the self-test does not build: %s" % built.stderr[-2000:]
    ran = subprocess.run([exe], capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert ran.returncode == 0 and "sdr_command_reader: ALL PASS" in ran.stdout, ran.stdout + ran.stderr
