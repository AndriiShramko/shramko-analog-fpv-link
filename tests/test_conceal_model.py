# -*- coding: utf-8 -*-
"""Gaps at the edge of the picture in docs/reports/47-conceal/conceal_model.py (#372).

fill_interp blends the good rows above and below a gap. At the top of the picture there is no row above: the last
row was taken by mistake and the values ran far outside 0 to 255. At the bottom it ended in an IndexError.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

MODEL = Path(__file__).resolve().parents[1] / "docs" / "reports" / "47-conceal" / "conceal_model.py"


@pytest.fixture(scope="module")
def model():
    spec = importlib.util.spec_from_file_location("conceal_model", MODEL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fill(model, *gaps):
    """Row r of the picture is all r. The missing rows hold -1000, so a value taken from one of them shows."""
    truth = np.repeat(np.arange(model.FIELD_H, dtype=float)[:, None], 4, axis=1)
    missing = np.zeros(model.FIELD_H, bool)
    for first, last in gaps:
        missing[first:last + 1] = True
    field = truth.copy()
    field[missing] = -1000.0
    filled = model.fill_interp(field, missing)
    assert np.array_equal(filled[~missing], truth[~missing])          # good rows are never changed
    return filled, truth


def test_gap_at_the_top_repeats_the_first_good_row(model):
    filled, _ = _fill(model, (0, 19))
    assert (filled[:20] == 20.0).all()


def test_gap_at_the_bottom_repeats_the_last_good_row(model):
    last = model.FIELD_H - 1
    filled, _ = _fill(model, (last - 19, last))
    assert (filled[last - 19:] == last - 20).all()


def test_gap_in_the_middle_is_still_a_blend(model):
    filled, truth = _fill(model, (100, 119))
    assert np.allclose(filled, truth)                                 # a straight ramp comes back as it was


def test_gaps_at_both_edges_and_in_the_middle(model):
    last = model.FIELD_H - 1
    filled, truth = _fill(model, (0, 9), (100, 119), (last - 9, last))
    assert (filled[:10] == 10.0).all()
    assert np.allclose(filled[100:120], truth[100:120])
    assert (filled[last - 9:] == last - 10).all()


def test_one_good_row_is_repeated_everywhere(model):
    filled, _ = _fill(model, (0, 49), (51, model.FIELD_H - 1))
    assert (filled == 50.0).all()


@pytest.mark.parametrize("fields", ["0", "-1"])
def test_fields_below_one_is_refused_before_anything_is_written(tmp_path, fields):
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", str(MODEL), "--out", str(out), "--fields", fields],
                       capture_output=True, text=True)
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1 and "--fields" in r.stderr
    assert not out.exists()
