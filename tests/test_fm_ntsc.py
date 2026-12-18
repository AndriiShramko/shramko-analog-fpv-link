# -*- coding: utf-8 -*-
"""fm_ntsc.py must decode the five goggles recordings like the C oracle cvbs_snap.c.

The C decoder (demod/cvbs_snap/cvbs_snap.c) is the reference: demod/data/README.md
lists its expected numbers per file and lane. These tests run the numpy port
(demod/fm_ntsc.py) on the same files and compare against those numbers, per issue
#23: samples per line within 0.2, lines written within 5 % (or 3 lines), s8_1 +
s8_6 fill at least 230 of 240 rows, and the picture PSNR against the C decoder's
image at least 30 dB on the rows both wrote.

The C oracle is rebuilt on demand with zig (the command in demod/data/README.md)
into the repo root; the build needs no network. If the build fails the image
comparison is skipped, the number checks still run.
"""

import importlib.util
import os
import subprocess
import sys

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "demod", "data")
spec = importlib.util.spec_from_file_location(
    "fm_ntsc", os.path.join(REPO, "demod", "fm_ntsc.py")
)
fm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fm)

# (file, format, lane, fs_auto, expected lines written, expected rejected)
CASES = [
    ("s8_1.iq", "single", 0, False, 156, 0),
    ("s8_6.iq", "single", 0, False, 149, 0),
    ("s4_3.iq", "single", 0, False, 0, 0),
    ("t_a0c.iq", "pair", 0, False, 0, 98),
    ("t_a0c.iq", "pair", 1, False, 101, 26),
    ("t_a0c.iq", "pair", fm.LANE_MRC, False, 142, 1),
    ("t_a0c.iq", "pair", fm.LANE_DIV, False, 142, 1),
    ("b5_0c.iq", "pair", 0, True, 0, 0),
    ("b5_0c.iq", "pair", 1, True, 62, 0),
    ("b5_0c.iq", "pair", fm.LANE_MRC, True, 23, 1),
    ("b5_0c.iq", "pair", fm.LANE_DIV, True, 62, 0),
]
# The expected samples per line from demod/data/README.md (the C oracle's numbers).
EXPECTED_L = {
    ("s8_1.iq", 0, False): 976.17,
    ("s8_6.iq", 0, False): 976.22,
    ("s4_3.iq", 0, False): 976.14,
    ("t_a0c.iq", 0, False): 976.03,
    ("t_a0c.iq", 1, False): 976.16,
    ("t_a0c.iq", fm.LANE_MRC, False): 976.19,
    ("t_a0c.iq", fm.LANE_DIV, False): 976.19,
    ("b5_0c.iq", 0, True): 0.0,
    ("b5_0c.iq", 1, True): 1952.38,
    ("b5_0c.iq", fm.LANE_MRC, True): 1949.52,
    ("b5_0c.iq", fm.LANE_DIV, True): 1952.38,
}


def _lane_arg(lane):
    return {0: "0", 1: "1", fm.LANE_MRC: "mrc", fm.LANE_DIV: "div"}[lane]


def _decode(file_name, fmt, lane, fs_auto):
    """Run the numpy decoder on one recording and return (state, luma)."""
    st = fm.SnapDecoder()
    iq = fm._read_iq(os.path.join(DATA, file_name))
    stride = 4 if fmt == "pair" else 2
    # decode_i16 takes the flat int16 array and the number of complex steps
    st.decode_i16(iq, iq.size // stride, stride,
                  lane if stride == 4 else 0, 0 if fs_auto else 15360000)
    return st, st.luma


@pytest.fixture(scope="module")
def c_pgm(tmp_path_factory):
    """Build the C oracle and decode every CASE into its own PGM. Returns a dict
    (file_name, lane, fs_auto) -> path, or skips when the build failed. The oracle
    binary is built inside a pytest temp dir, so the repo tree stays free of a
    prebuilt binary (the quarantine scan --all flags one in the working tree)."""
    build_dir = tmp_path_factory.mktemp("c_oracle_build")
    dec = str(build_dir / "decode_data")
    src = [os.path.join(REPO, "demod", "data", "decode_data.c"),
           os.path.join(REPO, "demod", "cvbs_snap", "cvbs_snap.c")]
    r = subprocess.run([sys.executable, "-m", "ziglang", "cc", "-O2",
                        "-I", os.path.join(REPO, "demod", "cvbs_snap"),
                        "-o", dec] + src, capture_output=True, text=True, cwd=REPO)
    if r.returncode != 0:
        pytest.skip("C oracle build failed (ziglang not available): %s" % r.stderr.strip()[:200])
    if not os.path.exists(dec) and os.path.exists(dec + ".exe"):
        dec += ".exe"
    out = {}
    for file_name, fmt, lane, fs_auto, _, _ in CASES:
        pgm = str(tmp_path_factory.mktemp("c_%s_%s_%s" % (file_name, lane, fs_auto)) / "c.pgm")
        env = dict(os.environ)
        env["LANE"] = _lane_arg(lane)
        if fs_auto:
            env["FS_AUTO"] = "1"
        r = subprocess.run([dec, pgm, os.path.join(DATA, file_name), fmt],
                           capture_output=True, text=True, env=env, cwd=REPO)
        assert r.returncode == 0, r.stderr
        out[(file_name, lane, fs_auto)] = pgm
    return out


def _read_pgm(path):
    with open(path, "rb") as fh:
        data = fh.read()
    parts = data.split(b"\n", 3)
    assert parts[0] == b"P5", parts[0]
    w, h = map(int, parts[1].split())
    assert parts[2] == b"255"
    return np.frombuffer(parts[3], dtype=np.uint8).reshape(h, w)


def _psnr(a, b):
    mse = float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2))
    return float("inf") if mse == 0 else 10.0 * np.log10(255.0 * 255.0 / mse)


@pytest.mark.parametrize("file_name,fmt,lane,fs_auto,lines,rej", CASES)
def test_lines_written_match_the_c_oracle(file_name, fmt, lane, fs_auto, lines, rej):
    st, _ = _decode(file_name, fmt, lane, fs_auto)
    assert st.lines_written == lines, (file_name, lane, fs_auto, st.lines_written)
    assert st.lines_rejected == rej, (file_name, lane, fs_auto, st.lines_rejected)


@pytest.mark.parametrize("file_name,fmt,lane,fs_auto,lines,rej", CASES)
def test_samples_per_line_within_0_2(file_name, fmt, lane, fs_auto, lines, rej):
    st, _ = _decode(file_name, fmt, lane, fs_auto)
    want = EXPECTED_L[(file_name, lane, fs_auto)]
    if want == 0.0:
        assert st.line_samples == 0.0     # no sync found at all: the C prints 0
    else:
        assert abs(st.line_samples - want) <= 0.2, (file_name, lane, fs_auto, st.line_samples)


def test_s8_1_and_s8_6_fill_the_field():
    st = fm.SnapDecoder()
    for file_name in ("s8_1.iq", "s8_6.iq"):
        iq = fm._read_iq(os.path.join(DATA, file_name))
        st.decode_i16(iq, iq.size // 2, 2, 0, 15360000)
    filled = int(np.count_nonzero(st.row_seq[:st.out_h]))
    assert filled >= 230, filled


@pytest.mark.parametrize("file_name,fmt,lane,fs_auto,lines,rej", CASES)
def test_picture_psnr_against_the_c_oracle(file_name, fmt, lane, fs_auto, lines, rej, c_pgm):
    st, luma = _decode(file_name, fmt, lane, fs_auto)
    rows = np.nonzero(st.row_seq[:st.out_h])[0]
    if len(rows) == 0:
        pytest.skip("no rows written by either decoder: nothing to compare")
    c = _read_pgm(c_pgm[(file_name, lane, fs_auto)])
    p = _psnr(luma[rows], c[rows])
    assert p >= 30.0, (file_name, lane, fs_auto, p)


def test_despike_flag_removes_the_fm_clicks():
    """issue #72: despike=1 runs the AnalG3N 3-tap median despiker ahead of the clamp and removes
    the FM clicks the clamp-only path leaves.  s4_3 (overloaded antenna) carries 26 clicks/1000 with
    the clamp alone; the despiker takes it to 0.  With the flag off (default) the path is unchanged,
    so this also pins the default-off behaviour."""
    iq = fm._read_iq(os.path.join(DATA, "s4_3.iq"))
    n = iq.size // 2
    st_off = fm.SnapDecoder()
    st_off.decode_i16(iq, n, 2, 0, 15360000)
    st_on = fm.SnapDecoder()
    st_on.despike = 1
    st_on.decode_i16(iq, n, 2, 0, 15360000)
    assert st_off.clicks_pm == 26, st_off.clicks_pm
    assert st_on.clicks_pm == 0, st_on.clicks_pm


def test_despike_gate_leaves_clean_recordings_bit_identical():
    """issue #72: the gate must sit above the largest legitimate deviation of the clean
    recordings (0.8195 rad on s8_1, 1.5512 rad on s8_6), so the despiker never touches a
    clean sample: its output is bit-identical to the raw discriminator output."""
    for file_name in ("s8_1.iq", "s8_6.iq"):
        iq = fm._read_iq(os.path.join(DATA, file_name))
        n_in = iq.size // 2
        n = n_in - 1
        dc_i = np.float32(int(iq[0::2][:n_in].sum(dtype=np.int64))) / np.float32(n_in)
        dc_q = np.float32(int(iq[1::2][:n_in].sum(dtype=np.int64))) / np.float32(n_in)
        d = fm._disc_single(iq, 0, 2, dc_i, dc_q, n)
        assert np.array_equal(fm._despike_3tap_median(d, fm.DESPIKE_GATE), d), file_name


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
