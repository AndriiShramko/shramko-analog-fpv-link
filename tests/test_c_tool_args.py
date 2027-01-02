# -*- coding: utf-8 -*-
"""The arguments of the two C tools that run the decoder on a recording (#361).

demod/data/decode_data.c and demod/synth/snap_probe.c used to take every unknown type as `single` and every
unknown lane as a number, so a typing mistake looked like a bad recording. Both are built here with zig cc and
run on the recordings in demod/data, with good words and with wrong ones.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(REPO, "demod", "cvbs_snap")
DATA = os.path.join(REPO, "demod", "data")
SINGLE = os.path.join(DATA, "s8_1.iq")
SINGLE_2 = os.path.join(DATA, "s8_6.iq")
PAIR = os.path.join(DATA, "t_a0c.iq")

SOURCES = {
    "decode_data": [os.path.join(DATA, "decode_data.c"), os.path.join(SNAP, "cvbs_snap.c")],
    "snap_probe": [os.path.join(REPO, "demod", "synth", "snap_probe.c")],
}
BAD_TYPES = ["Pair", "pairs", "singl", "singles", ""]
GOOD_LANES = ["0", "1", "mrc", "div"]
BAD_LANES = ["x", "7", "2", "-1", "01", "1x", "m", "MRC", "divx"]


def _build(name, out_dir):
    exe = os.path.join(out_dir, name + (".exe" if os.name == "nt" else ""))
    return exe, subprocess.run([sys.executable, "-m", "ziglang", "cc", "-O2", "-I", SNAP, "-o", exe]
                               + SOURCES[name] + ([] if os.name == "nt" else ["-lm"]),
                               capture_output=True, text=True, cwd=REPO)


@pytest.fixture(scope="module")
def tools(tmp_path_factory):
    if importlib.util.find_spec("ziglang") is None:
        pytest.skip("ziglang is not installed")
    out_dir = str(tmp_path_factory.mktemp("c_tools"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        built = dict(zip(SOURCES, pool.map(lambda n: _build(n, out_dir), SOURCES)))
    for name, (_, r) in built.items():
        assert r.returncode == 0, "%s does not build: %s" % (name, r.stderr[-2000:])
    return {name: exe for name, (exe, _) in built.items()}


def _run(cmd, lane=None):
    env = {k: v for k, v in os.environ.items() if k not in ("LANE", "FS_AUTO")}
    if lane is not None:
        env["LANE"] = lane
    return subprocess.run(cmd, capture_output=True, text=True, env=env)


def _refused(r, code, word):
    assert r.returncode == code, (r.returncode, r.stdout, r.stderr)
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1, r.stderr
    assert word in r.stderr


# --- decode_data

def _decode(tools, out, *args, lane=None):
    return _run([tools["decode_data"], str(out)] + list(args), lane)


def test_decode_data_takes_single_and_pair(tools, tmp_path):
    out = tmp_path / "o.pgm"
    r = _decode(tools, out, SINGLE, "single", PAIR, "pair")
    assert r.returncode == 0, r.stderr
    first, second = r.stdout.splitlines()[:2]
    assert " stride=2 " in first and " stride=4 " in second
    assert " lines=0 " not in first
    assert out.read_bytes().startswith(b"P5\n640 ")


def test_decode_data_takes_every_lane(tools, tmp_path):
    """Four words, four different results; without LANE it is lane 0 (overloaded in this recording: no lines)."""
    seen = {}
    for lane in [None] + GOOD_LANES:
        r = _decode(tools, tmp_path / "o.pgm", PAIR, "pair", lane=lane)
        assert r.returncode == 0, r.stderr
        seen[lane] = r.stdout
    assert seen[None] == seen["0"]
    assert len(set(seen.values())) == len(GOOD_LANES)
    assert " lines=0 " not in seen["mrc"]


@pytest.mark.parametrize("word", BAD_TYPES)
def test_decode_data_refuses_an_unknown_type(tools, tmp_path, word):
    out = tmp_path / "o.pgm"
    _refused(_decode(tools, out, PAIR, word), 1, "'%s'" % word)
    assert not out.exists()


def test_decode_data_checks_every_type_before_it_decodes(tools, tmp_path):
    out = tmp_path / "o.pgm"
    _refused(_decode(tools, out, SINGLE, "single", PAIR, "Pair"), 1, "'Pair'")
    assert not out.exists()


def test_decode_data_refuses_a_file_without_a_type(tools, tmp_path):
    out = tmp_path / "o.pgm"
    _refused(_decode(tools, out, SINGLE, "single", SINGLE_2), 1, SINGLE_2)
    assert not out.exists()


@pytest.mark.parametrize("lane", BAD_LANES)
def test_decode_data_refuses_an_unknown_lane(tools, tmp_path, lane):
    out = tmp_path / "o.pgm"
    _refused(_decode(tools, out, PAIR, "pair", lane=lane), 1, "'%s'" % lane)
    assert not out.exists()


# --- snap_probe

def _probe(tools, *args):
    return _run([tools["snap_probe"]] + list(args))


def test_snap_probe_takes_good_words(tools):
    r = _probe(tools, SINGLE, "single")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["lines"] > 0
    seen = {}
    for lane in [None] + GOOD_LANES:
        r = _probe(tools, PAIR, "pair", *([lane] if lane else []))
        assert r.returncode == 0, r.stderr
        seen[lane] = r.stdout
    assert seen[None] == seen["0"]
    assert len(set(seen.values())) == len(GOOD_LANES)
    assert json.loads(seen["mrc"])["lines"] > 0


@pytest.mark.parametrize("word", BAD_TYPES)
def test_snap_probe_refuses_an_unknown_type(tools, word):
    _refused(_probe(tools, PAIR, word), 2, "'%s'" % word)


@pytest.mark.parametrize("lane", BAD_LANES)
def test_snap_probe_refuses_an_unknown_lane(tools, lane):
    _refused(_probe(tools, PAIR, "pair", lane), 2, "'%s'" % lane)
