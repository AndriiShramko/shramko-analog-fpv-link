# Live colour on Goggles 3 (candidate c1)

Colour for the live picture: the NTSC colour stage of [AnalG3N](https://codeberg.org/yi5/AnalG3N) v9.1
(GPL-3.0-or-later) ported into our live decoder, a UV area in the rows shared memory, and the writer filling the
NV12 colour plane. Everything sits behind one switch, `colour=1` (stream) / `--colour 1` (replay). Without it the
daemon and the writer do exactly what release v0.3.1 does.

![Colour bars on Goggles 3](colour_goggles_2026-12-12.png)

## Status, 12 December 2026

- **The colour is right on the goggles.** I replayed 75 % NTSC colour bars through the daemon and writer on my
  Goggles 3, with no drone. The compositor writeback (plane 7, what the panel really shows) has every bar in the right
  hue and place. The chroma edges sit within 4 px of the luma edges.
- **It is not ready for flight: the A55 is the limit.** AnalG3N also turns colour off below 10 MS/s, because the
  subcarrier needs the 15.36 MS/s stream, not the 7.68 MS/s (D2) one that v0.3 flies on. At 15.36 MS/s our decoder
  alone uses 57-62 % of one A55 core. Colour adds 16-20 ns per sample, which brings it to about 88 %. The daemon then
  drops records: 26.6 % on the bars, against 0.6 % without colour. The next step is moving the chroma onto a second
  core, or NEON (see the linked issue).
- A drone test needs that fix first, and a live stream without D2.

## What was ported, and what I changed

From AnalG3N v9.1 `sdr/fm_cvbs_demod.c` (commit `2365b05`):
- the burst PLL on every line with crystal-drift tracking;
- the hysteresis colour killer, gated on burst amplitude and burst coherence;
- ACC;
- comb luma rejection and synchronous demodulation against the drift-corrected subcarrier;
- the 7-tap I/Q boxcar;
- BT.601 conversion.

NTSC only. Their notice stands above every ported block in `source/daemon_c1/stream/cvbs_stream.c`. I did not take
v9.2.0's 280-line segment lock.

My two changes, both measured on standard bars:
- **ACC floor** 0.85 -> 0.25 (`CVS_ACC_MIN`). Our burst level sits above AnalG3N's nominal, so with their floor the
  saturation followed the VTX deviation instead of the colour-to-burst ratio.
- **Gain** `CVS_UV_GAIN` 1.285. With it, 75 % bars with a 20 IRE burst decode at BT.601 nominal.

| Part | File (diff against `release/v0.3.1/source/`) |
|---|---|
| Colour stage, `cvbs_stream_colour`, per-row `uv[640]` (Cb,Cr pairs) | `daemon_c1/stream/cvbs_stream.c`, `cvbs_stream_impl.h` |
| Shared memory: `SDR_ROWS_EXT_UV 0x2`, `uv[288][640]` after the existing extension | `daemon_c1/stream/sdr_rows_shm.h`, `writer/stream/sdr_rows_shm.h` |
| Daemon: `colour=1` / `--colour 1`; status keys `colour` and `colour_rows` | `daemon_c1/s2_sdr_daemon.c`, `daemon_c1/stream/daemon_stream.h` |
| Writer: the NV12 UV plane from the extension; grey on an old shm | `writer/stream/plane/plane_core.h`, `sdr_plane_out.c` |

## Checks

**On the PC:**

| Check | Result |
|---|---|
| 75 % bars (`tools/gen_bars_ph --full --cbars`, `tools/bars_check.py`) | median hue error 0.5 deg, saturation 1.00; grey ramp stays grey (max 3 codes) |
| Recorded s8_1 / s8_6 against `demod/dsp/chroma/chroma.py` (`tools/compare_chroma.py`) | hue +0.3 / -0.3 deg |
| Switch off | output identical to v0.3.1 on four drone captures; the decoder suite passes 53 of 53 |
| Writer | `test_plane_host` passes; `tools/uv_frame_check.c` builds an aligned NV12 frame from a shm pulled off the goggles |

On the s8 recordings chroma.py gives 3.7x our saturation. That is its scale: it maps 1.5 x burst to full scale
(128 +- 255).

**On Goggles 3** (replay, `--realtime`, writer `--fsync`, 20 s per variant):

| Variant | A55 ns per sample | One core at 15.36 MS/s | Records dropped | Row age p50 / p99 |
|---|---|---|---|---|
| bars, colour off | 40.6 | 62 % | 0.6 % | 0.95 / 3.39 ms |
| bars, colour on | 57.7 | 89 % | 26.6 % | 2.26 / 4.19 ms |
| s8_6 recording, colour off | 37.0 | 57 % | 0.6 % | 0.92 / 3.16 ms |
| s8_6 recording, colour on | 57.0 | 88 % | 5.7 % | 2.26 / 4.30 ms |

Other conditions of the run:
- the panel ran at 100.079 Hz;
- `dji_glasses` kept the same pid;
- no new crash dumps.

## Build and run

**Build** (zig 0.17.1). Both binaries come out byte-identical to the ones I ran (`SHA256SUMS.txt`):
```
bash colour-live/source/rebuild.sh colour-live/bin
```

**Replay inputs:**
```
zig cc -O2 -o gen_bars_ph colour-live/tools/gen_bars_ph.c
./gen_bars_ph colour-live/ph/cbars_full.ph --secs 3 --stall none --cgaps 0 --full --cbars
```

**PC check of the decoder:** build `tools/colour_gate.c` with `source/daemon_c1/stream/cvbs_stream.c`
(`-Isource/daemon_c1/stream`), run `colour_gate cbars_full.ph --out cb --colour 1`, then
`python tools/bars_check.py cb`.

**On the goggles:** `tools/colour_replay.sh` plays each capture with and without colour. Set `CR_CAM` and `CR_HOST`
for a GoPro clip. `tools/wrb_colour.sh` dumps the compositor writeback.

Both scripts:
- write to RAM and `/data/local/tmp/odji/` only;
- never touch the radio;
- check `dji_glasses` before and after;
- clean up when they exit.

## Licence

AGPL-3.0-or-later, combined with the GPL-3.0-or-later code of AnalG3N under AGPL-3.0 section 13. See `NOTICE.md`,
`LICENSES/AnalG3N-GPL-3.0.txt` and the AnalG3N section of `THIRD_PARTY.md`. Thanks to the AnalG3N authors (yi5) for
a colour chain that works on the first try.
