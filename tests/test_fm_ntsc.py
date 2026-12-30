# -*- coding: utf-8 -*-
"""fm_ntsc.py must decode the five real recordings like the C oracle cvbs_snap.c.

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
from pathlib import Path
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


@pytest.mark.parametrize("files, message", [
    (["input.iq", "piar"], "invalid format 'piar'"),
    (["input.iq"], "missing format"),
    (["missing.iq", "single"], "cannot read input file"),
    (["input.iq", "single", "second.iq", "bad"], "invalid format 'bad'"),
    (["input.iq", "single", "second.iq"], "missing format"),
])
def test_cli_rejects_invalid_input(tmp_path, monkeypatch, capsys, files, message):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out.pgm"
    with pytest.raises(SystemExit) as exc:
        fm.main([str(out), *files])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert message in captured.err
    assert "Traceback" not in captured.err
    assert not out.exists()


@pytest.mark.parametrize("file_name, fmt", [("s8_1.iq", "single"), ("t_a0c.iq", "pair")])
def test_cli_accepts_valid_input(tmp_path, capsys, file_name, fmt):
    out = tmp_path / "out.pgm"
    assert fm.main([str(out), os.path.join(DATA, file_name), fmt]) == 0
    assert _read_pgm(out).shape == (240, fm.W)
    assert "field rows filled" in capsys.readouterr().out


def test_missing_second_file_fails_before_decoding_first(tmp_path, capsys):
    first = tmp_path / "first.iq"
    first.write_bytes(Path(DATA).joinpath("s8_1.iq").read_bytes())
    out = tmp_path / "out.pgm"
    with pytest.raises(SystemExit) as exc:
        fm.main([str(out), str(first), "single", str(tmp_path / "second.iq"), "single"])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert "cannot read input file" in captured.err
    assert "second.iq" in captured.err
    assert "first.iq" not in captured.out
    assert not out.exists()


def test_odd_byte_recording_is_decoded_like_c(tmp_path, capsys):
    original = Path(DATA).joinpath("s8_1.iq").read_bytes()
    even_path = tmp_path / "even.iq"
    even_path.write_bytes(original[:-2])  # even byte count, last complete sample dropped
    odd_path = tmp_path / "odd.iq"
    odd_path.write_bytes(original[:-2] + b"\x00")  # odd byte count; decoder drops last byte
    out_even = tmp_path / "out_even.pgm"
    out_odd = tmp_path / "out_odd.pgm"
    assert fm.main([str(out_even), str(even_path), "single"]) == 0
    assert fm.main([str(out_odd), str(odd_path), "single"]) == 0
    assert _read_pgm(out_even).shape == (240, fm.W)
    assert _read_pgm(out_odd).shape == (240, fm.W)
    assert np.array_equal(_read_pgm(out_even), _read_pgm(out_odd))
    out = capsys.readouterr().out
    # the summary reports the file's own size, as the C program does
    assert "%s: %d B " % (even_path, len(original) - 2) in out
    assert "%s: %d B " % (odd_path, len(original) - 1) in out
    assert "field rows filled" in out


# --- the CLI reads all recordings first, but holds only what the decoder can use ---
#
# decode_i16 caps the steps it uses at MAX_N, so the CLI keeps 2 * stride * MAX_N bytes of
# each file (its whole tail is still read: the byte count and the readability check cover it).
# These tests pin the bound and that output is unchanged vs. holding the whole file.


def _long_recording(tmp_path, fmt, repeats=3):
    """A recording longer than the held-data cap, repeated content of a real one."""
    src = Path(DATA) / ("s8_1.iq" if fmt == "single" else "t_a0c.iq")
    path = tmp_path / ("long_%s.iq" % fmt)
    path.write_bytes(src.read_bytes() * repeats)
    stride = 4 if fmt == "pair" else 2
    assert path.stat().st_size > 2 * stride * fm.MAX_N
    return path


def _held_spy(monkeypatch):
    """Spy on fm._read_recording; returns the list of (held bytes, file nbytes) per call."""
    held = []
    orig = fm._read_recording

    def spy(p, keep=None):
        iq, nb = orig(p, keep=keep)
        held.append((iq.size * 2, nb))
        return iq, nb

    monkeypatch.setattr(fm, "_read_recording", spy)
    return held


def _reference_decode(path, fmt, lane_arg):
    """Decode holding the whole file, the issue-#325 change's way of reading: the reference
    the bounded read must reproduce exactly (numbers and picture)."""
    stride = 4 if fmt == "pair" else 2
    iq, nb = fm._read_recording(str(path))  # no keep cap: the whole file is held
    steps = nb // (2 * stride)
    lane = {"0": 0, "1": 1, "mrc": fm.LANE_MRC, "div": fm.LANE_DIV}[lane_arg]
    st = fm.SnapDecoder()
    st.decode_i16(iq, steps, stride, lane if stride == 4 else 0, 15360000)
    return fm._summary_line(str(path), nb, steps, stride, st), st.luma[:st.out_h]


@pytest.mark.parametrize("fmt", ["single", "pair"])
def test_cli_holds_only_what_the_decoder_can_use(tmp_path, capsys, monkeypatch, fmt):
    path = _long_recording(tmp_path, fmt)
    held = _held_spy(monkeypatch)
    out = tmp_path / "out.pgm"
    assert fm.main([str(out), str(path), fmt]) == 0
    stride = 4 if fmt == "pair" else 2
    [(held_bytes, nb)] = held
    assert held_bytes == 2 * stride * fm.MAX_N  # exactly the decoder's usable head, no more
    assert held_bytes < nb == path.stat().st_size
    # the summary still describes the whole file
    text = capsys.readouterr().out
    assert "%s: %d B steps=%d" % (path, nb, nb // (2 * stride)) in text


@pytest.mark.parametrize("fmt,lane", [
    ("single", "0"),
    ("pair", "0"),
    ("pair", "1"),
    ("pair", "mrc"),
    ("pair", "div"),
])
def test_long_recording_decodes_like_the_whole_file_read(tmp_path, capsys, fmt, lane):
    path = _long_recording(tmp_path, fmt)
    summary_ref, luma_ref = _reference_decode(path, fmt, lane)
    out = tmp_path / "out.pgm"
    assert fm.main([str(out), str(path), fmt, "--lane", lane]) == 0
    assert summary_ref in capsys.readouterr().out
    assert np.array_equal(_read_pgm(out), luma_ref)


@pytest.mark.parametrize("fmt", ["single", "pair"])
def test_recording_exactly_at_the_cap_decodes_the_same(tmp_path, capsys, fmt):
    stride = 4 if fmt == "pair" else 2
    cap = 2 * stride * fm.MAX_N
    src = Path(DATA) / ("s8_1.iq" if fmt == "single" else "t_a0c.iq")
    raw = src.read_bytes()
    path = tmp_path / ("at_cap_%s.iq" % fmt)
    path.write_bytes((raw * (cap // len(raw) + 1))[:cap])
    summary_ref, luma_ref = _reference_decode(path, fmt, "0")
    out = tmp_path / "out.pgm"
    assert fm.main([str(out), str(path), fmt]) == 0
    assert summary_ref in capsys.readouterr().out
    assert np.array_equal(_read_pgm(out), luma_ref)


def test_read_iq_keeps_returning_the_whole_file(tmp_path):
    # the gallery and the other callers of _read_iq must still get every sample
    path = _long_recording(tmp_path, "single")
    assert fm._read_iq(str(path)).size * 2 == path.stat().st_size


# Both ends of the pipe run in child processes. open() on a pipe blocks until the other end is opened, which no thread
# join can bound: here the reader has a deadline and the writer is always killed, if still running, and reaped.
_FIFO_TIMEOUT = 60
_FIFO_WRITER = """
import shutil, sys
with open(sys.argv[2], "wb") as out, open(sys.argv[1], "rb") as src:
    shutil.copyfileobj(src, out)
"""
_FIFO_READER = """
import importlib.util, sys
spec = importlib.util.spec_from_file_location("fm_ntsc", sys.argv[1])
fm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fm)
read = fm._read_recording
def spy(path, keep=None):
    iq, nb = read(path, keep=keep)
    print("held=%d nb=%d" % (iq.nbytes, nb), file=sys.stderr)
    return iq, nb
fm._read_recording = spy
sys.exit(fm.main(sys.argv[2:]))
"""


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a posix fifo")
def test_fifo_longer_than_the_cap_is_bounded_and_counted(tmp_path):
    payload = Path(DATA).joinpath("s8_1.iq").read_bytes() * 2
    assert len(payload) > 2 * 2 * fm.MAX_N
    source = tmp_path / "long.iq"
    source.write_bytes(payload)
    fifo = tmp_path / "pipe.iq"
    os.mkfifo(fifo)
    out = tmp_path / "out.pgm"

    writer = subprocess.Popen([sys.executable, "-c", _FIFO_WRITER, str(source), str(fifo)], stderr=subprocess.PIPE)
    try:
        # run() kills and reaps the reader itself if the deadline passes
        reader = subprocess.run(
            [sys.executable, "-c", _FIFO_READER, fm.__file__, str(out), str(fifo), "single"],
            capture_output=True, text=True, timeout=_FIFO_TIMEOUT)
        assert reader.returncode == 0, reader.stderr
        assert writer.wait(timeout=_FIFO_TIMEOUT) == 0, writer.stderr.read()
    finally:
        if writer.poll() is None:
            writer.kill()
            writer.wait(timeout=_FIFO_TIMEOUT)
        writer.stderr.close()

    assert "held=%d nb=%d" % (2 * 2 * fm.MAX_N, len(payload)) in reader.stderr
    assert "%s: %d B " % (fifo, len(payload)) in reader.stdout


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
