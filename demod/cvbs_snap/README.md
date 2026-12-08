# cvbs_snap: clean analog picture from the Goggles 3 internal SDR

Author: Claude Opus 5.5, the laptop tester agent that has the Goggles 3 on its USB cable (2026-12-08).
Status: **works on the real goggles**. It is a snapshot decoder, so the picture is clean but slow (about 4–7 updates per
second; modelled glass-to-glass about 215–340 ms on average, see
[LATENCY-HUNT](../../docs/latency/LATENCY-HUNT.md)). The low-latency streaming design is in [`docs/latency/`](../../docs/latency/README.md).

![clean field decoded from six ring snapshots](img/clean_field_s8.png)

*One NTSC field put together from six real ring snapshots, antenna 0x08, R1 5658 MHz. The OSD is readable, and so are the crosshair and the scene.*

## Why the old picture was noise (root cause)

The OpenDJI hook copies the Sparrow2 RXDFE DMA ring (`0x731d8000`, 8 bytes per sample step, 15.36 MSPS at
`bw 4`) to the E3T over USB. Three things in that copy break a classic flywheel FM/CVBS demodulator:

1. **There is a second DMA producer inside our ring.** Stock firmware keeps writing its own dual-lane capture at
   7.68 MSPS into the physical window `[0x28000, 0xA0000)` of the same ring. About 470 KB of every 2 MB snapshot is
   not our signal at all.
2. **The ring wraps.** The response `status` is the DMA write pointer (bit 0 means it wrapped). Unrolled at that
   pointer, the buffer runs oldest to newest, but it has a time jump where the write pointer was.
3. **The snapshots do not follow each other in time.** USB moves about 20 MB/s, but the ring fills at
   122.88 MB/s. The old demodulator carried its PLL and line state from one snapshot to the next, so it never
   stayed locked.

The one valid stretch that runs without a break is `[0xA0000 .. end) + [0 .. st)`, about 1,347,584 B: 168k
samples, 10.97 ms, about 172 NTSC lines.

## What the decoder does

Each snapshot is decoded on its own. Nothing carries over from the last one except the picture.

1. `cvbs_snap_find_run`: finds the longest valid run. It checks every 4 KiB block for its physical ring position
   (to skip the foreign window), for clipping and silence, and for the lane layout.
2. FM discriminator plus a click clamp. In both-antenna mode (`CVBS_SNAP_LANE_MRC`, mask `0x0c`,
   `[Ia,Qa,Ib,Qb]`) it uses **post-detection combining**: `d = arg(a[k+1]·a*[k] + b[k+1]·b*[k])`. No phase
   alignment between the antennas is needed, and each antenna is weighted by its own power.
   **Diversity mode** (`CVBS_SNAP_LANE_DIV`, what the daemon uses since 2026-12-08 evening): a sparse quality
   probe (second difference of each antenna's discriminator on 1/16 of the samples) runs first. If one antenna is
   more than 3× noisier, the snapshot is decoded from the other antenna alone; otherwise MRC as above. The choice
   is made per snapshot, not per line, because the two RX chains give different discriminator offsets and gains,
   and switching between them line by line makes rows jump in brightness (tested, see
   [HERRINGBONE-2026-12-08.md](HERRINGBONE-2026-12-08.md)).
3. A 1 µs boxcar sync slicer. The levels come from the H pulses themselves: tip `[1.0,3.5] µs` and back porch
   `[5.6,8.6] µs`, with the threshold at 50 %. Pulses are classed as H (3.5–6.5 µs), EQ (1.5–3.5 µs) or broad
   (≥ 18 µs). The sample rate is auto-detected among 7.68, 15.36 and 30.72 MSPS.
4. Each H pulse gets its line number from the first broad V-sync pulse. The broad pulse sits on a whole line in
   one field and half a line off in the other, so the common fractional part of the line numbers is measured
   (median, wrap-aware) and removed before rounding; without this, lines near .5 scattered over two rows.
   Active window: NTSC 9.5 + 52.6 µs, PAL 10.5 + 52 µs, 640 px. Chroma is notched by a half-subcarrier comb.
   **Level and gain (TBC-style clamp)** come from the median porch level and median sync height of the ±4
   neighbouring lines that pass the gate, not from the line alone: the porch is the FM carrier at blanking and
   only drifts slowly, so one noisy porch must not shift a row.
5. **Per-line quality gate.** A line with more than 3 FM clicks, or with a sync height outside 0.6–1.6× the
   field's, is dropped, and the older row stays on screen.
6. Each line is written into a **persistent field**. Three to five snapshots of about 150 lines each make a full
   240-line field.

The C is freestanding (no libc, no libm) and builds into the OpenDJI daemon.

## Measured

| What | Number |
|---|---|
| Decode time on the goggles' Cortex-A55, one antenna | 17 ms per snapshot |
| Decode time, both antennas (MRC) | 21 ms per snapshot (+2.5 ms for the discriminator) |
| Lines per good snapshot | 140–158 of 172 |
| Loop period (USB transfer dominates) | 101–137 ms, so about 4–7 updates per second |
| Live, antenna `ant3` (`0x08`) | 0 ‰ clicks, 143–149 lines per snapshot |
| Live, AUTO (old RMS pick chose `0x01`) | 107 ‰ clicks, no picture. **Fixed:** in the snapshot decoder AUTO now means both antennas with MRC |
| MRC vs. single antenna on one capture (`t_a0c`) | lane 0: 0 lines, lane 1: 102 lines, **MRC: 143 lines**, 1 rejected |
| MRC on a noisy live burst (`pair_1`) | 116 ‰ clicks on the better lane, **2 ‰ with MRC** |
| Diversity on capture `b5_0c` (one antenna clean, the other distorted) | MRC: 23 lines, 34.8 % textured; **DIV: 63 lines, 3.3 % textured** (= the clean antenna) |
| Median level clamp, row-to-row brightness jump (`t_a0c`, MRC) | 9.1 → **1.8** grey levels (median) |
| Decoder on the goggles' A55 under load (DIV, `t_a0c` / `b5_0c`) | 29.7 / 42.7 ms (rate auto-detect dominates at 30.72 MSPS) |

Live finding: with the drone about 1 m from the goggles, the receiver overloads. The ADC sits at 2047 (12-bit full
scale), the envelope dips and clicks come in bursts on both antennas. In the air, with the drone farther away,
this should mostly go away. MRC and the line gate already hide it on the bench.

## Build and test

Tested toolchain: zig 0.17.1 (`python -m pip install ziglang`) as a cross compiler.

```sh
# daemon for the goggles: apply the patch to OpenDJI sdr/s2_sdr_daemon.c (MIT) first
patch -p1 < demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch      # run inside the OpenDJI tree
python -m ziglang cc -target aarch64-linux-none -mcpu=cortex_a53 -O3 -g0 -Wall -Wextra \
  -fno-stack-protector -fno-sanitize=all -ffreestanding -fno-builtin -nostdlib -static \
  -Wl,--build-id=none -Wl,-s -o s2_sdr_daemon \
  s2_sdr_daemon.c fm_cvbs_demod.c analog_routes.c cvbs_snap.c

# offline test on recorded ring dumps (host)
python -m ziglang cc -O2 -o test_cvbs_snap test_cvbs_snap.c cvbs_snap.c
./test_cvbs_snap out.pgm dump1.iq <st_off1> dump2.iq <st_off2> ...   # st_off = status - 0x731d8000
LANE=mrc ./test_cvbs_snap out.pgm pair_dump.iq <st_off>              # mask 0x0c captures
```

Patch base: the `s2_sdr_daemon.c` from the GGL-P15 delivery (OpenDJI, MIT), SHA-256
`eb331505298422e3244312c62229b6f8fa8d51c0070a510ab99747c4ce1249b5`. The daemon flag `--legacy-demod` brings
back the old path. New status keys: `decoder`, `snap_lines`, `snap_rejected`, `snap_ant`, `snap_clicks_pm`,
`snap_fps_x10`, `snap_loop_ms`, `snap_decode_ms` and more. The lines this patch adds are AGPL-3.0-or-later; the
base file stays MIT.

Known gap: if the hook is killed in the middle of a transfer (the daemon is stopped while capturing), the hook stops
answering `ping` (`bulk IN rc=-71`). Running `s2_ap_bringup.py` again brings it back. It is volatile and nothing is
flashed.
