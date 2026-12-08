# Prior art, lane `sdr-analog-video`: open-source real-time SDR receivers of analog FM video

> **Paths.** This report was written on the lead's machine. Repo paths are given relative to the repo root.
> `<opendji>/` is an OpenDJI working tree with our patch applied (`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`).
> `<captures>/` holds recorded I/Q files (tens of MB each, not in git; ask in Discussions if you want them).
> `<lead-scratch>/` holds disassembly and string dumps of DJI binaries: kept local on purpose, never published.
> `<natartos>/` is the natartos repo (see `THIRD_PARTY.md`).


Written 2026-12-08 by Claude (Opus 5.5), research only. Nothing was cloned, downloaded or run. Every claim below
carries a URL, and code claims also name the file and the function. "Measured" means a number someone produced on
real hardware, with who measured it and how. "Claimed" means a number with no stated method. "Computed" means a
number derived from constants in code.

Our chain and numbers are those in the task brief and in
`docs/latency/notes-claude.md`. Our code is read from `<opendji>/`, and
another agent was editing `cvbs_snap.c` while I read it (it gained `lane_quality()`, `CVBS_SNAP_LANE_DIV` and an
`lnfrac` field-parity fix around 16:53). For that reason this report names functions, not line numbers, in our code.

---

## 0. Short answer to the owner's question

Yes, someone has solved it. The latency problem of a **software** analog FPV receiver is solved in open source by
one family of projects: **kepyur → fpvDROID → PlayRX / FPV-PitScope**. They use an RTL8812BU Wi-Fi chip as the SDR,
which is the same situation as ours: a radio chip that was never meant to be an SDR, an embedded CPU that ships a
DMA ring over USB, and a decoder in software on the host.

- **fpvDROID measured 13 ms glass-to-screen until the picture starts to change, and 22 ms until half the picture has
  changed.** The author filmed a flashing LED at 240 fps, on a Pixel 8 Pro with a 120 Hz screen
  ([README](https://github.com/Auburn/fpvDROID)). This is the best measured open-source number I found. The camera
  and VTX are included.
- In the same project's own stage accounting, the **top line reaches the screen 5 ms after the adapter captured it
  when it is drawn straight into the displayed buffer, against 34 ms through the Android compositor**
  ([docs/development.md](https://raw.githubusercontent.com/Auburn/fpvDROID/main/docs/development.md)).
- They got there with **four** techniques, and we have none of them yet:
  1. **Continuous streaming** in small banks. wifi-sdr ships 64 KiB banks, about 0.2 ms of samples at 40 MS/s.
  2. A **streaming line decoder**: an H-sync PLL with freewheel, plus a **field flywheel** and a vertical-sync
     detector built on half-line levels. It never needs a V-sync inside a given piece of data.
  3. **Strips**: each field goes out in 32-line pieces (about 2 ms) as it is decoded, not when the field is complete.
  4. **Front-buffer rendering**: rows are written into the buffer the display is scanning, with no queue, no
     compositor and no vsync wait. **Tearing is accepted by design.**
- Their licence is **GPL-2.0** (wifi-sdr is GPL-2.0-only). So **we may take their ideas, not their code**. The same
  ideas exist as **portable code** in SDRangel (GPL-3.0) and sigutils (LGPL-3.0 file header, GPL-3.0 repo licence),
  and partly in fpv-drone-analog-rs (GPL-3.0) and C5VRX (GPL-3.0). We can port those into our AGPL-3.0 repo with
  attribution.

The closed comparison is **Visor Analog**, which runs on the internal radio of these goggles: about 20 ms on average
(measured by Oscar Liang), with developer-claimed lows of 8–12 ms. Its latency **varies with signal strength**
([oscarliang review](https://oscarliang.com/dji-goggles-3-visor-analog-review/)). The kepyur design avoids that
variation by construction.

**Doing it "even better" on our hardware** comes down to three points:

- Our display runs at 100 Hz (`vop0`), against 120 Hz on the phone, but the goggles have no Android compositor.
  Writing straight into an LCDC plane buffer gives an expected added RF-to-photon latency of about 6–7 ms on
  average (2–12 ms range).
- The M7 can ship the int8 discriminator output instead of raw I/Q. The Wi-Fi chip cannot do that; it ships raw
  12-bit words at 320 MB/s.
- Two findings in this report fix our open picture problem (b) without any new hardware. See §4.2: the missing
  V-sync is **geometry, not noise**.

---

## 1. Projects read

### 1.1 kepyur (gilankpam): the reference architecture (GPL-2.0, ideas only)

- Repo: <https://github.com/gilankpam/kepyur>. LICENSE is the GPL-2.0 text, and the README says "wifi-sdr is
  GPL-2.0-only, so Kepyur is GPL-2.0". **Ideas only, no code copying.**
- What it is: an Android, Quest and web receiver for analog and HDZero, using an RTL8812BU Wi-Fi adapter as the SDR
  through wifi-sdr and devourer. The analog decoder was taken back from fpvDROID at commit `707d023`
  ([docs/DEVELOPMENT.md](https://raw.githubusercontent.com/gilankpam/kepyur/main/docs/DEVELOPMENT.md)).
- **Input**: raw I/Q at 40 MS/s (20 MS/s on the web build). Each 8-byte word carries both antennas as 12-bit
  fields; path A is in bits 0 and 12, path B is in `lo >> 24 | hi << 8`.
  [`native/radio/watch_analog.cpp`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/radio/watch_analog.cpp)
  handles this in `unpack` and `watch_analog`. A bank is about 7.4k samples at 40 MS/s, or about 0.2 ms.
- **Threads and queues** (`watch_analog.cpp`): a DSP thread does unpack → `Combiner::process` → `FrontEnd::demod`
  and pushes a `DBlock`. The decode thread runs `decode_analog_loop`. The decode queue `_dq` is capped at 128 blocks,
  and the comment reads "~26 ms behind: drop the oldest (the decoder re-phases)". **The queue drops the oldest
  block; it never grows latency.**
- **FM discriminator**, in
  [`native/dsp/demod.cpp`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/demod.cpp)
  `FrontEnd::demod`. The chain is DC removal (chunk mean, one-pole `_dc += (mean - _dc) * 0.3f`), then an NCO mixer
  (`tune`, table `kTab = 4096`), then an optional 2:1 halfband with `kHb = 23` taps
  ([`video.h`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/video.h)), then an optional
  channel filter, then `atan2_bf(im, re)` of `y[j]·conj(y[j-1])`. `atan2_bf` is a branch-free polynomial with
  octant reduction, and **it uses exactly the same coefficients as our `f_atan2` in `cvbs_snap.c`**. There is no
  click handling in the discriminator.
- **Two-antenna combiner**:
  [`native/dsp/combine.cpp`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/combine.cpp)
  `Combiner::process` / `block_done`, with constants in
  [`combine.h`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/combine.h).
  - **Pre-detection** coherent combining, applied to complex baseband.
  - Statistics are kept per block: `BLOCK = 1024` samples ("26 us at 40 MS/s: far inside a fade"), smoothed with
    `kAlpha = 0.25`.
  - The per-antenna SNR comes from the second and fourth moments (M2/M4): the carrier power is
    `s = sqrt(2·M2² − M4)` and the noise is `n = M2 − s`. This works because an FM carrier has a constant envelope
    and noise does not.
  - MRC gain `g = sqrt(snr(1+snr)/M2)`, with snr capped at `kSnrCap = 30` (about 15 dB: "two clean ones count
    alike").
  - The relative phase is `arg` of the block-smoothed cross term `a·conj(b)`.
  - The weights are rotated to the pair nearest the previous weights, and **ramped linearly across the block**
    (`_wa_step`, `_wb_step`) so that "the phase seen by the discriminator does not jump".
  - **Select ("best") mode**: statistics use only `kStat = BLOCK/8` samples, the antenna switches when the other is
    `kSwitch = 1.41` times cleaner (1.5 dB), and the carrier phase is carried across the switch.
  - **Skew**: `kLeadNs = 0`. The comment records that no lead was measured on a T3U Plus (−0.2 samples at 40 MS/s,
    correlation 0.97–0.998 at lag 0). An earlier 146 ns estimate was not borne out, and **"a 6-sample delay made the
    combined result worse than either antenna alone"**. See §4.1.
  - Cost, measured by the author on a PC (Ryzen 9 7900): combine 58 ms and best 16 ms per second of signal. On a
    moving 600-frame take the frames counted were A 489, B 558, best 584, combined 585
    ([DEVELOPMENT.md](https://raw.githubusercontent.com/gilankpam/kepyur/main/docs/DEVELOPMENT.md)).
- **H-sync tracking**:
  [`native/dsp/video.cpp`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/video.cpp)
  `track()`, `on_hsync()`, `overdue_at()`, `end_line()`.
  - The sync path is a 1 MHz low-pass plus a branch-free 3-point median (`push_block`), filtered `kPiece = 512`
    samples ahead of the tracker.
  - The slicer threshold is mid-way between the tracked tip and blank levels. An H pulse is 3.0–6.5 µs wide
    (`kHsMinUs`, `kHsMaxUs`).
  - The prediction is `pred = line_start + T`, and the acceptance window is `0.08·T` (1.0 or 1.5 µs when held).
  - **Edge repair**: when the pulse width differs from the typical width `hs_len` by more than 0.1 µs, `at` is taken
    from whichever of `edge` or `edge + len − hs_len` (the trailing edge minus the typical width) is nearer the
    prediction. The comment says this is for pulses that run into a click or an OSD edge.
  - **PLL**: `ns = 0.6·at + 0.4·pred; T = 0.995·T + 0.005·(ns − line_start)`.
  - **Freewheel**: a line that is `> line_start + 1.08·T` without a pulse is ended at `line_start + T`, and
    `miss_run` is incremented.
  - **Re-phase**: when `stray_run >= 6 && miss_run >= 4`, set `line_start = edge` instead of re-acquiring. It handles
    a dropped 4096-sample block, which shifts the grid by a whole number of lines.
  - **Skipping**: `quiet_run()` jumps 16 samples at a time to the next sample below threshold, so about 9 in 10
    samples are never looked at.
- **Weak signal**:
  - [`line_hold.h`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/line_hold.h) and
    [`fold.h`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/fold.h): "hold" engages when fewer
    than `kWeak = 32` of the last 64 lines found their own H-sync. The grid is then steered by a **64-line leaky-mean
    fold** of the sync path, at `kSteer = 1/16` per update, using a fractional edge measured by area.
  - It releases at `kStrong = 60/64`. With no pulse visible, the grid runs at T, which is known from long runs to "a
    few parts in ten million". It coasts after `kCoastLines = 128`.
  - Measured by the author on bench recordings: **96.6 % of lines locked at 8 dB CNR, 91.3 % at 3 dB, 84.9 % at
    2 dB; the old decoder had 0 % below 4 dB** (DEVELOPMENT.md).
- **Sync levels**:
  [`sync_levels.h`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/sync_levels.h).
  - The levels are measured on locked lines only: the tip at 1.2, 2.4 and 3.6 µs, the back porch at 5.8, 7.0 and
    8.2 µs. The porch stops at 8.2 µs because one camera starts its picture before 9.4 µs. They follow at 1/64 per
    line.
  - **Jump detection** for AC-coupled VTXs (a 7 Hz flashing light moved the levels by 1.3× the sync depth):
    `kJumpLines = 3` lines in a row, each off by more than 1/4 of the sync depth in the same direction, move the
    levels at once.
- **Vertical sync**:
  - [`vert_sync.h`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/vert_sync.h) `VertSync::line`
    classifies **half lines by their mean level** (tip-like, blank-like or picture) instead of by pulse run length,
    "so it still works when noise is as deep as the sync". The rule is six tip-like half lines (five for PAL)
    bracketed by blank-like ones, and the result is known 3 lines late.
  - Normal path (`video.cpp` `close_line`): a broad pulse is a line that is low for more than 0.5·T. **Parity** comes
    from the phase of the broad-pulse start against the line grid: `ph -= floor(ph + 0.25)`, then field 0 if
    `|ph| < 0.25`, else field 1.
- **Field flywheel**:
  [`field_rhythm.h`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/dsp/field_rhythm.h)
  `FieldRhythm::found/overdue/seen/doubt/forget`.
  - It learns the field-to-field step per field kind and trusts it once "seen twice running"
    (`kBelieved = 2`).
  - It starts a field `kNear = 2` lines after it was due when no V-sync is found.
  - It accepts a different rhythm after `kOff = 3` off-rhythm starts.
  - **Lines are placed by counting from the last field start, so a given piece of data never needs its own
    V-sync.**
- **Output**:
  - `kStripRows = 32` lines, about 2 ms; 8 strips per NTSC field (`video.h` `PictureOpts::strips`). `row_drawn()`
    calls `put_part()` (`video.cpp`).
  - [`native/jni/front_buffer.h`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/jni/front_buffer.h):
    EGL `EGL_MUTABLE_RENDER_BUFFER_BIT_KHR` with `EGL_SINGLE_BUFFER` and `EGL_ANDROID_front_buffer_auto_refresh`.
    Only rows `y0..y1` are uploaded (`glTexSubImage2D`) and drawn with a scissor, then `glFinish` and swap. The
    comment: **"The price is tearing where the scan passes the drawing."**
- **Latency accounting** (DEVELOPMENT.md, `radio.h` `note_display`): the stages are usb queue, demod, decode queue,
  decode, field and display.
  - The "field" term is 7.9 ms for NTSC (mean wait for a field to finish), computed from the standard. **With
    strips it is 1.0 ms.**
  - `kp_sim` on a PC: 0.01 + 0.05 + 0.01 + 0.08 + 7.9 = **8.1 ms**. This is the author's computed and measured
    stage sum, not glass-to-glass.
  - HDZero on a Quest 3S: **about 13 ms "measured and shown on screen"**. This is the app's own readout, not a
    camera measurement ([README](https://raw.githubusercontent.com/gilankpam/kepyur/main/README.md)).
- `kp_live --frames` ([`native/tools/kp_live.cpp`](https://raw.githubusercontent.com/gilankpam/kepyur/main/native/tools/kp_live.cpp))
  writes **only complete pictures** to stdout (`if (f.y1 < f.height) return;`). That is why the Mac bridge in
  goggles3-analog does not benefit from strips.

### 1.2 fpvDROID (Auburn): the measured low-latency fork (GPL-2.0, ideas only)

- Repo: <https://github.com/Auburn/fpvDROID>. It is GPL-2.0 per the README, a fork of kepyur, and the origin of the
  weak-signal work and the comb filter.
- **Latency, measured by the author**: "Tested using a 240fps recording, glass to screen latency using a flashing
  LED" on a Pixel 8 Pro at 120 Hz, with default settings (Max screen Hz on, Vsync off). **13 ms until the picture
  begins to change, 22 ms until half of it has changed.**
- [`docs/development.md`](https://raw.githubusercontent.com/Auburn/fpvDROID/main/docs/development.md):
  - **The top line is drawn 5 ms after the adapter took it with the direct front-buffer path, against 34 ms through
    the compositor.** This is the app's own measurement. The direct path costs "a quarter of a core more".
  - USB: 256 bulk-IN transfers kept posted at 40 and 20 MS/s ("about 10 ms at 40"), with a maximum of 1024.
  - Vsync off: each 32-line strip goes up as soon as it is decoded.
  - **Max screen Hz on**: the display stays in its fastest mode. With it off, the display is asked for the camera's
    field rate.
  - Every queue drops its oldest entry when full.
  - The comb filter "adds no delay": it is a 3-line comb working on whole lines.

### 1.3 PlayRX (scerstt): line-by-line presentation on a desktop (GPL-2.0, ideas only)

- Repo: <https://github.com/scerstt/PlayRX>. GPL-2.0; it builds on kepyur.
- [`src/lowlat/lowlat_win.cpp`](https://raw.githubusercontent.com/scerstt/PlayRX/HEAD/src/lowlat/lowlat_win.cpp):
  - D3D11 flip-model swap chain with `FRAME_LATENCY_WAITABLE_OBJECT`, `SetMaximumFrameLatency(1)` and
    `Present(0, ALLOW_TEARING)`.
  - `line()` wakes the present thread **every 8 lines, about 0.5 ms**, and only the dirty rows are uploaded.
  - **Each line carries its sample timestamp** `ln.t_s`. After each present the code computes `age = now − t` of
    the oldest pending line and publishes `age_ms` and `age_max_ms` once a second.
  - No latency number is published.

### 1.4 FPV-PitScope (Pwn3dP4nd4) (GPL-2.0)

- Repo: <https://github.com/Pwn3dP4nd4/FPV-PitScope>. The analog decoder is kepyur's, unmodified, as a submodule.
  Frames are passed to a Qt `QImage` window.
- No glass-to-glass figure. It reports one decoder thread at about 1.7–1.9× real time on a Ryzen 7 3800X. Nothing new
  for latency.

### 1.5 wifi-sdr (snokvist, with a fork by gilankpam) and devourer: the "Wi-Fi chip as SDR" trick (GPL-2.0-only)

- <https://github.com/snokvist/wifi-sdr>, fork <https://github.com/gilankpam/wifi-sdr>, devourer
  <https://github.com/OpenIPC/devourer>. GPL-2.0-only, so **ideas only**.
- The trick (README): the RTL8822B/C baseband has a **logic-analyser (LA) tap** that writes 12-bit ADC samples into a
  ring in the chip's TX FIFO.
  - A small MIPS16e2 program, loaded into the chip's embedded CPU (RAM only), ships each **64 KiB ring bank** to the
    host over USB bulk-IN.
  - The rate is 80 MHz / 2^N: 2.5–40 MS/s streaming, 80 MS/s only in gapped mode.
  - Path B leads A by about 146 ns on the 8812BU and about 370–400 ns on the 8812CU. The stream does not correct it.
  - The C2H ceiling is about 391 MB/s.
- [`src/fw/stream8822b.S`](https://raw.githubusercontent.com/snokvist/wifi-sdr/HEAD/src/fw/stream8822b.S), the
  embedded streamer:
  - Two 64 KiB banks. The bank is scheduled **open-loop on a timer** (`period5 = 512 << rate`, in fifths of a µs);
    the code does not poll a write pointer.
  - **Zero copy**: a 24-byte RX descriptor is written **in place** just before each chunk of ring data. The 128-byte
    prefix it clobbers is saved first and sent in a trailer.
  - The trailer carries **stamps**: `seq`, `target5`, `start5`, `end5`.
  - **Staleness sentinel**: after shipping, the bank's last sample is overwritten with `0xA5A5A5A5_5E47F1E1`. If the
    host sees the sentinel, the tail was shipped before the ADC wrote it.
- [`src/stream88xx.cpp`](https://raw.githubusercontent.com/snokvist/wifi-sdr/HEAD/src/stream88xx.cpp)
  `Stream8822b::run`, the host side:
  - An `InOrderReader` keeps several transfers in flight.
  - `stamp[0] != seq` throws.
  - The bank is marked `stale` if the sentinel is still present.
  - It errors if `end_us` exceeds the bank budget.

### 1.6 goggles3-analog (juliensnz) plus kp_live: the external chain we already know (AGPL-3.0)

- Repo: <https://github.com/juliensnz/goggles3-analog>. The Swift code is AGPL-3.0, and `kepyur/kepyur-macos.patch` is
  GPL-2.0-only.
- Stages measured by the author, using goggles frame reports plus ping/pong clock sync:
  - kp_live read 0.5 ms
  - convert and scale 0.6 ms
  - x264 1.3–1.4 ms
  - USB 1.3 ms
  - goggles decode and show 2.3 ms
  - Mac to goggles about 6 ms in total
- **Glass-to-glass 46.6 ms median (about 50 ms trimmed mean)**, measured by the author with a loop test: a camera on
  the eyepiece, black/white flips, random dither, and a 60 % brightness threshold.
- Where the time goes: kp_live waits for **whole pictures** (§1.1), and the chain then adds encode, transfer and
  decode. **Lesson: whole-frame hand-off is the 40 ms problem; strips plus a direct display are the fix.**

### 1.7 fpv-viewer-rs and fpv-drone-analog-rs (isaacbentley), the "orecchiette" crate (GPL-3.0, portable)

- <https://github.com/isaacbentley/fpv-viewer-rs>: the README says GPL-3.0-or-later. It is a desktop viewer for
  SoapySDR (HackRF, USRP, LimeSDR) and Aaronia.
  - Its decoder is the crate `orecchiette-fpv-drone-analog-rs`, which **is** <https://github.com/isaacbentley/fpv-drone-analog-rs>
    (tag v0.10.0; the manifest says the code "now lives on in Specola") —
    [Cargo.toml](https://raw.githubusercontent.com/isaacbentley/fpv-viewer-rs/HEAD/Cargo.toml).
  - The LICENSE text is GPL-3.0.
  - This resolves the two "see repos" entries in our `THIRD_PARTY.md`.
- [`DESIGN.md`](https://raw.githubusercontent.com/isaacbentley/fpv-drone-analog-rs/HEAD/DESIGN.md):
  - **DDC**: NCO plus a 63-tap Blackman-windowed sinc, then decimation.
  - **Discriminator**: exact `arg(z[n]·conj(z[n−1]))` ([`src/demod.rs`](https://raw.githubusercontent.com/isaacbentley/fpv-drone-analog-rs/HEAD/src/demod.rs)
    `fm_demod`).
  - **`PllFmDemod`**: a second-order PI loop with `wn = 2π·BW/fs` capped at 0.5, `zeta = 1/√2`, `kp = 2ζwn`,
    `ki = wn²`. The authors' own numbers: it gains +6–8 dB of demod MSE at 25 MS/s, but **"At 15.36 MSPS it cannot
    track a 5 MHz deviation, so the discriminator stays the default."** That is our rate, so this is a dead end for
    us.
  - **Deemphasis**: one pole, τ = 0.15 µs by default. The doc says the old 0.75 µs default "removed most of the
    picture's detail".
  - **Matched-filter H-sync** against a zero-mean template.
  - **Line-locked clock**: an OLS fit of the line period over the field's sync positions, then reweighting that drops
    residuals above 3× the MAD and refits.
  - **Time-base correction**: Catmull-Rom.
  - **Smart dropout concealment**: the spatial mean of neighbouring good lines blended with the previous field's
    pixel.
- **Latency**:
  - [`src/decode.rs`](https://raw.githubusercontent.com/isaacbentley/fpv-drone-analog-rs/HEAD/src/decode.rs)
    `StreamingFpvDecoder::next_field_into` emits **whole fields only** and does nothing until
    `min_samples_per_field` (about 262 lines) is buffered. Computed: at least one field (about 16.7 ms) plus
    processing.
  - The viewer README says `--temporal-window 5` gives about +7 dB "at about 83 ms latency". Claimed; no method
    given.
  - **It is a robustness reference, not a latency reference.**
- [`src/timing.rs`](https://raw.githubusercontent.com/isaacbentley/fpv-drone-analog-rs/HEAD/src/timing.rs)
  `TimingTracker`: coasts at most `EXPERIMENTAL_MAX_COASTED_VBI_FIELDS = 3` fields, with uncertainty growing by
  `field_duration·50e-6` per coasted field.

### 1.8 SDRangel ATV demodulator (f4exb) (GPL-3.0, portable)

- <https://github.com/f4exb/sdrangel>, LICENSE GPL-3.0.
- [`plugins/channelrx/demodatv/atvdemodsink.cpp`](https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/atvdemodsink.cpp)
  `demod()`:
  - FM1 and FM2 are atan-free differential discriminators on normalised I/Q.
  - FM3 is `phaseDiscriminatorDelta`.
  - The sync pre-filter is a boxcar one colour-subcarrier period long, so saturated colours do not trip the slicer.
- [`atvdemodsink.h`](https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/atvdemodsink.h)
  `processSample()` is a **per-sample state machine**:
  - **Every sample is written straight into the screen buffer** at `m_sampleOffset − m_numberSamplesPerHSync`.
    There is no line buffer for grey video, so line latency is zero.
  - H-sync candidate: a falling edge near the expected position with a **sub-sample crossing**
    `(sample − level)/(prevSample − sample)`. It is confirmed after `m_numberSamplesPerHSyncMin` samples below the
    level and rejected after half that many above.
  - Correction gain is 0.2 ("slow sync"). **After 4 errors** the full shift is applied ("fast sync").
  - Fractional line length (`m_samplesPerLineFrac`) avoids drift.
  - V-sync: count the samples below the level in a window over each line (`m_vSyncDetectThreshold` = 50 %). Field
    parity comes from a second window (75 % and 25 % thresholds).
  - The screen swaps per frame (`swapBuffers()`), so the GUI shows whole frames.
- Sample-rate guidance in the [readme](https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/readme.md):
  FM colour about 9 MS/s for NTSC and 11 MS/s for PAL. No latency figure is published.

### 1.9 sigutils `tvproc` (BatchDrake, the core of SigDigger's TV inspector) (portable)

- <https://github.com/BatchDrake/sigutils>. The repo LICENSE is GPL-3.0; the file header of `tvproc.c` says LGPL-3.0.
- [`src/sigutils/tvproc.c`](https://raw.githubusercontent.com/BatchDrake/sigutils/master/src/sigutils/tvproc.c),
  per sample, `su_tv_processor_feed`:
  - **Pulse filter**: one pole, `pulse_x += pulse_alpha·(x − pulse_x)` with τ = hsync_len/5.
  - **Line AGC**: the per-line maximum of `pulse_x`.
  - **`sync_feed` slicer**: no hysteresis. The author's code has this weakness.
  - **`do_hsync`, a two-speed H PLL**: fast track with τ = 9.5 lines until the error is below `hsync_min_err` (0.5 %
    of a line), then slow track with τ = 1000 lines. It returns to SEARCH above 1 %, and above 25 % (`huge_err`) it
    stops slow tracking.
  - **`do_vsync`**: counts pulses near `vsync_len` that sit about half a line off the H grid. When the count reaches
    `vsync_odd_trigger` (6 for NTSC, 5 for PAL), the processor jumps to the last line of the field.
  - **`swap_field`**: field lines = `frame_lines/2 + parity`, which is **exact 262/263**.
  - **`frame_feed`** writes each sample split between two pixels (`beta` = fractional position).
  - It also has a pulse finder with a matched IIR correlator (`su_pulse_finder_feed`).

### 1.10 C5VRX (Twotoz): demodulation in fixed-function hardware, CVBS out (GPL-3.0, portable)

- <https://github.com/Twotoz/C5VRX>, LICENSE GPL-3.0; the README says GPL-3.0-only. Press:
  [circuitdigest](https://circuitdigest.com/news/seven-resistors-and-an-esp32-c5-this-open-source-fpv-receiver-uses-the-wi-fi-radio-to-catch-analog-drone-video).
- An ESP32-C5 Wi-Fi radio: the `MODEM_DIAG` tap gives **4-bit I and 4-bit Q at 40 MS/s** → the **BitScrambler**
  peripheral runs a LUT-driven phase tracker → a 6-bit resistor DAC outputs CVBS. "No CPU sample loop"
  ([docs/P64.md](https://raw.githubusercontent.com/Twotoz/C5VRX/HEAD/docs/P64.md)).
- `main/d32.bsasm` is a generated LUT program (16-bit entries hold the DAC code, the next state and a token).
- [docs/FINDINGS.md](https://raw.githubusercontent.com/Twotoz/C5VRX/HEAD/docs/FINDINGS.md):
  - **D32-R2 uses "the phase difference of successive samples in 32 sectors".** Its click suppression moves the
    state only 0.7 of the way when a phase step falls **outside −110..+135° per 50 ns**. That is an asymmetric
    window: steps no video carrier can make.
  - **Overload**: "overshoot radius 8 cells drops SINAD to 2–5 dB, 10 cells loses line lock from ~6 dB C/N".
    Gain-step storms (G83→G68 in 100 ms, 14–38 % of samples clipped) cost picture, and "a gain write costs about
    7 ms of picture".
- There is no sync processing on the device ("the external device owns sync recovery"), and the operator removed
  the sync flywheel.
- **Latency**: no number is published. The demodulator is a hardware pipeline, so its delay is µs-scale. This is
  inferred, not measured.

### 1.11 Background and dead ends

- PySDR, analog FPV chapter: <https://pysdr.org/content/fpv_video.html> (CC BY-NC-SA 4.0). It uses
  `np.angle(x[1:]*np.conj(x[:-1]))` and a 301-tap FIR, resamples to 508 samples per line, and has **no sync
  detection** (the offset is hard-coded). Offline only.
- BatchDrake "NTSC-I": <https://batchdrake.github.io/ntsc-i>, and the SigDigger symbol-stream article:
  <https://www.rtl-sdr.com/decoding-5ghz-ntsc-video-from-drones-with-a-hackrf-dragonos-and-sigdigger/>. No sync;
  manual alignment.
- PortaPack "Analog TV Receiver": <https://github.com/eried/portapack-mayhem/wiki/Analog-TV-Receiver>. AM only, no H or
  V sync (per the search summary of the wiki).
- GNU Radio: no maintained `gr-atv` exists. gr-video-analog (2007,
  <https://lists.nongnu.org/archive/html/discuss-gnuradio/2007-02/msg00363.html>) and the RTL-SDR GNU Radio NTSC
  tutorial (<https://www.rtl-sdr.com/receiving-ntsc-analogue-tv-gnu-radio/>; the author "couldn't get proper vertical
  sync") are not useful.
- FPGA: I found **no open-source FPGA FM-video demodulator**. C5VRX's BitScrambler LUT is the closest "hardware"
  demodulator. It also has an unfinished `hardware_experiments/fpga_iq/` for a Tang Primer 25K.
- Visor Analog: closed. About 20 ms average, measured by Oscar Liang with a method described in a separate guide;
  developer-claimed lows of 12 and 8 ms; "latency variation ... increases as the signal weakens"
  (<https://oscarliang.com/dji-goggles-3-visor-analog-review/>).

---

## 2. What latency real projects reach, and where it comes from

| Project | Output granularity | Display path | Latency | Kind |
|---|---|---|---|---|
| fpvDROID | 32-line strips | front buffer, vsync off, 120 Hz | **13 ms first change, 22 ms half picture**, glass-to-screen incl. camera and VTX | measured, author, 240 fps camera, LED |
| fpvDROID | same | front buffer vs compositor | top line on screen **5 ms** vs 34 ms after the adapter | measured, app's stage timestamps |
| kepyur | 32-line strips | EGL single buffer | stage sum 8.1 ms with whole fields (`kp_sim`); field term 7.9 → 1.0 ms with strips | computed and measured, author |
| kepyur HDZero | strips | Quest layer posts | about 13 ms | app readout, author |
| PlayRX | every 8 lines (0.5 ms) | D3D11 flip, tearing, max 1 frame | none published (has `age_ms`) | – |
| Visor (closed, G3 internal) | ? | ? | about 20 ms avg, lows 8–12 ms, worse when the signal is weak | measured by Oscar Liang; lows claimed by developer |
| goggles3-analog | whole pictures → x264 | goggles HW decoder | **46.6 ms median** glass-to-glass | measured, author, loop test |
| fpv-drone-analog-rs | whole fields | minifb window | ≥ 1 field (16.7 ms) + processing; temporal NR about 83 ms | computed from code; 83 ms claimed |
| SDRangel ATV | per sample into the screen buffer | Qt GL, frame swap | not published | – |
| C5VRX | sample stream | CVBS DAC → analog goggles | µs-scale DSP, not published | inferred |
| Analog goggles (yardstick) | – | – | 16–30 ms half-frame | measured, unmanned.tech / oscarliang (our earlier note) |

**Where the time goes, in every project that published a breakdown:**
1. Waiting for a whole field before display: 7.9 ms on average for NTSC (kepyur). Strips remove it.
2. The compositor or presentation queue: +29 ms on Android (fpvDROID: 34 against 5 ms). Front-buffer or
   tearing-present paths remove it.
3. Display scan-out: 0 to 1 refresh (0–8.3 ms at 120 Hz). fpvDROID keeps the panel at its maximum Hz to shrink
   this.
4. The receiver and demodulator: sub-ms when streamed in 0.2 ms banks (kepyur `kp_sim`: 0.15 ms total for the usb,
   demod, queue and decode stages).
5. Whole-frame encode and transfer: about 40 ms in goggles3-analog. Avoid it.

**On "5 ms glass-to-glass":** both metrics above ("first change" and "half the picture changed") differ by about half
a field, 8.3 ms. That gap is inherent to scanned analog video, and analog goggles have it too. The 5 ms dream can
only ever refer to the **first-change** metric. The fpvDROID numbers show the scale: 13 ms first change at 120 Hz,
with a phone camera and VTX in front.

---

## 3. The best streaming line-decoder architecture for us

Ideas come from kepyur and fpvDROID (described, not copied). Portable code fragments may come from SDRangel and
sigutils. Parameters are from the cited files; parameter values are facts, not copyrighted text.

### 3.1 M7 (AP hook, `s2_ap_hook.c`): stream, do not snapshot

1. **Ring position.** Read behind the DMA write pointer (`REG32(base+0x5c)`, already used in `run_iq_demod_s8`)
   with a fixed lag of 0.25–0.5 ms. Do not "jump forward to 1/4 ring" silently. Today, when the producer has lapped
   by more than 75 %, `run_iq_demod_s8` resets `have_prev` and the host never learns about it.
2. **Chunk framing, after wifi-sdr `stream8822b.S` and `stream88xx.cpp`.** Put a 16–32-byte header on every 4–8 KB
   output chunk. Fields: `magic`, `seq`, the 64-bit **global sample index** of the chunk's first sample, the ring
   offset, the write pointer at ship time, the M7 tick or DWT cycle counter, and flags (lapped, gap, gain change,
   format). The host checks continuity per sequence number and per sample index, exactly as `Stream8822b::run`
   checks `stamp[0] != seq`.
3. **Staleness sentinel.** After shipping a region, write a sentinel into its last word. In the raw zero-copy mode
   (`run_iq_stream_raw`), a host that sees the sentinel knows the data was shipped before the DMA wrote it. This also
   exposes the **foreign producer**: a block that is neither ours nor the sentinel is foreign.
4. **Global sample counter.** Count ring revolutions in the hook task (poll at least every ≤ 5 ms; the ring wraps
   every ~16 ms in pair mode at 15.36 MS/s). `sample_index = wraps·ring_len/8 + wr_off/8`. This also enables the
   interim snapshot fix in §4.2.
5. **Discriminator on the M7.** Send int8 Δφ, 127 codes = π, which is the existing FM-S8 contract.
   - Two antennas: the sums of the per-antenna cross and dot products give exactly the post-detection MRC that
     `disc_mrc4` computes. **Better**: weight with **block-smoothed** SNRs as kepyur does, instead of the
     instantaneous |x|². See §4.1.
   - Today's `odji_fm_s8_phase` (`fm_s8_ap.h`) does **a 32-bit integer division per sample**, and the sample loop
     reads **uncached SHARERAM with volatile 32-bit loads**. The comment in `run_iq_stream_raw` names an
     "~8.2 MB/s uncached AXI packing ceiling". That explains the measured 4.1 MB/s of the on-AP demod.
   - Fix A: give MPU region R12 a cacheable attribute (write-through, read-allocate), and invalidate the D-cache by
     address for each chunk before reading it. Both are RAM-only and volatile.
   - Fix B: copy each chunk into DTCM with a DMA engine first.
   - Fix C: replace the division with CLZ normalisation plus a reciprocal or 2-D atan LUT, or use the FPU polynomial
     if the M7 has an FPU.
   - C5VRX shows a LUT-only phase-step demodulator is good enough for picture (D32: colour noise 1.80 IRE, against
     1.37 for an offline float discriminator).
6. **2:1 decimation** to 7.68 MS/s int8 (7.7 MB/s), or 15.36 MS/s int8 (15.4 MB/s). Both fit what USB has shown
   (15.8–25.5 MB/s).

### 3.2 E3T: transport

- Keep several bulk-IN requests in flight. fpvDROID keeps 256 posted, but what matters is that the queue never
  empties.
- Each request should be **small**: 4 KB at 7.68 MS/s int8 is 0.53 ms. The latency of a request is its size divided
  by the rate.
- Run the reader at `SCHED_FIFO` on a pinned A55 core; the kernel is PREEMPT_RT.
- Drop the oldest data if the decoder falls behind (kepyur `_dq` cap). Never queue more than about 2 ms.

### 3.3 E3T: the per-sample line decoder (new `cvbs_stream.c`, replacing the `cvbs_snap_decode_i16` call in `snap_process`)

State: `line_start` (double, in samples), `T` (line period), `hs_len`, the tip and blank levels, `line_in_field`,
the field rhythm, and the hold or fold buffer.

1. **Click handling.** Replace the fixed `|d| > 2.6 rad` clamp in `cvbs_snap` with an **asymmetric window** taken
   from the tracked levels: `[tip − 0.35·depth, white + 0.35·depth]`, which follows C5VRX D32's "impossible steps".
   Hold the last good value or move only 0.7 of the way, and keep the per-line click count for the existing line
   gate.
2. **Sync path.** A 1 MHz one-pole low-pass (sigutils τ = hsync_len/5, or kepyur's 1 MHz) plus a branch-free
   3-point median (kepyur). Slice at mid-way between tip and blank, which `cvbs_snap` already does
   (`thr = 0.5·(tip+blank)`).
3. **H-sync PLL** (kepyur `on_hsync`, SDRangel `processSample`, sigutils `do_hsync`):
   - Accept a pulse of 3.0–6.5 µs within ±0.08·T of `pred = line_start + T`.
   - Use the sub-sample crossing (the interpolation already in `cvbs_snap` `detect_pulses`).
   - If the width is odd by more than 0.1 µs, use `trailing_edge − hs_len` when it is nearer `pred`.
   - Update `ns = 0.6·at + 0.4·pred; T = 0.995·T + 0.005·(ns − line_start)`.
   - **Freewheel**: if `now > line_start + 1.08·T`, end the line at `line_start + T`.
   - **Re-phase** after 6 strays and 4 misses.
4. **Levels.** Measure on locked lines only: the tip at 1.2, 2.4 and 3.6 µs and the porch at 5.8, 7.0 and 8.2 µs
   after the edge. Follow at 1/64 per line, and jump after 3 agreeing lines that are off by more than 1/4 of the
   depth (kepyur `sync_levels.h`). Today's `cvbs_snap` uses 1.0–3.5 µs and 5.6–8.6 µs per snapshot. Note kepyur's
   remark that some cameras start the picture before 8.6 µs.
5. **Vertical sync.**
   - Classify each half line by its mean level: six tip-like half lines bracketed by blank-like ones is NTSC
     V-sync. This is kepyur `VertSync`, and it works below the noise depth.
   - Broad-pulse run length is the fast path.
   - Parity comes from the broad-pulse start phase against the line grid: `ph -= floor(ph+0.25)`, field 0 if
     `|ph| < 0.25`.
   - Field length is exactly 262 or 263 lines (sigutils `swap_field`).
6. **Field flywheel** (kepyur `FieldRhythm`): predict the next field start from the learned step. Start the field
   `kNear = 2` lines after it was due if no V-sync is seen, and accept a different rhythm after 3 disagreements.
7. **Weak signal** (kepyur `LineHold` and `Fold`): if fewer than 32 of the last 64 lines found their H-sync, steer
   the grid by a 64-line leaky mean of the sync path around the expected edge, at 1/16 per update.
8. **Emit the line.** As soon as `line_start + 9.5 µs + 52.6 µs + filter half-width` has arrived, resample to output
   pixels: the existing boxcar luma low-pass, the half-subcarrier chroma notch, and linear interpolation from
   `cvbs_snap` all carry over. Then **write the row straight into the display buffer**, at row
   `line_in_field − 17`, or 22 for PAL. Per-line latency is about 64 µs plus the filter delay.
9. **Flush.** Every 8–16 rows (0.5–1 ms; PlayRX uses 8 lines), make the rows visible to the LCDC: a cache clean, or
   writing through a write-combined mapping. With timestamps, record `age = now − t_sample(first row)`, as PlayRX
   does with `age_ms`.

### 3.4 Display: write into the scanned buffer, and accept tearing

- This is the equivalent of kepyur's `front_buffer.h` and fpvDROID's "direct path", which measured 34 → 5 ms on
  Android.
- On our goggles: obtain an LCDC plane buffer (`gfx0` or the separate `video` plane) through `/dev/dji_display` and
  ION. Push it once, then **write rows into it in place** while it is being scanned. No file write, no
  `mod_sdr_view.so` poll, no `liblw_compositor` frame.
- Expected added latency: about 5 ms on average for scan-out at 100 Hz (0–10 ms), plus whatever the Pixelworks Iris
  adds (unknown, Q5 in our notes).
- Keep **100 Hz** (fpvDROID's "Max screen Hz on") until genlock to 59.94 Hz with `iris_cfg_seeya_fhd_60fps_video`
  works (Q6). Beam racing is a research item.

### 3.5 Expected budget, our hardware, streaming architecture

| Stage | ms | basis |
|---|---|---|
| Wait in the ring (chunk lag) | 0.25–0.5 | §3.1 |
| M7 discriminator | ≤ 0.1 per chunk | needs Fix A, B or C |
| USB transfer + host stack | 0.2–0.5 | 4 KB request |
| E3T line decode + render | ≤ 0.1 per line | `cvbs_snap` costs 17–21 ms per 168k samples, about 0.12 µs per sample, i.e. 0.12 ms per line before streaming optimisations |
| Strip flush | 0–1 | 8–16 rows |
| Scan-out at 100 Hz | 0–10, avg 5 | |
| Iris | 0 or +10? | unknown, Q5 |
| **Total added RF → photon** | **about 2–12, avg about 6–7** (if Iris adds nothing) | |

The ≤ 10 ms normal goal (camera included) is realistic with a fast camera. Today we are at about 110–140 ms.

---

## 4. Our two open picture problems, seen through the prior art

### 4.1 Herringbone in two-antenna MRC only (problem a)

1. **Skew can make combining worse than either antenna alone.** That is kepyur's recorded experience: "a 6-sample
   delay made the combined result worse than either antenna alone" (`combine.h`, `kLeadNs`). wifi-sdr measured
   146 ns and 370–400 ns leads between paths on other chips. **Measure our RXDFE inter-antenna skew**: offline,
   cross-correlate the two per-antenna discriminator outputs from one pair snapshot, find the peak lag, and refine it
   with a parabolic fit. One sample is 65 ns at 15.36 MS/s.
2. **Instantaneous power weights.** `disc_mrc4` weights each antenna by its instantaneous |x|². kepyur weights by
   block-smoothed SNR (1024-sample blocks, α = 0.25) and ramps the weights linearly. Under ADC clipping at ±2047, |x|²
   depends on the carrier phase (a squircle instead of a circle), so the instantaneous weights oscillate with the
   carrier. With any skew or distortion difference between the antennas, that turns into texture.
   - **Test**: normalise each product to unit magnitude and weight by block SNR,
     `arg(wa·p_a/|p_a| + wb·p_b/|p_b|)`.
   - Also try kepyur's **select mode**: switch per 1024-sample block with 1.5 dB hysteresis. The working copy now has
     a per-snapshot switch, `lane_quality` / `CVBS_SNAP_LANE_DIV`.
3. **Overload confound.** C5VRX measured that overload destroys FM demodulation (§1.10). Before blaming MRC, count
   the clipped samples per row (|I| or |Q| ≥ 2047), and decode **the same pair snapshot** three ways: A-only,
   B-only and MRC. That separates level from algorithm in one offline run.
4. **Row placement.** The "mostly lower half" pattern matches the rows that `cvbs_snap` places *before* the first
   broad pulse, by extrapolating `+262.5` lines. Rounding near .5 scatters lines over two rows (jagged edges). The
   working copy now has an `lnfrac` de-bias for this. The prior-art method is explicit parity from the broad-pulse
   phase against the H grid, and exact 262 or 263 lines (kepyur `close_line`, sigutils `swap_field`). Cross-check
   `lnfrac` against it.

### 4.2 About a third of snapshots have no V-sync (problem b): geometry, not noise

- The foreign producer owns `[0x28000, 0xA0000)` of the 0x1E8000-byte ring. That leaves `0x148000` bytes = 167,936
  eight-byte steps = **10.93 ms** of contiguous data, exactly our "168k-sample snapshot".
- An NTSC field lasts 16.68 ms. The chance that a 10.93 ms window contains the broad-pulse group (about 0.2 ms) is
  (10.93 − 0.2)/16.68 ≈ **64 %**. So about **36 %** of snapshots **cannot** contain a V-sync, which matches the
  observed "~1/3".
- Fixes, in order of value:
  1. Streaming with the field flywheel (§3.3). The problem disappears.
  2. **Interim, still on snapshots: a cross-snapshot flywheel.** Stamp each snapshot with its global sample index
     (§3.1 item 4). The line grid then carries across the gap: `line(t) = line(t0) + (t − t0)/L mod 262.5`.
     - L is measured inside each snapshot from about 170 H pulses with sub-sample edges. With σ_edge ≈ 0.1 sample
       and N = 170, σ_L is about 1.6e-4 samples. Over a 120 ms gap (about 1,900 lines) the accumulated error is
       about 0.3 samples, far below the half-line (488 samples) that would confuse the line count.
     - This is kepyur's `FieldRhythm` idea applied across gaps, and wifi-sdr's stamp idea applied to snapshots.
  3. A ring region of 17 ms or more (≥ 2.1 MB in pair mode, outside the foreign window), so every snapshot holds a
     field.
- Within a snapshot, V-sync detection by half-line **levels** (kepyur `VertSync`) is more robust in noise than
  `classify()`'s pulse widths ≥ 18 µs, because clicks break long pulses apart.

---

## 5. Licence map

| Project | Licence (from LICENSE / README) | May we port code into AGPL-3.0? |
|---|---|---|
| kepyur | GPL-2.0 (wifi-sdr GPL-2.0-only) | **No, ideas only** |
| fpvDROID, PlayRX, FPV-PitScope | GPL-2.0 | **No, ideas only** |
| wifi-sdr, devourer | GPL-2.0-only | **No, ideas only** |
| goggles3-analog | AGPL-3.0 (its kepyur patch GPL-2.0-only) | yes, the Swift part |
| fpv-viewer-rs, fpv-drone-analog-rs | GPL-3.0(-or-later) | yes, with attribution |
| SDRangel | GPL-3.0 | yes, with attribution |
| sigutils tvproc.c | LGPL-3.0 header, GPL-3.0 repo | yes, with attribution |
| C5VRX | GPL-3.0(-only) | yes, with attribution (GPLv3 §13 allows combining with AGPLv3) |
| PySDR | CC BY-NC-SA 4.0 (text) | no (NC); ideas only |
| Visor | closed | ideas from public descriptions only |

---

## 6. Sources (all read on 2026-12-08)

- kepyur: https://github.com/gilankpam/kepyur ; https://raw.githubusercontent.com/gilankpam/kepyur/main/README.md ;
  https://raw.githubusercontent.com/gilankpam/kepyur/main/docs/DEVELOPMENT.md ;
  https://raw.githubusercontent.com/gilankpam/kepyur/main/LICENSE ; code: native/dsp/{demod.cpp, combine.cpp,
  combine.h, video.h, video.cpp, fold.h, line_hold.h, sync_levels.h, vert_sync.h, field_rhythm.h, line_draw.h},
  native/radio/watch_analog.cpp, native/jni/front_buffer.h, native/tools/kp_live.cpp (raw.githubusercontent.com paths
  as linked above); tree: https://api.github.com/repos/gilankpam/kepyur/git/trees/main?recursive=1
- fpvDROID: https://github.com/Auburn/fpvDROID ; https://raw.githubusercontent.com/Auburn/fpvDROID/main/README.md ;
  https://raw.githubusercontent.com/Auburn/fpvDROID/main/docs/development.md
- PlayRX: https://github.com/scerstt/PlayRX ; https://raw.githubusercontent.com/scerstt/PlayRX/HEAD/src/lowlat/lowlat_win.cpp
- FPV-PitScope: https://github.com/Pwn3dP4nd4/FPV-PitScope
- wifi-sdr: https://github.com/snokvist/wifi-sdr ; https://github.com/gilankpam/wifi-sdr ;
  https://raw.githubusercontent.com/snokvist/wifi-sdr/HEAD/src/fw/stream8822b.S ;
  https://raw.githubusercontent.com/snokvist/wifi-sdr/HEAD/src/stream88xx.cpp ; devourer https://github.com/OpenIPC/devourer
- goggles3-analog: https://github.com/juliensnz/goggles3-analog
- fpv-viewer-rs: https://github.com/isaacbentley/fpv-viewer-rs ; https://raw.githubusercontent.com/isaacbentley/fpv-viewer-rs/HEAD/Cargo.toml
- fpv-drone-analog-rs: https://github.com/isaacbentley/fpv-drone-analog-rs ;
  https://raw.githubusercontent.com/isaacbentley/fpv-drone-analog-rs/HEAD/DESIGN.md ; .../src/demod.rs ;
  .../src/decode.rs ; .../src/timing.rs ; .../LICENSE
- SDRangel: https://github.com/f4exb/sdrangel ;
  https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/atvdemodsink.cpp ;
  .../atvdemodsink.h ; .../readme.md ; https://raw.githubusercontent.com/f4exb/sdrangel/master/LICENSE
- sigutils: https://github.com/BatchDrake/sigutils ; https://raw.githubusercontent.com/BatchDrake/sigutils/master/src/sigutils/tvproc.c ;
  https://raw.githubusercontent.com/BatchDrake/sigutils/master/LICENSE
- C5VRX: https://github.com/Twotoz/C5VRX ; https://raw.githubusercontent.com/Twotoz/C5VRX/HEAD/docs/P64.md ;
  https://raw.githubusercontent.com/Twotoz/C5VRX/HEAD/docs/FINDINGS.md ; https://raw.githubusercontent.com/Twotoz/C5VRX/HEAD/main/d32.bsasm ;
  https://raw.githubusercontent.com/Twotoz/C5VRX/HEAD/main/picture_sync.h ; https://raw.githubusercontent.com/Twotoz/C5VRX/HEAD/LICENSE ;
  https://circuitdigest.com/news/seven-resistors-and-an-esp32-c5-this-open-source-fpv-receiver-uses-the-wi-fi-radio-to-catch-analog-drone-video
- Visor: https://oscarliang.com/dji-goggles-3-visor-analog-review/
- PySDR: https://pysdr.org/content/fpv_video.html ; BatchDrake: https://batchdrake.github.io/ntsc-i ;
  https://www.rtl-sdr.com/decoding-5ghz-ntsc-video-from-drones-with-a-hackrf-dragonos-and-sigdigger/ ;
  PortaPack: https://github.com/eried/portapack-mayhem/wiki/Analog-TV-Receiver ;
  GNU Radio: https://www.rtl-sdr.com/receiving-ntsc-analogue-tv-gnu-radio/ ;
  https://lists.nongnu.org/archive/html/discuss-gnuradio/2007-02/msg00363.html
