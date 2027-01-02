# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unit tests for aerorush_demod.py — run on the recorded I/Q in demod/data (no hardware)."""
import os
import subprocess
import sys

import numpy as np
import pytest

# aerorush_demod lives alongside this test or in demod/; make it importable when tests run from the repo root (tests/).
_HERE = os.path.dirname(os.path.abspath(__file__))
for _cand in (os.path.join(_HERE, "..", "demod"), os.path.join(_HERE, "demod"), _HERE):
    if os.path.exists(os.path.join(_cand, "aerorush_demod.py")):
        sys.path.insert(0, os.path.abspath(_cand))
        break

import aerorush_demod as fm_ntsc


def _find_iq(name="s8_1.iq"):
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (here, os.path.dirname(here), os.path.dirname(os.path.dirname(here))):
        p = os.path.join(base, "demod", "data", name)
        if os.path.exists(p):
            return p
        p = os.path.join(base, "data", name)
        if os.path.exists(p):
            return p
    pytest.skip("recorded I/Q not found")


def test_fm_demodulate_shape_and_range():
    iq = fm_ntsc.read_iq_single(_find_iq())
    cfg = fm_ntsc.DemodConfig(sample_rate=15_360_000.0)
    cvbs = fm_ntsc.fm_demodulate(iq, cfg)
    assert cvbs.size == iq.size - 1
    assert np.isfinite(cvbs).all()


def test_recover_sync_line_count():
    iq = fm_ntsc.read_iq_single(_find_iq())
    cfg = fm_ntsc.DemodConfig(sample_rate=15_360_000.0)
    cvbs = fm_ntsc.fm_demodulate(iq, cfg)
    sync = fm_ntsc.recover_sync(cvbs, cfg)
    # one snapshot of s8_1.iq is ~172 lines at 976 samples/line
    assert 150 <= len(sync["line_starts"]) <= 185
    assert 970 <= sync["spl"] <= 982


def test_decode_fields_produces_a_readable_field():
    iq = fm_ntsc.read_iq_single(_find_iq())
    cfg = fm_ntsc.DemodConfig(sample_rate=15_360_000.0)
    field = next(fm_ntsc.demodulate(iter([iq]), cfg))
    assert field.luma.ndim == 2
    rows, cols = field.luma.shape
    assert cols == cfg.out_width
    assert 140 <= rows <= 185
    assert 0.0 <= field.luma.min() and field.luma.max() <= 1.0
    # a real picture has structure: meaningful spread and row-to-row variation
    assert field.luma.std() > 0.08
    assert field.meta["color"] is False


def test_read_iq_pair_two_lanes():
    p = _find_iq("t_a0c.iq")
    a, b = fm_ntsc.read_iq_pair(p)
    assert a.size == b.size and a.size > 10000
    assert np.iscomplexobj(a) and np.iscomplexobj(b)


def test_diversity_selection_recovers_content():
    a, b = fm_ntsc.read_iq_pair(_find_iq("t_a0c.iq"))
    cfg = fm_ntsc.DemodConfig(sample_rate=15_360_000.0)
    f = fm_ntsc.demodulate_diversity(a, b, cfg)
    assert f is not None
    assert f.meta["diversity"]["picked"] in (0, 1)
    # the picked lane must have at least as many good lines as the other
    d = f.meta["diversity"]
    assert max(d["lane0_coh"], d["lane1_coh"]) == (d["lane0_coh"] if d["picked"] == 0 else d["lane1_coh"])
    assert f.luma.std() > 0.05


def test_detect_sample_rate():
    r, lag = fm_ntsc.detect_sample_rate(fm_ntsc.read_iq_single(_find_iq("s8_1.iq")))
    assert abs(r - 15_360_000.0) < 1.0
    a, b = fm_ntsc.read_iq_pair(_find_iq("b5_0c.iq"))
    r2, _ = fm_ntsc.detect_sample_rate(b)
    assert abs(r2 - 30_720_000.0) < 1.0


def test_auto_rate_demodulate():
    iq = fm_ntsc.read_iq_single(_find_iq("s8_1.iq"))
    f = next(fm_ntsc.demodulate(iter([iq]), fm_ntsc.DemodConfig(sample_rate=0)))
    assert abs(f.meta["sample_rate"] - 15_360_000.0) < 1.0
    assert f.meta["good"] > 140


def test_synth_roundtrip_recovers_image():
    H, W = 240, 320
    img = np.linspace(0, 1, W, dtype=np.float32)[None, :].repeat(H, 0).copy()
    img[40:90, 220:300] = 0.9
    img[150:200, 30:120] = 0.2
    cfg = fm_ntsc.DemodConfig(sample_rate=15_360_000.0)
    iq = fm_ntsc.synth_ntsc_fm(img, cfg, deviation_hz=3e6)
    f = next(fm_ntsc.demodulate(iter([iq]), fm_ntsc.DemodConfig(sample_rate=0)))
    assert f.meta["good"] > 200 and abs(f.meta["sample_rate"] - 15_360_000.0) < 1.0
    dec = f.luma
    tr = img[np.linspace(0, H - 1, dec.shape[0]).astype(int)]
    ci = np.arange(W)
    tr = np.stack([np.interp(np.linspace(0, W - 1, dec.shape[1]), ci, r) for r in tr])
    a = dec - dec.mean(); b = tr - tr.mean()
    corr = float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9))
    assert corr > 0.85


def _color_bars(H=240, W=320):
    bars = [(192,192,192),(192,192,0),(0,192,192),(0,192,0),(192,0,192),(192,0,0),(0,0,192)]
    rgb = np.zeros((H, W, 3), np.float32)
    for i, (r, g, b) in enumerate(bars):
        rgb[:, i*W//7:(i+1)*W//7] = np.array([r, g, b], np.float32) / 255
    return rgb


def test_color_synth_roundtrip():
    rgb = _color_bars()
    iq = fm_ntsc.synth_ntsc_fm_color(rgb, fm_ntsc.DemodConfig(sample_rate=15_360_000.0))
    f = fm_ntsc.demodulate_color(iq, fm_ntsc.DemodConfig(sample_rate=0))
    assert f is not None and f.meta["color"] and f.meta["burst_coherence"] > 0.8
    Hd, Wd = f.chroma.shape[:2]
    ri = np.linspace(0, rgb.shape[0]-1, Hd).astype(int)
    tr = rgb[ri]
    ci = np.linspace(0, rgb.shape[1]-1, Wd)
    tr = np.stack([[np.interp(ci, np.arange(rgb.shape[1]), tr[r, :, ch]) for ch in range(3)] for r in range(Hd)])
    tr = np.transpose(tr, (0, 2, 1))
    for ch in range(3):
        a = f.chroma[..., ch] - f.chroma[..., ch].mean(); b = tr[..., ch] - tr[..., ch].mean()
        corr = float((a*b).sum() / (np.sqrt((a*a).sum()*(b*b).sum())+1e-9))
        assert corr > 0.8, f"channel {ch} corr {corr}"


def test_monochrome_has_low_burst_coherence():
    img = np.linspace(0, 1, 320, dtype=np.float32)[None, :].repeat(240, 0).copy()
    iq = fm_ntsc.synth_ntsc_fm(img, fm_ntsc.DemodConfig(sample_rate=15_360_000.0))
    f = fm_ntsc.demodulate_color(iq, fm_ntsc.DemodConfig(sample_rate=0))
    assert f.meta["burst_coherence"] < 0.2


def test_perline_diversity_beats_field_select_on_split_fade():
    W = 320
    img = np.linspace(0, 1, W, dtype=np.float32)[None, :].repeat(240, 0).copy()
    img[40:90, 220:300] = 0.9
    cfg = fm_ntsc.DemodConfig(sample_rate=15_360_000.0)
    base = fm_ntsc.synth_ntsc_fm(img, cfg)
    rng = np.random.default_rng(0); half = base.size // 2
    def corrupt(lo, hi):
        x = base.copy()
        x[lo:hi] += (1.2*(rng.standard_normal(hi-lo)+1j*rng.standard_normal(hi-lo))).astype(np.complex64)
        return x
    A = corrupt(half, base.size); B = corrupt(0, half)   # A fades bottom, B fades top
    def score(f):
        d = f.luma
        ri = np.linspace(0, 239, d.shape[0]).astype(int); tr = img[ri]
        ci = np.linspace(0, W-1, d.shape[1])
        tr = np.stack([np.interp(ci, np.arange(W), r) for r in tr])
        a = d - d.mean(); b = tr - tr.mean()
        return float((a*b).sum()/(np.sqrt((a*a).sum()*(b*b).sum())+1e-9))
    sel = fm_ntsc.demodulate_diversity(A, B, fm_ntsc.DemodConfig(sample_rate=0))
    pl = fm_ntsc.demodulate_diversity_perline(A, B, fm_ntsc.DemodConfig(sample_rate=0))
    assert pl is not None and pl.meta["diversity"]["mode"] == "per-line"
    assert pl.meta["diversity"]["from_lane0"] > 0 and pl.meta["diversity"]["from_lane1"] > 0
    assert score(pl) >= score(sel) - 0.02   # per-line recovers at least as much as whole-field selection


def test_recording_cut_inside_a_sample_loses_only_that_sample(tmp_path):
    for name, read, step in (("s8_1.iq", fm_ntsc.read_iq_single, 4),
                             ("t_a0c.iq", lambda p: fm_ntsc.read_iq_pair(p)[1], 8)):
        with open(_find_iq(name), "rb") as fh:
            data = fh.read(20_000 * step)
        whole = tmp_path / ("whole_" + name)
        whole.write_bytes(data[:-step])
        for missing in range(1, step):
            cut = tmp_path / ("cut_" + name)
            cut.write_bytes(data[:-missing])
            assert np.array_equal(read(str(cut)), read(str(whole))), (name, missing)


def test_program_says_in_one_line_what_is_wrong_with_the_file(tmp_path):
    empty = tmp_path / "empty.iq"
    empty.write_bytes(b"")
    few = tmp_path / "few.iq"
    few.write_bytes(b"\x01\x00" * 6)
    for path in (empty, few, tmp_path / "none.iq", tmp_path):
        for extra in ([], ["--pair"]):
            r = subprocess.run([sys.executable, "-X", "utf8", fm_ntsc.__file__, str(path),
                                str(tmp_path / "out.pgm")] + extra,
                               capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 1 and r.stdout == ""
            assert len(r.stderr.splitlines()) == 1 and path.name in r.stderr, r.stderr
    assert not (tmp_path / "out.pgm").exists()


def test_perline_finds_the_rate_when_one_antenna_is_dead():
    # lane 0 of b5_0c.iq is overloaded; on its own it looks like 7.68 MS/s, the recording is 30.72
    a, b = fm_ntsc.read_iq_pair(_find_iq("b5_0c.iq"))
    given = fm_ntsc.demodulate_diversity_perline(a, b, fm_ntsc.DemodConfig(sample_rate=30_720_000.0))
    found = fm_ntsc.demodulate_diversity_perline(a, b, fm_ntsc.DemodConfig(sample_rate=0))
    assert found.meta["sample_rate"] == 30_720_000.0 and found.meta["usable"]
    assert np.array_equal(found.luma, given.luma)


def test_program_refuses_a_rate_that_is_not_in_hz(tmp_path):
    for rate in ("15.36", "15360", "-1", "nan"):
        r = subprocess.run([sys.executable, "-X", "utf8", fm_ntsc.__file__, _find_iq(), str(tmp_path / "out.pgm"),
                            "--rate", rate], capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 1 and r.stdout == ""
        assert len(r.stderr.splitlines()) == 1 and "Hz" in r.stderr, r.stderr
    assert not (tmp_path / "out.pgm").exists()
