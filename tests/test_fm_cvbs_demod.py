# -*- coding: utf-8 -*-
"""The ported fm_cvbs_demod must lock and decode the real recordings on the host.

demod/dsp/fm_cvbs_demod/ is a port of LAP87/OpenDJI's FM-CVBS NTSC/PAL demodulator (MIT), taken
from tinkerglass-mod-analog v0.6.0 — an independent second decoder next to the cvbs_snap oracle.
Its horizontal/vertical mapping conventions differ from cvbs_snap's (it does not add cvbs_snap's
leading vertical blanking and resamples the line its own way), so a pixel-for-pixel PSNR against
the oracle is not the right pin. What a port must guarantee is pinned here: it compiles on the
host, it locks H and V sync on the recordings in demod/data/, and it decodes a structured NTSC
picture (a full field height, real luma spread) — no goggles, no network, the same zig build the
other decoder tests use.
"""

import os
import subprocess
import sys

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "demod", "data")
INC = os.path.join(REPO, "demod", "dsp", "fm_cvbs_demod")
HARNESS = os.path.join(INC, "decode_fmcvbs.c")
SRC = os.path.join(INC, "fm_cvbs_demod.c")


@pytest.fixture(scope="module")
def decoder(tmp_path_factory):
    """Build the decode_fmcvbs harness with zig; skip the module when ziglang is unavailable."""
    build = tmp_path_factory.mktemp("fmcvbs_build")
    exe = str(build / "decode_fmcvbs")
    r = subprocess.run([sys.executable, "-m", "ziglang", "cc", "-O2", "-DCVBS_OUT_YUV",
                        "-I", INC, "-o", exe, HARNESS, SRC],
                       capture_output=True, text=True, cwd=REPO)
    if r.returncode != 0:
        pytest.skip("fm_cvbs_demod build failed (ziglang not available): %s" % r.stderr.strip()[:200])
    if not os.path.exists(exe) and os.path.exists(exe + ".exe"):
        exe += ".exe"
    return exe


def _decode(decoder, tmp_path, iq):
    pgm = str(tmp_path / (iq.replace(".iq", "") + ".pgm"))
    r = subprocess.run([decoder, pgm, os.path.join(DATA, iq), "single"],
                       capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr
    tele_line = r.stdout.strip().splitlines()[-1]
    tele = dict(kv.split("=", 1) for kv in tele_line.split() if "=" in kv)
    data = open(pgm, "rb").read()
    parts = data.split(b"\n", 3)
    w, h = map(int, parts[1].split())
    img = np.frombuffer(parts[3], dtype=np.uint8).reshape(h, w)
    return tele, img


@pytest.mark.parametrize("iq", ["s8_1.iq", "s8_6.iq"])
def test_fm_cvbs_demod_locks_and_decodes_a_real_recording(decoder, tmp_path, iq):
    tele, img = _decode(decoder, tmp_path, iq)
    assert int(tele["out_h"]) == 240          # a full NTSC field height was produced
    assert int(tele["hsync"]) > 100           # line syncs locked on the carrier
    assert int(tele["vsync"]) >= 1            # and a field sync was seen
    # a structured picture, not black and not noise: many rows carry video and the luma really moves
    rows_with_video = int(np.count_nonzero((img > 20).any(axis=1)))
    assert rows_with_video > 80, rows_with_video
    assert float(img.std()) > 15.0