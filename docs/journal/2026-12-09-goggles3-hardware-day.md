# 2026-12-09: Goggles 3 hardware day (streaming path, no drone)

On 2026-12-08 we decoded a real analog drone on DJI Goggles 3 with snapshots
([status](../STATUS.md)). Snapshots prove the picture, not the speed. The low-latency path streams instead and has
four parts, built in parallel:

| Part | What it does |
|---|---|
| Radio-core hook | A volatile hook on the Sparrow2 radio's Cortex-M7 (RAM only) turns the I/Q into FM phase and streams it over the internal USB link in 1 ms records. |
| Streaming decoder | NTSC decoder that outputs every line as it arrives and keeps its place through holes and missing vertical syncs. |
| Daemon | Runs on the goggles' Linux side: async USB, real-time scheduling, rows to shared memory. |
| Display writer | Our own writer for the goggles' video plane (plane 4), paced to the panel. |

Today every part ran on our own Goggles 3 on the bench, with test vectors or plain antenna noise. No drone was
powered. Times are local (CET). Nothing was written to `/system` or to flash. The goggles were never rebooted by us,
and DJI's `dji_glasses` process kept the same pid through every run. All numbers below come from our hardware log.
The code is still in our working repository; this page publishes the results and the lessons.

## Milestone: radio-core kernel fits the budget on the goggles (evening, round 4)

We moved the kernel's lookup table and working buffers out of the slow hook RAM into free ITCM next to the hook, and
the hook checks the range with a write-readback before use.

- **Kernel: 31.9 cycles per sample (was 105.5), budget 40.6** at 624 MHz. The other variants: 32.2 / 39.5 / 41.4
  (ring, pair), 39.8, and a folded 4 KiB table at 46.9, so the full 16 KiB table wins.
- **Full record loop: 611 records/s (was 367).** 1.022 M cycles per record = kernel 0.741 M + USB write 0.281 M
  (27.5 %), 34.2 MB/s. Test vectors 491520 samples, 0 mismatches.
- **Daemon on live air, 30 s: 483 records/s (was 337)**, 14498 records, clean stop. We need 1000.
- **Guards passed:** an out-of-range address is refused with a bad-request status and nothing is written; a read
  outside the allowed range is refused. The radio answered ping after every step: no hang, no reset.
- **Still missing for 1000 records/s** (624k cycles per record): the record-loop kernel (0.741 M, 48 cycles per
  sample, ring read plus record stores into slow hook RAM) and the USB write (0.281 M).
- **Next:** ABS8 (1 byte per step halves the record bytes and the USB write), build the record in ITCM and
  burst-copy it into hook RAM, test whether the USB write holds the CPU, and let the stream set bw=4 itself.

## Milestone: first picture through our whole chain on the goggles screen (18:01)

The whole Linux-side chain ran on the goggles end to end, from a recording instead of the radio: daemon replay of a
synthetic NTSC recording in real time -> our streaming decoder -> rows in shared memory (tmpfs) -> our front-buffer
writer (`--shm --front --ruler`) -> the VIDEO0 plane. The GoPro filmed the decoded test picture moving on the
eyepiece, with the ruler on the right.

![The decoded synthetic test picture on the Goggles 3 eyepiece, filmed through the GoPro preview](img/2026-12-09-chain-front-buffer-gopro.jpg)

*Frames from the GoPro preview through the eyepiece: the synthetic test picture after our decoder and front-buffer
writer, ruler bands on the right.*

- 92910 rows in 6.6 s: NTSC rate (28.5k rows per 2 s, 14.2k rows/s). The daemon ran at 0.98 of real time, 66 ns per
  sample.
- Row age from the decoder's store to plane memory: p50 0.033 ms, p99 0.2-0.5 ms, max 3.4 ms.
- Flash test: 4 flashes exactly 2.000 s apart. All 1080 rows turned white in 243-289 us and stayed white for
  10.07-10.09 ms, at least one panel period of 9.992 ms. The picture came back in 0.34-0.60 ms.
- Afterwards plane 4 was back at order 0 / alpha 0, DJI's process had the same pid, and there was no new core dump.

So on the Linux side the decoder reaches screen memory in under 0.5 ms (p99). A front-buffer write then waits 0-10 ms
for the panel scan (5 ms mean at 100 Hz). **The remaining blocker for live video is the radio-core part (M7 kernel
speed and USB)**: see below.

## Drone window 1: first live picture (18:45-18:53)

We received a real analog drone with the goggles' own radio and put the picture on the Goggles 3 screen through our whole chain (radio-core record loop, daemon, streaming decoder, shared memory, front-buffer writer, VIDEO0 plane). The drone camera's on-screen display (disarmed, 4.08 V, crosshair) was filmed on the eyepiece with the stand camera; the frame is stable.

![Drone window 1: live analog picture on the Goggles 3 screen, contact sheet](img/2026-12-09-drone-window-1-sheet.jpg)

- Channel: our script assumed 5865 MHz (A1) and found nothing (-86 dBm). A scan of all channels found R1 at 5658 MHz, -38 dBm (next best 5140 MHz, -48 dBm). On 5658 the decoder found lines inside the first 3 s probe.
- Live, ABS8-D2 kernel, 30 s: 168367 lines, 1526 fields (50.6 fields/s, PAL), 5592 lines/s, 0 bad rows; 20109 records and 2661 gaps (88 % coverage). The writer put 169063 rows into the front buffer.
- Live, ABS8 in push mode, 20 s: 41.8 fields/s, 4253 lines/s; writer period 9.994 ms, push to pop p50 12.97 ms (p95 13.33 ms): rows wait about 13 ms in the queue in this mode.
- What is wrong: coloured sparkle noise in many frames, and in the daemon's frame the top third is broken into shifted bands (record holes cause line jumps) while the lower two thirds are clean. Only 5.6k of the 15.6k PAL lines per second are counted.
- Raw captures of the real signal on 5658 MHz were saved (39.2 MB in ABS8 format, 29.3 MB in LUT format) for offline work. The LUT live run failed because the USB interface was still held by the previous run.
- Next: decode the captures offline to find the source of the noise (record holes, FM clicks or ABS8 quantisation); understand the lines-per-second count; close the last 12 % of records; measure glass-to-glass latency with the flash.

## What we ran and what came out

| Time | Run | Result |
|---|---|---|
| midday | Radio-core hook, functional | Test vectors, 64 records: 983040 samples checked, 0 mismatches, 0 gaps. Daemon test vectors, 2000 records: 0 gaps. Live noise 30 s: **248 records/s, we need 1000**. Record latency p50 7.3 ms, p99 32.8 ms. Clean stop, the radio answers ping afterwards. |
| midday | Radio-core benchmark | M7 clock 624.0 MHz, so the budget is 40.6 cycles per sample at 15.36 MS/s. Our kernel took **107.1 cycles per sample** (106.4 reading the ring, 112.0 for the antenna pair). The M7's I- and D-cache are off (CCR=0x00040200). The RAM our hook lives in is slow: about 32 cycles per word with plain loads. |
| 13:07 | Display writer, first run on hardware | Clean exit on the watchdog and on SIGTERM: plane order and alpha restored, plane released, no core dump. A plane-4 dump showed the test ramp 16..220 in 16 steps. **The panel was at 59.912 Hz, not 100.08 Hz.** |
| ~17:03 | Goggles power-cycled (not by us) | ADB gone, stock USB mode. Restored with Shramko Goggles Link's read-only `--scan-report` (service mode), a SELinux switch in RAM and a fresh hook bringup. Our scratch folder survived. |
| 17:12 | Radio-core, three faster builds | Folded table in the M7's zero-wait ITCM: 91.9 cycles per sample (90.7 reading the ring). Two "DTCM" builds looked like 38.7 but **sent wrong data**: see the correction below. |
| 17:14 | Display writer at 100 Hz | 20 s pattern: frame interval p50 9.986-9.995 ms, push to display p50 12.91 ms (p95 13.2), 1890 pushed / 1889 shown, 0 push errors. TERM, INT and HUP all restore the plane within 1 s; after `kill -9` one recovery command puts the plane back. |
| 17:44 | Display writer, tear test | Panel period now read correctly (`100.079187 Hz -> period 9992 us`). The composed screen (DJI's plane-7 writeback): 4 of 4 dumps **straight**, no tear on the panel. |
| 17:46 | Radio-core and daemon, round 3 | Kernel in hook RAM: 105.5 cycles per sample. Record loop 1.700 M cycles = kernel 1.406 M + USB write 0.294 M (17.3 %), USB write 32.7 MB/s. Daemon live 30 s: **10108 records (337/s, was 248)**, stream end reported cleanly, rc 0. With the old USB queue settings 10109: the M7 is the limit, not USB. |
| 18:01 | Whole chain from a recording, front buffer, flash | See the milestone above: NTSC row rate, decoder to screen memory p99 under 0.5 ms, flashes exactly 2.000 s apart. |

Same day, offline on the PC:

- **Picture root cause.** A verified multi-agent study of our recordings found what makes the herringbone texture
  (table below).
- **Streaming decoder.** Record holes no longer turn the picture black, and vertical sync is armed only after a
  normal half-line. Full test suite 53 of 53.
- **Plan.** We judged three designs for the radio-core kernel. The winner is "ABS8": one table lookup per sample, 1 byte
  of absolute phase, difference taken on the Linux side. Its cost is estimated at about 26 cycles per sample, not
  measured yet. Its kernel now exists on the PC and is bit-exact with the decoder's reference: 0 mismatches over
  12.6 M samples.
- **Latency model.** With a front buffer at 100.08 Hz the model gives glass-to-glass min about 3, mean about 17.3,
  p95 about 26.5 ms. It is a model; nothing optical has been measured yet. p95 at or below 20 ms needs genlock.

## Evening: real coverage, safe scheduling, the stock radio cycle

Rounds 6 and 7 of the record-loop work ran on the goggles after the drone window, plus an offline analysis of the drone captures.

- **Coverage was counted wrong.** The "88 %" above is records / (records + gaps), which counts gap events. Counted in time (payload steps over stream steps), drone window 1 was **68.8 %** (D2) and 68.4 % (ABS8). Each hole is 3.3 ms; the cause was a forced one-tick sleep after two ticks of work.
- **Round 6 (bench, then live 20 s):** the no-yield change (sleep zero ticks, keep a safety sleep every N ticks) was proven not to lose ticks. Live D2: old rule 661 records/s, 64.8 % of time; safe-sleep 10: 897 records/s, 87.2 %; safe-sleep 20: **929 records/s of 1000, 90.5 %**. ABS8 with the old rule: 652 records/s, 64.1 %. A preemption meter showed the stock tasks need 2.91 % of the time, so a 4.8 % safety sleep is enough.
- **Incident:** ABS8 together with the no-yield change reset the M7 after 9.7 s (USB re-enumerated, no trailer). ABS8 needs 747k cycles per 624k-cycle record, so the worker never catches up. Recovered by the normal bring-up; the goggles process kept running, no new core dump. Rule: no-yield only with ABS8-D2.
- **Round 7 (new build, checked by script):** the tool's own coverage figure was wrong (it counted lost steps about 1.4 times too many); it is now payload / (wall time x sample rate) and matches the by-hand figure: D2 old 65.1 %, D2 no-yield safe 20 **86.7 %** (the full-tick safety sleep costs about 4 points against round 6), with antenna selection 86.7 %. A 30 s daemon run with the new decoder: 86.78 %, 27043 records, 11 lane switches. The tool now refuses ABS8 with no-yield unless it is the D2 variant. Every row ran safe first, with a ping after each: all answered.
- **Offline analysis of drone window 1:** the per-antenna captures held no video, because the capture tool without an antenna select reads the first antenna only, and the picture came from the second. The antenna selector jumped to a dead lane for at least 100 ms about 3.8 times a second; about 29 % of the stream time was noise. The decoder picked NTSC for the PAL camera at lock and never corrected it (a re-classify trial: wrong rows 35.4 % to 0 % on a synthetic PAL stream).
- **The stock idle-scan cycle is in our own stream.** Folding the quality values gives a peak at 472-488 ms (real period about 0.5 s, three states). Shares of records, dead / low / high: 36.5-40.2 / 19.9-20.8 / 39.9-42.8 %. The drone is visible only in the high state, so about 60 % of our records carry no drone. This explains the 3.8 switches/s and part of the low line rate, and it reopens "the second antenna is deaf". Planned: the mute-lock from free-visor (see [ECOSYSTEM-VERDICT.md](../latency/ECOSYSTEM-VERDICT.md)), read-only check first.

| Problem | What we found | What we do now |
|---|---|---|
| Coverage reported as 88 % | A ratio of record and gap counts; time coverage was 68.8 %. | Coverage is always payload time over wall time. The tool now prints that figure. |
| Antenna selector jumped to the antenna without signal | Near-zero samples give quality 0, which looks clean. | A quality floor in the selector (lane B round 7, step 4); a live check with separate per-antenna captures in the next window. |
| PAL camera locked as NTSC | The standard was chosen once at lock and never corrected. | Re-classify while running and use the current line length after a re-lock (decoder round 4). |
| M7 reset with ABS8 and no-yield | ABS8 needs 747k cycles per 624k-cycle record, so it never catches up. | The tool refuses the combination; no-yield only with ABS8-D2. |
| About 60 % of records without the drone | The stock radio's idle-scan cycle (about 0.5 s, three states) runs under our tune. | Mute-lock planned behind a read-only check of the stock words, with a proven restore. |

## Problems and how we solved them

| Problem | What we found | What we do now |
|---|---|---|
| Herringbone in the picture | It is **not** a fixed spur and not LO/DC leakage. It comes with an **overloaded receiver lane**. Lanes with I/Q rms at or above 1509 of 2047 have phase imbalance of 18-64 degrees and image rejection of 4-15 dB, different per capture and lane. Clean lanes (rms at or below 1251) have 38-48 dB and decode fine. Mixing an overloaded lane into the antenna combine makes the herringbone. No narrow spur is shared by any of 10 captures. | Detector rho = \|sum z^2\| / sum \|z\|^2 separates clean (0.008-0.024) from overloaded (0.33-0.90) lanes on all 15 lanes: it will choose the antenna and report overload. In the drone session the VTX goes to its lowest power, a few metres away, so each lane stays at rms of about 1250 or lower. A separate weak-signal texture near DC goes away with a DC tracker (12.2 % -> 0.0 %). |
| Radio-core kernel 4x too slow: 107 cycles per sample against a 40.6 budget | The cost is the kernel's own data (lookup table and state) in slow hook RAM (about 32 cycles per word). The M7 runs with caches off, and we must keep them off: the stock firmware's DMA has no cache coherence. | Move the table and state into zero-wait TCM (ITCM/DTCM) once a free range is proven. Switch to the ABS8 kernel. Today's benchmark is still 105.5 in hook RAM. **Not solved yet.** |
| Slow hook-RAM writes (kernel 105.5 cycles per sample) | The kernel's table and buffers sat in hook RAM, about 32 cycles per word, with caches off. | Table and staging now live in free ITCM, checked by write-readback: **31.9 cycles per sample**, record loop 611 records/s, live daemon 483 records/s. 1000 still needed. |
| USB write share | The USB write holds the calling task: the loop total is exactly kernel + write. It costs 0.294 M of 1.700 M cycles per record (17.3 %) at 32.7 MB/s. | A benchmark with a second task will show whether other work can run during the write. If not, we halve the bytes (2:1 averaged phase, "ABS8-D2"). |
| "Free DTCM" at 0x200c0000 was a mistake | A read-only probe saw zeros that never changed and called them free. In fact DTCM ends at 0x2009ffff: above it, reads return 0 and writes are dropped. Two builds sent zeros because of this, and their 38.7-cycle numbers are invalid. | A new hook command `fast <base>` writes a pattern, reads it back and restores the range before any use; every stream and benchmark repeats the check. **Lesson: a free-memory probe must write, read back and restore, never only read zeros.** |
| Zero-filled is not free | The largest zero run inside real DTCM (0x20030000, 56 KiB) stayed zero with the radio idle. Under a live stream the stock firmware writes 0x20030000..0x20030acb on 100 of 100 reads. | Rule: zero-filled RAM was zeroed by the firmware and is in use. Never-touched SRAM shows power-up noise: ITCM 0x55000..0x56fff differs in 10.53 % of bits across a power cycle while our hook code differs in 0.00 %, so it is safe for our code. Any new region: write-readback plus a watch under a live stream. |
| How big is TCM? | The MPU maps 1 MB, but ITCM data ends at 0x9ffff and DTCM at 0x2009ffff: **640 KiB physical** each. Above that, reads give 0. | Memory maps of the hook use only the 640 KiB ranges. |
| Panel rate is not fixed | DJI switches the panel mode by app state: 59.912 Hz after the analog UI run, 100.079 Hz after the power cycle. At 59.9 Hz the scan-out alone is 16.7 ms per frame. Our parser first missed the row type `active[native]`. | The display writer reads the period from the active row of `/proc/display/timing`, accepting `active` or `active[...]`, and logs it. Every latency measurement records that line. |
| A "tear" in the plane-4 dump | The plane-4 dump showed a torn bar. Frame codes drawn at the top and bottom of each frame differed by 4, which is the 4 buffers in rotation: the dump read a buffer while it was being rendered again. | The trustworthy test is DJI's plane-7 writeback (the composed screen), available only while DJI runs it: 4 of 4 dumps straight. Writeback dumps stall the writer for 0.3-1.5 s, so they are for tests only. |
| GoPro recording lost | The stand camera's preview was recorded to .mp4. ffmpeg was stopped early, and the file had no index (moov). | Record the preview to **.mkv**, which stays readable when cut, and check it with ffprobe in the same script. A 75 s recording of the 100 Hz run was fine. |
| Radio core hung or reset | Once the hook stopped answering right after a failing memory test. Once the M7 reset after many TCM reads (the radio's USB device re-enumerated). A test script also counted a missing output file as zero. | Both times a plain hook bringup recovered the radio. No power cycle was needed, and DJI's process never restarted. Rules: ping after every command, one USB user at a time, a missing output file is a failed command. |
| After a power cycle the radio ran 30.72 MS/s | The receive bandwidth default changed, so the benchmark's budget line was wrong for analog. | The stream sets bw=4 (15.36 MS/s) itself, and the budget comes from the measured rate. |
| Streaming decoder went black on record holes | A level histogram was reset at every hole, so the decoder never locked to the M7's records. | It now keeps its counts across holes: the live M7 test pattern locks. Hole tests: new code 5 of 5, old code 0 of 5. |
| Daemon at 248 records/s | Records came in late (p50 7.3 ms) with gaps. | New daemon: a USB queue sized in bytes (32 x 16 KiB), latest record wins, and the stream end is parsed (no 2 s freeze). Live: 337 records/s. The same count with the old queue settings shows the M7 is the limit now. |
| Drone not seen on the first channel | Our script assumed 5865 MHz from an old script: nothing there (-86 dBm). The drone sat on R1, 5658 MHz, -38 dBm. | Before any drone window we scan all channels (`--scan-once all`) and tune to the strongest. We never reuse a channel from an old script. |
| False "no pong" after a live run | Right after the daemon exits, the next USB user hits a claim-interface race for a few seconds. Our trap's restore failed the same way, and the radio stayed in analog mode until the next run. | Ping and restore retry 3 times with 3-5 s pauses before reporting a failure. Only one ffmpeg may listen on UDP 8554, so we stop the previous recording before starting a new one (the second recording of this window was lost). |

## Open problems

- **Radio-core speed.** 337 of 1000 records per second live. The kernel costs 105.5 cycles per sample in hook RAM
  against a 40.6 budget. No free DTCM range is proven yet; ITCM 0x55000..0x56fff is.
- **ABS8 decode quality.** It places at least as many lines as today's path on all 7 captures. Picture quality (PSNR)
  is better on the clean captures and worse on the two noisy ones (-2.7 and -6.0 dB). The 7.68 MS/s decoder needed for "ABS8-D2"
  is not started.
- **Black eyepiece after our writer exits.** Seen once while the goggles were not worn. DJI's GUI plane still held
  the home screen. Most likely DJI's screen-off when not worn; not proven.
- **Glass-to-glass latency:** not measured. Every latency figure above is a model.

## Next steps

1. Radio core: the ABS8 kernel in the stream, reading the ring directly. The lookup table goes into proven free fast
   memory with a write-readback check. A benchmark shows whether the USB write blocks other tasks.
2. Per-lane rms and rho carried in the records, so the daemon can choose the antenna and report overload.
3. Done for the Linux side (milestone above). Next: the same chain fed by the live radio-core stream instead of a
   recording.
4. One drone session, everything in one batch: VTX at its lowest power a few metres away; stream and display 60 s;
   then a glass-to-glass measurement through the GoPro preview stream (LED square wave beside the eyepiece).
5. Genlock of the panel to the camera, only if that session meets the 20 ms tier and shows no frame store.

How to help: [README, "How you can help"](../../README.md#how-you-can-help).
