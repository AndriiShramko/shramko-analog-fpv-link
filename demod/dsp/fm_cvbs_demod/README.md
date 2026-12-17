# fm_cvbs_demod — a second, independent FM-CVBS NTSC/PAL demodulator

A port of LAP87/OpenDJI's `sdr/fm_cvbs_demod.c` (MIT, Copyright (c) 2026 LAP87 and contributors),
taken from [tinkerglass-mod-analog](https://github.com/tinkerglass-org/tinkerglass-mod-analog) v0.6.0
(`view/fm_cvbs_demod.c`, `view/fm_cvbs_demod.h`). It is a complete analog-FPV receiver core in one
self-contained C file: Sparrow2 I/Q in, a decoded NTSC or PAL field out, no device dependency.

```
I/Q int16 ──► FM discriminator (atan2, hard limiter, multipath-proof)
          ──► sync separator (adaptive sync-tip / peak-white, ±500 kHz LO offset, flywheel,
          │            NTSC/PAL auto-detect)
          ──► per line: luma FIR (low-pass + subcarrier notch), chroma band-pass + quadrature
          │            demod locked to the burst (colour killer, PAL V-switch)
          ──► resample to 640 px ──► out_y / out_c (Rec.709 video range) or ARGB8888 fb
```

## Why it lives here

The repo already re-implements *ideas* from this file — `demod/dsp/chroma/chroma.py`
(`phase_ref_robust`, `acc_gain`) and `demod/cvbs_snap/tools/despiker_trial.py` credit AnalG3N v9.2.0
`sdr/fm_cvbs_demod.c` (see `THIRD_PARTY.md`). This port brings the actual file in as a **second,
independent decoder** next to the `cvbs_snap` oracle: a cross-check for the demodulation path, and a
reference for techniques `cvbs_snap` does not have (the amplitude-independent discriminator, the
±500 kHz LO-offset tolerance, the automatic NTSC/PAL detect and colour killer).

It is **not** a drop-in replacement for `cvbs_snap`, and the two do not produce pixel-identical
pictures: this demodulator resamples the line and places the field with its own conventions (it does
not add `cvbs_snap`'s leading vertical blanking, and its 640-px mapping differs), so on the same
recording the picture is framed differently. That is expected of an independent implementation; the
test pins what a port must guarantee, not a PSNR against the oracle.

## Build and test (host only, no goggles, no network)

`decode_fmcvbs.c` is a small harness: it feeds a recorded `.iq` from `../../data/` and dumps the
decoded luma as a PGM plus the lock telemetry. `tests/test_fm_cvbs_demod.py` builds it with zig and
asserts it locks H/V sync and decodes a structured NTSC field on `s8_1.iq` / `s8_6.iq`:

```sh
python -m ziglang cc -O2 -DCVBS_OUT_YUV -I demod/dsp/fm_cvbs_demod \
    -o decode_fmcvbs demod/dsp/fm_cvbs_demod/decode_fmcvbs.c demod/dsp/fm_cvbs_demod/fm_cvbs_demod.c
./decode_fmcvbs out.pgm ../../data/s8_1.iq single
# out_h=240 hsync=161 vsync=1 frames=1 fields=1 color_locked=0 snr_db=0.00
```

The API is in `fm_cvbs_demod.h`: `fm_cvbs_init()` then `fm_cvbs_process_i16()` /
`fm_cvbs_process_i16_strided()` (the strided entry takes the 8-byte Sparrow2 antenna pairs directly).
On a non-AArch64 host the scalar path is used (`-DCVBS_NO_NEON` forces it on AArch64 too); the NEON
path has the same arithmetic.

## Licence

MIT, Copyright (c) 2026 LAP87 and contributors (OpenDJI `sdr/`) — both files are carried unchanged,
their original SPDX + copyright header intact. Pinned in `THIRD_PARTY.md`. Our additions
(`decode_fmcvbs.c`, this README, the test) are AGPL-3.0-or-later.