# Streaming low-latency path (being built, 2026-12-08)

Today's decoder ([`../cvbs_snap`](../cvbs_snap/README.md)) takes snapshots of the radio's sample ring. It proves the
picture, but a line reaches the screen on average about 0.2–0.33 s after it was on air (modelled in
[LATENCY-HUNT.md](../../docs/latency/LATENCY-HUNT.md) §1; not measured yet). Every open low-latency system we
surveyed ([PRIOR-ART.md](../../docs/latency/PRIOR-ART.md)) streams instead. This folder holds the contract of the
streaming path, so that several people and agents can build its parts in parallel. So far it is headers only; no
part is built yet.

```
Sparrow2 radio ring ──► Cortex-M7 hook ──USB 3.0──► s2_sdr_daemon (A55) ──shared memory──► sdr_plane_out ──► VIDEO0 plane ──► panel
 15.36 MS/s I/Q          FM discriminator,          async URBs, streaming      rows + per-row        bionic process,
                         1 ms chunks, 32-B header   NTSC decoder (per line)    seq / timestamp        front-buffer writes
```

| File | Contract |
|---|---|
| [`stream_ph.h`](stream_ph.h) | Wire format from the radio core: `CMD_IQ_STREAM_PH` (16), a 32-byte `ph_hdr_t` with a 64-bit sample index, then one signed byte per sample (FM phase step, 127 codes = π). Gaps show as index jumps, never as missing bytes. `CMD_AP_BENCH` (17) runs micro-benchmarks of the radio core. With both antennas on, `PH_FLAG_SELECT` sends one antenna per chunk, picked by quality (selection); power-weighted combining (`PH_FLAG_MRC`) is an experiment, off by default. |
| [`cvbs_stream.h`](cvbs_stream.h) | Streaming NTSC/PAL decoder: feed chunks of any size; a callback gets each active line as soon as its last sample has arrived. A free-running line counter and an H flywheel keep row numbers through a missing vertical sync or a gap. Freestanding (no libc, no malloc): it is linked into the daemon. |
| [`sdr_rows_shm.h`](sdr_rows_shm.h) | Shared memory from the daemon to the display writer: rows with a per-row sequence number and timestamp, a futex word for wake-ups, latest wins, nothing queued. |
| [`../../docs/latency/prior-art/kernel/fm_mrc_lut.h`](../../docs/latency/prior-art/kernel/fm_mrc_lut.h) | The discriminator kernel for the radio core: one CLZ and one 16 KiB table load per sample, no division. |

## The four parts and what proves each one

| Part | Proof before it goes near the drone |
|---|---|
| **Streaming decoder** | Synthetic NTSC with a third of the vertical syncs deleted, FM clicks and gaps: every field placed, line count exact after each gap. Real recordings ([`../data`](../data/README.md)): same rows as `cvbs_snap` (PSNR ≥ 35 dB). Output identical whatever the chunk size. ≤ 40 ns per sample on one A55 core (real time is 65). |
| **Radio-core stream** | Benchmarks of the M7 (clock, read speed, USB write time, write-pointer step); 60 s of noise streamed with no gaps at ≥ 15.4 MB/s; kernel output bit-exact with the host version on a test vector. |
| **Display plane writer** | A moving test bar on the VIDEO0 plane; the GUI returns and the plane is released on every exit path, including a crash and a watchdog; then rows from a recording; then the front-buffer test (two frame dumps 20 ms apart differ while only one buffer was pushed). |
| **Daemon stream mode** | A recorded stream replayed through the daemon gives the same rows as the decoder's own test; the reader keeps up for 10 minutes; per-line age is logged. |

Safety: the radio hook lives only in RAM, and a reboot removes it; it only receives. The display writer must exit
on a watchdog, release the plane and hand the screen back to the goggles' own interface (part of its proof above).
Nothing writes to `/system`, `/vendor`, the bootloader, the radio firmware or display timing registers; the
binaries run from `/data/local/tmp/odji/`.

Want to help? The decoder part needs no goggles at all: see
[Discussion #14](https://github.com/AndriiShramko/shramko-analog-fpv-link/discussions/14) and
[docs/latency/README.md](../../docs/latency/README.md).
