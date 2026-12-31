# -*- coding: utf-8 -*-
"""Tests for the gallery output cases of issue #359:
- a recording that yields no picture is called out in its card,
- when the given output name is already a file, the tool says so in one line and exits 2.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GALLERY_PY = REPO / "demod" / "tools" / "gallery.py"
DATA_DIR = REPO / "demod" / "data"
NO_PICTURE_LINE = "No picture: the decoder found no usable line in this recording."

spec = importlib.util.spec_from_file_location("gallery", str(GALLERY_PY))
gallery = importlib.util.module_from_spec(spec)
sys.modules["gallery"] = gallery
spec.loader.exec_module(gallery)


def _make_data_dir(tmp_path):
    """One good recording from demod/data, plus one far too short to decode."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "s8_1.iq").write_bytes((DATA_DIR / "s8_1.iq").read_bytes())
    (data / "short.iq").write_bytes(b"\x00" * 4000)
    return data


def test_only_the_recording_without_a_picture_gets_the_no_picture_line(tmp_path):
    data = _make_data_dir(tmp_path)
    entries = gallery.build_gallery(data, tmp_path / "out")

    by_id = {e.id: e for e in entries}
    assert by_id["s8_1"].rows_filled > 0
    assert by_id["short"].rows_filled == 0

    html_text = (tmp_path / "out" / "index.html").read_text(encoding="utf-8")
    cards = html_text.split('<article class="card">')

    short_card = next(c for c in cards if "<h2>short</h2>" in c)
    good_card = next(c for c in cards if "<h2>s8_1</h2>" in c)
    assert NO_PICTURE_LINE in short_card
    assert NO_PICTURE_LINE not in good_card
    assert html_text.count(NO_PICTURE_LINE) == 1


def test_output_name_that_is_a_file_is_one_stderr_line_and_exit_2(tmp_path, capsys):
    out_file = tmp_path / "already_a_file.txt"
    out_file.write_text("keep me", encoding="utf-8")

    assert gallery.main([str(out_file), "--data-dir", str(_make_data_dir(tmp_path))]) == 2

    err_lines = capsys.readouterr().err.strip().splitlines()
    assert len(err_lines) == 1
    assert "output path is a file" in err_lines[0]
    assert out_file.read_text(encoding="utf-8") == "keep me"
    assert list(tmp_path.glob("out*")) == []
