# -*- coding: utf-8 -*-
"""Tests for demod/tools/gallery.py (issue #51)."""

import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import sys

import pytest


REPO = Path(__file__).resolve().parents[1]
GALLERY_PY = REPO / "demod" / "tools" / "gallery.py"
DATA_DIR = REPO / "demod" / "data"

spec = importlib.util.spec_from_file_location("gallery", str(GALLERY_PY))
gallery = importlib.util.module_from_spec(spec)
sys.modules["gallery"] = gallery
spec.loader.exec_module(gallery)


# Expected (file, lane, lines_written, lines_rejected) from demod/data/README.md.
EXPECTED_TABLE = [
    ("s8_1.iq", "single", 156, 0),
    ("s8_6.iq", "single", 149, 0),
    ("s4_3.iq", "single", 0, 0),
    ("t_a0c.iq", "0", 0, 98),
    ("t_a0c.iq", "1", 101, 26),
    ("t_a0c.iq", "mrc", 142, 1),
    ("t_a0c.iq", "div", 142, 1),
    ("b5_0c.iq", "0", 0, 0),
    ("b5_0c.iq", "1", 62, 0),
    ("b5_0c.iq", "mrc", 23, 1),
    ("b5_0c.iq", "div", 62, 0),
]


def _read_png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"not a PNG: {path}"
    assert data[12:16] == b"IHDR", f"missing IHDR: {path}"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


@pytest.fixture(scope="module")
def generated_gallery(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("gallery_out")
    entries = gallery.build_gallery(DATA_DIR, out_dir)
    return out_dir, entries


def test_png_files_exist_and_are_4_by_3(generated_gallery):
    out_dir, entries = generated_gallery
    assert len(entries) == 12  # 11 individual table entries + combined s8_1+s8_6
    for entry in entries:
        png_path = out_dir / entry.png
        assert png_path.is_file(), f"missing PNG: {png_path}"
        w, h = _read_png_dimensions(png_path)
        assert (w, h) == (640, 480), (entry.png, w, h)
        assert (entry.width, entry.height) == (640, 480)


def test_line_counts_match_demod_data_readme(generated_gallery):
    _, entries = generated_gallery
    by_key = {(tuple(e.files), e.lane): e for e in entries}
    for fname, lane, expected_lines, expected_rej in EXPECTED_TABLE:
        entry = by_key[(([fname][0],), lane)]
        assert entry.lines_written == expected_lines, (fname, lane, entry.lines_written)
        assert entry.lines_rejected == expected_rej, (fname, lane, entry.lines_rejected)

    combined = by_key[(("s8_1.iq", "s8_6.iq"), "single")]
    assert combined.rows_filled == 240


def test_index_html_lists_all_pictures_and_metrics(generated_gallery):
    out_dir, entries = generated_gallery
    html_path = out_dir / "index.html"
    assert html_path.is_file()
    html_text = html_path.read_text(encoding="utf-8")
    for entry in entries:
        assert entry.png in html_text
        assert f"{entry.lines_written} written" in html_text
        assert f"{entry.clicks_pm}/1000" in html_text
        assert f"{entry.sample_rate_hz:,} Hz" in html_text


def test_empty_recording_is_skipped_with_one_line(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    (data / "empty.iq").write_bytes(b"")
    (data / "s8_1.iq").write_bytes((DATA_DIR / "s8_1.iq").read_bytes())
    entries = gallery.build_gallery(data, tmp_path / "out")
    assert entries
    assert all("empty.iq" not in entry.files for entry in entries)
    err = capsys.readouterr().err
    assert err.strip().splitlines() == ["Skipping empty recording: empty.iq"]


def test_no_recordings_is_one_line_and_exit_2(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    out = tmp_path / "out"
    assert gallery.main([str(out), "--data-dir", str(data)]) == 2
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1
    assert "No .iq files found" in err
    (data / "empty.iq").write_bytes(b"")
    assert gallery.main([str(out), "--data-dir", str(data)]) == 2
    err = capsys.readouterr().err
    assert "Skipping empty recording: empty.iq" in err
    assert "No non-empty .iq files found" in err


def test_cli_runs_and_refuses_in_repo_path_by_default(tmp_path):
    res = subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(GALLERY_PY), str(tmp_path)],
        capture_output=True,
        text=True,
        cwd=str(REPO),
    )
    assert res.returncode == 0, res.stderr
    assert (tmp_path / "index.html").is_file()

    in_repo = REPO / "_should_not_exist_gallery"
    bad = subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(GALLERY_PY), str(in_repo)],
        capture_output=True,
        text=True,
        cwd=str(REPO),
    )
    assert bad.returncode != 0
    assert not in_repo.exists()


def test_stdlib_png_fallback_writes_valid_640x480_png(tmp_path):
    import numpy as np
    arr = np.zeros((240, 640), dtype=np.uint8)
    orig_image = gallery.Image
    try:
        gallery.Image = None
        out_png = tmp_path / "fallback.png"
        w, h = gallery.save_png_4x3(out_png, arr)
    finally:
        gallery.Image = orig_image
    assert (w, h) == (640, 480)
    assert _read_png_dimensions(out_png) == (640, 480)


def test_odd_byte_recording_does_not_crash_gallery(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "s8_1.iq").write_bytes((DATA_DIR / "s8_1.iq").read_bytes() + b"\x00")
    entries = gallery.build_gallery(data, tmp_path / "out")
    assert entries
    assert any("s8_1" in e.id for e in entries)
    assert all(e.lines_written == 156 for e in entries)
