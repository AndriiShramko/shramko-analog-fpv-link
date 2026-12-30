# -*- coding: utf-8 -*-
"""The three common input slips of g2g_video.py must print one clear line and exit 2.

Issue #307: people who film the latency test meet `docs/latency/tools/g2g_video.py` for the
first time and three slips end in a long Python traceback instead of a clear message:

  1. ``ffmpeg`` is not installed;
  2. the video file name is wrong;
  3. a region has three numbers instead of four (``--stim 10,20,30``).

Each case below runs the tool as a subprocess and asserts:

  * exit status 2 (0 = "measured" and 1 = "no number" keep their meaning),
  * one clear line on stderr that names what is missing or wrong,
  * no ``Traceback``.

The ``ffmpeg`` case runs the tool with a ``PATH`` that has no ``ffmpeg`` in it, so the test
passes on a computer without ``ffmpeg`` as well as on one that has it.
"""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "docs", "latency", "tools", "g2g_video.py")


def run_tool(args, path=None):
    env = dict(os.environ)
    if path is not None:
        env["PATH"] = path
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", TOOL] + args,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    return r.returncode, r.stdout, r.stderr


def no_traceback(out, err):
    return "Traceback" not in out and "Traceback" not in err


def test_region_with_three_numbers_is_a_clear_error():
    # The region is checked before the file or ffmpeg, so no real file or ffmpeg is needed.
    rc, out, err = run_tool(["video", "clip.mp4", "--stim", "10,20,30",
                             "--eye", "0,0,10,10"])
    assert rc == 2
    assert no_traceback(out, err)
    assert "--stim" in err and "four numbers" in err


def test_wrong_file_name_is_a_clear_error(tmp_path):
    missing = str(tmp_path / "no_such_video.mp4")
    rc, out, err = run_tool(["video", missing, "--stim", "0,0,10,10",
                             "--eye", "0,0,10,10"])
    assert rc == 2
    assert no_traceback(out, err)
    assert "not found" in err and repr(missing) in err  # repr doubles backslashes on Windows


def test_missing_ffmpeg_is_a_clear_error(tmp_path):
    dummy = tmp_path / "clip.mp4"
    dummy.write_bytes(b"")
    empty_bin = tmp_path / "no_bin"
    empty_bin.mkdir()
    rc, out, err = run_tool(["video", str(dummy), "--stim", "0,0,10,10",
                             "--eye", "0,0,10,10"], path=str(empty_bin))
    assert rc == 2
    assert no_traceback(out, err)
    assert "ffmpeg" in err
