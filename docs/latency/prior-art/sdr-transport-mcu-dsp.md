# Lane: sdr-transport-mcu-dsp — moving and demodulating samples with minimal latency

> **Paths.** This report was written on the lead's machine. Repo paths are given relative to the repo root.
> `<opendji>/` is an OpenDJI working tree with our patch applied (`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`).
> `<captures>/` holds recorded I/Q files (tens of MB each, not in git; ask in Discussions if you want them).
> `<lead-scratch>/` holds disassembly and string dumps of DJI binaries: kept local on purpose, never published.
> `<natartos>/` is the natartos repo (see `THIRD_PARTY.md`).


Date: 2026-12-08. Author: Claude Opus 5.5 (prior-art lane). Scope: how real projects move SDR samples over USB and
demodulate FM on MCUs/CPUs with low latency, and what that means for a continuous IQ→phase stream from the
Sparrow2 AP Cortex-M7 to the E3T. Nothing was run on the goggles. Every number is marked **measured** (by whom, how)
or **claimed** or **derived** (my arithmetic from the cited constants).

Work files written in this lane (host only, nothing touches the goggles):

- `docs/latency/prior-art/kernel/fm_mrc_lut.h`: proposed M7 discriminator kernel (AGPL-3.0, clean-room).
- `docs/latency/prior-art/kernel/test_fm_mrc_lut.c` + `build_test.bat`: host accuracy test against float
  atan2 and our current `fm_s8_ap.h` (MSVC 2019 Build Tools on the laptop).

---

## 0. Short answer to the owner's question

Yes, other open projects solved **parts** of this, and their solutions transfer directly:

1. **Transport latency is set by the chunk size, not the link.** Every SDR library that streams over USB has the same
   knob: how many bytes must collect before a transfer completes. Throughput-oriented defaults are large
   (librtlsdr 15 × 256 KiB, libhackrf 4 × 256 KiB, libairspy 16 × 256 KiB); latency-oriented designs use small fixed
   packets (LimeSuite: 4 KiB FPGA packets, batch size driven by a `performanceLatency` knob; HackRF firmware: 16 KiB
   device-side transfers fed from a ring with free-running counters). With our int8 phase stream at 7.7–15.4 MB/s, an
   8 KiB chunk is 0.5–1.1 ms. Our current streaming code uses 64 KiB host URBs, which alone would add 4.3–8.5 ms.
2. **The demodulator that wins in hardware is "angle of the conjugate product, by table".** FPGA comparison work
   (Rice/Padilla/Nelson, MILCOM 2009) found the arctangent-differentiator the best feed-forward FM demodulator;
   dump978 does the atan2 as one table lookup per sample; an ESP32-C5 analog FPV receiver (C5VRX, GPL-3.0) does the
   whole FM demod with a 1024-entry LUT in a bit-manipulation engine at 40 MS/s with the CPU out of the sample path.
   I wrote and host-tested the M7 version for our two-antenna MRC: 4 DSP instructions for the MRC sum, one CLZ, one
   table load, no division. Accuracy is within 0.1–1.0 dB of float atan2 (64 KiB table) and it is 1.1–3.3 dB better
   than the current single-antenna `fm_s8_ap.h` (2.0–2.3 dB at equal antenna levels) in a host simulation (section 5).
3. **The real wall on our hardware is probably not USB and not maths, but how fast the M7 reads SHARERAM.** Our own
   numbers (4.1 MB/s on-AP demod, ~8.2 MB/s int8 repack, 15.8–25.5 MB/s raw, ~22 MB/s snapshot readout) are all
   consistent with roughly 8 M uncached 32-bit reads per second. A full-rate two-antenna stream needs 30.7 M words/s.
   Vendors (ST AN4891, NXP) say the same about Cortex-M7: data behind the AXI master must be cached (bursts) or moved
   into TCM by DMA. This is the first thing to measure (section 6, M0–M5), before any port.

Nobody publishes exactly our chain (internal SDR → M7 → USB 3 → A55 → OLED). Visor Analog (closed) does it but
publishes no transport details. So the plan is: borrow the transport pattern (HackRF/LimeSuite), the demod pattern
(dump978/C5VRX/FPGA), the cache/DMA pattern (ST/NXP), and measure each prerequisite on the M7 first.

---

## 1. What our code does today (read from source)

| Item | File / function | What it does | Consequence |
|---|---|---|---|
| SHARERAM mapping | `<opendji>/s2_ap_hook.c` `map_shareram_mpu_r12()` | MPU R12, `RASR = 0x1308002b`: XN=1, AP=3, **TEX=001 C=0 B=0** (Normal, non-cacheable), 4 MiB at 0x73000000. The comment in the code says "TEX=0", but bit 19 is set, so it is TEX=001. | Every load of the I/Q ring is a single uncached AXI read. |
| On-AP demod | `s2_ap_hook.c` `run_iq_demod_s8()` + `fm_s8_ap.h` `odji_fm_s8_phase()` | One `volatile` 32-bit load per sample, then atan2 via abs (64-bit negate), a normalising `while` loop, a **UDIV**, a 256-entry atan LUT and branches. Polls with `VTASK_DELAY(1)`. Sends up to 64 KiB per `DEV_WRITE`. | **Measured** 4.1 MB/s (= 4.1 MS/s) by our laptop tester (docs/latency/README.md). Needed: 15.36 MS/s. |
| int8 I/Q stream | `run_iq_stream_i8()` | 2:1 boxcar on **I/Q before the discriminator**, saturates to int8. | Comment in `run_iq_stream_raw()` mentions a "~8.2 MB/s uncached AXI packing ceiling" (source of that number not recorded). Decimating I/Q before the discriminator folds the FM signal (section 7, dead ends). |
| Raw stream | `run_iq_stream_raw()` | Hands 64 KiB ring slices straight to `DEV_WRITE` (no CPU copy by us). | **Measured** 15.8–25.5 MB/s "with gaps" (docs/latency/README.md). |
| USB write | `usb_send_all()` | Blocking `DEV_WRITE` in ≤ 64 KiB pieces, retry with `VTASK_DELAY(1)`. | One transfer in flight; no overlap of DSP and USB. |
| Host side | `<opendji>/s2_usb3_ctl.c` `streamraw` | usbfs `USBDEVFS_SUBMITURB`, `RAW_ASYNC_URBS 8`, `RAW_URB_CHUNK 65536`. | Good pattern (async queue), but each URB completes only after 64 KiB unless the device sends a short packet. |
| Daemon | `<opendji>/s2_sdr_daemon.c` | Snapshot loop: `CMD_IQ_CAPTURE` then `USBDEVFS_BULK` (synchronous) reads. | **Measured** ~2 MB in ~90 ms; ~5 updates/s, ~110–140 ms behind. |

Derived inference (not yet measured): all four AP-side rates above sit near the same ceiling of roughly 8 M uncached
word reads per second (≈ 120 ns each). If `DEV_WRITE` copies from the source buffer, or if anything else reads
SHARERAM with the CPU, that ceiling also explains the "USB" numbers. Test M4 in section 6 separates the two causes with
one existing command (`CMD_BENCH_TX` already takes a source address).

---

## 2. Transport prior art (code read)

| Project (license) | Code read | Buffering it uses | What it costs in latency (derived unless marked) |
|---|---|---|---|
| **librtlsdr** (GPL-2.0-or-later, header of `librtlsdr.c`) | [librtlsdr.c](https://github.com/osmocom/rtl-sdr/blob/master/src/librtlsdr.c): `DEFAULT_BUF_NUMBER 15`, `DEFAULT_BUF_LENGTH (16*32*512)` = 256 KiB, `_rtlsdr_alloc_async_buffers()` uses `libusb_dev_mem_alloc()` (usbfs mmap zero-copy) with a check that the buffer comes back zeroed (kernel bug guard) and a `malloc` fallback; `rtlsdr_read_async()` requires `buf_len % 512 == 0`, `BULK_TIMEOUT 0`, `_libusb_callback()` resubmits each transfer from the callback. | 15 × 256 KiB queued. | At 2.4 MS/s × 2 B = 4.8 MB/s one transfer is 55 ms. Built for throughput. |
| **rtl_fm** (GPL-2.0-or-later) | [rtl_fm.c](https://github.com/osmocom/rtl-sdr/blob/master/src/rtl_fm.c): `dongle_thread_fn()` calls `rtlsdr_read_async(..., 0, s->buf_len)`; `buf_len` is never assigned ([Debian copy](https://sources.debian.org/src/rtl-sdr/2.0.2-2/src/rtl_fm.c)), so the library defaults apply. | Same 15 × 256 KiB. | Same 55 ms per transfer. Shows that even a "real-time" FM tool kept the throughput defaults. |
| **libhackrf** (BSD-3-Clause, header of `hackrf.c`) | [hackrf.c](https://github.com/greatscottgadgets/hackrf/blob/master/host/libhackrf/src/hackrf.c): `TRANSFER_COUNT 4`, `TRANSFER_BUFFER_SIZE 262144`, no setter; `transfer_threadproc()` runs `libusb_handle_events_timeout` (0.5 s timeout); callback resubmits. | 4 × 256 KiB. | At 20 MS/s × 2 B = 40 MB/s one host transfer is 6.6 ms, although the device sends 16 KiB pieces. **The host URB size, not the device chunk, sets latency.** |
| **HackRF firmware** (GPL-2.0-or-later) | [usb_api_transceiver.c](https://github.com/greatscottgadgets/hackrf/blob/master/firmware/hackrf_usb/usb_api_transceiver.c): `USB_TRANSFER_SIZE 0x4000` (16 KiB), `DMA_TRANSFER_SIZE 0x2000`; `rx_mode()` loops `start_dma_if_possible()` / `start_usb_if_possible()`; free-running counters `m0_state.m0_count`, `m4_count`, `usb_started`, `usb_completed`; schedules a USB block as soon as `dma_completed - usb_started >= USB_TRANSFER_SIZE`. [usb_queue.c](https://github.com/greatscottgadgets/hackrf/blob/master/firmware/common/usb_queue.c): `usb_transfer_schedule()` is non-blocking and **appends linked dTDs** to a running endpoint queue (`usb_endpoint_schedule_append`); completion callbacks free the slot. | Device ring, 16 KiB USB blocks, several queued. One core (M0) moves samples, the other (M4) runs USB. | 16 KiB at 40 MB/s = 0.41 ms. This is the pattern we need on the M7: counters, a ring of output chunks, USB never blocking the DSP loop. |
| **libairspy** (BSD-3-Clause) | [airspy.c](https://github.com/airspy/airspyone_host/blob/master/libairspy/src/airspy.c): `transfer_count = 16`, `buffer_size = 262144`; `airspy_set_packing()` switches to 12-bit packed transfers of `6144*24` B; `RAW_BUFFER_COUNT 8` queue between the libusb callback and `consumer_threadproc()` (pthread cond), drops when full. | 16 × 256 KiB, 8-slot consumer queue. | ~6.5 ms per transfer at ~40 MB/s. The 12-bit packing idea saves 25 % of bandwidth; our int8 phase saves 75–87 %. |
| **LimeSuite** (Apache-2.0, [COPYING](https://github.com/myriadrf/LimeSuite/blob/master/COPYING)) | [Streamer.cpp](https://github.com/myriadrf/LimeSuite/blob/master/src/protocols/Streamer.cpp) `SetupStream()`: batch = largest power of two below `(rate_MHz + 5) * performanceLatency * streamSize`; `ReceivePacketsLoop()`: `bufferSize = packetsToBatch * sizeof(FPGA_DataPacket)`, `buffersCount` transfers in flight. [dataTypes.h](https://github.com/myriadrf/LimeSuite/blob/master/src/protocols/dataTypes.h): `FPGA_DataPacket { reserved[8]; uint64_t counter; data[4080]; }`, 1020 int16 / 1360 int12 samples per packet. [ConnectionFX3.h](https://github.com/myriadrf/LimeSuite/blob/master/src/ConnectionFX3/ConnectionFX3.h): `USB_MAX_CONTEXTS = 16`. | Latency knob → 1..N packets of 4 KiB per transfer; each packet carries a **64-bit sample counter**. | Users report that forcing the latency parameter to the low end lowered round-trip latency ([myriadrf forum](https://discourse.myriadrf.org/t/minimising-round-trip-latency/2125), claimed). Precedent for small fixed packets with a counter header. |
| **libiio / PlutoSDR** (LGPL-2.1 library, GPL-2.0 tools, per [repo](https://github.com/analogdevicesinc/libiio)) | ADI [tips & tricks](https://analogdevicesinc.github.io/system-level/software/libiio/tips-tricks/): "Small buffers -> less latency but more overhead"; kernel buffer count default 4 (`iio_device_set_kernel_buffers_count()`); FIFO-like, new data is dropped if not consumed; `max_block_size` 16 MiB. | N kernel DMA blocks of user-chosen size. | Same rule, kernel side: latency = block size × blocks queued / rate. No numbers published. |
| **SoapyRTLSDR** (MIT) | [Streaming.cpp](https://sources.debian.org/src/soapyrtlsdr/0.3.3-2/Streaming.cpp): stream args `bufflen`, `buffers`, `asyncBuffs`; `rx_callback()` copies into a ring and drops on overflow. | Adds a second ring and a copy on top of librtlsdr. | Every wrapper layer adds a queue; keep ours to one. |
| **libbladeRF** (license not checked; ideas only) | [sync API docs](https://nuand.com/libbladeRF-doc/v2.6.0/sync_no_meta.html): smaller `buffer_size` lowers latency; `num_buffers` > `num_transfers`; "samples aren't sent until a full buffer is filled". | Explicit three-knob design. | Same lesson. |
| **Linux usbfs** (kernel, GPL-2.0; we use its API only) | [devio.c v5.4](https://github.com/torvalds/linux/blob/v5.4/drivers/usb/core/devio.c): `usbfs_memory_mb = 16`; `usbdev_mmap()` allocates `usb_alloc_coherent` buffers and `proc_do_submiturb()` then sets `URB_NO_TRANSFER_DMA_MAP` (zero copy); non-mmapped bulk URBs above `USB_SG_SIZE 16384` are split into SG; `async_completed()` → `wake_up(&ps->wait)` wakes `REAPURB`/`poll`. | Async URB queue, optional zero-copy. | Our E3T kernel is 5.4: mmap zero-copy is available. |
| **xHCI interrupt moderation** (kernel) | [xhci-plat.c v5.4](https://github.com/torvalds/linux/blob/v5.4/drivers/usb/host/xhci-plat.c) `xhci_plat_probe()`: `xhci->imod_interval = 40000` (ns) unless the DT sets `imod-interval-ns`. | 40 µs. | Negligible against a 0.5–1 ms chunk. Do not touch. |
| **USB 3 bulk semantics** | [Xillybus SuperSpeed tutorial](https://xillybus.com/tutorials/usb-superspeed-transfers-bursts-short-packets): "A short packet marks the end of transfer"; a host buffer larger than the data is fine when the device ends with a short packet; recommends TD lengths in multiples of 1024 B; device exits flow control with ERDY. | — | Lets the device decide chunk boundaries: a chunk whose length is not a multiple of 1024 ends with a short packet and completes the host URB immediately, whatever the URB size. |
| **Hermes-Lite 2 / HPSDR protocol 1** | [HL2 wiki](https://github.com/softerhardware/Hermes-Lite2/wiki/Protocol): continuous 1032-byte UDP packets = 8-byte header + two 512-byte frames. | Tiny fixed frames. | Another low-latency precedent: framing small enough that buffering never dominates. |

**What carries over:** (a) fixed small chunks (4–16 KiB) with a header that carries a counter (LimeSuite) and our
own timestamps; (b) at least 4 transfers queued on the host, resubmitted from the completion path (librtlsdr,
libhackrf); (c) zero-copy usbfs buffers (librtlsdr `libusb_dev_mem_alloc` ↔ kernel `usbdev_mmap`); (d) on the device,
free-running counters and a non-blocking USB queue so DSP and USB overlap (HackRF firmware); (e) end every chunk with
a short packet so host URB size stops mattering (USB 3 semantics).

---

## 3. Demodulator prior art (code read)

| Project (license) | Code read | Method | Cost / accuracy (as stated) | Fit for us |
|---|---|---|---|---|
| **rtl_fm** (GPL-2.0-or-later) | [rtl_fm.c](https://github.com/osmocom/rtl-sdr/blob/master/src/rtl_fm.c) `polar_discriminant()` (libm atan2), `fast_atan2()` (one division, octant formula), `polar_disc_lut()` (division `(cj << atan_lut_coef) / cr` + 512 KB table), `fm_demod()` | conj product → atan2 | No accuracy figures in source. Every variant divides per sample. | Division per sample is what we want to remove on the M7. |
| **CMSIS-DSP** (Apache-2.0) | [arm_atan2_q15.c](https://github.com/ARM-software/CMSIS-DSP/blob/main/Source/FastMathFunctions/arm_atan2_q15.c): `arm_atan_limited_q15()` 10-coefficient Horner polynomial, `arm_atan_q15()` octant swap with `arm_divide_q15()`, result Q2.13 | polynomial + division | No error bound in the doc comment. | Portable but slower than a table on M7 (divide + 10 MACs). Reference only. |
| **GNU Radio** (GPL-3.0-or-later) | [fast_atan2f.cc](https://github.com/gnuradio/gnuradio/blob/main/gnuradio-runtime/lib/math/fast_atan2f.cc): 255-interval table + linear interpolation, octant reduction | float LUT | States average error 3.56e-5 degrees. | Float; for the E3T if needed. |
| **VOLK** (LGPL-3.0-or-later) | [volk_32fc_s32f_atan2_32f.h](https://github.com/gnuradio/volk/blob/main/kernels/volk/volk_32fc_s32f_atan2_32f.h): `_neon` and `_neonv8` kernels, odd polynomial (degree 13 in the RVV variant), swap mask + quadrant fix | NEON float polynomial | No published A53/A55 timing found ([search](https://www.libvolk.org/doxygen/md__home_johannes_src_volk_switch_docs__c_h_a_n_g_e_l_o_g.html)); must be measured on the E3T. | E3T path if the M7 path fails. |
| **liquid-dsp** (MIT) | [freqdem.proto.c](https://github.com/jgaeddert/liquid-dsp/blob/master/src/modem/src/freqdem.proto.c) `FREQDEM(_demodulate)`: `cargf(conjf(r_prime)*r) * ref`; `_demodulate_block` is a scalar loop ("TODO: implement more efficient method") | libm cargf | Scalar. | Simple reference; not a speed source. |
| **SDRangel ATV demod** (GPL-3.0-or-later) | [atvdemodsink.cpp](https://github.com/f4exb/sdrangel/blob/master/plugins/channelrx/demodatv/atvdemodsink.cpp) FM1/FM2 (normalised cross-product differences, no atan2), FM3 → [phasediscri.h](https://github.com/f4exb/sdrangel/blob/master/sdrbase/dsp/phasediscri.h) `phaseDiscriminatorDelta()`: `atan2_approximation2()` (|error| < 0.005) of each sample, then difference with ±2 wrap | per-sample phase then differentiate | [Plugin docs](https://repo.radio/VE7UWU/sdrangel/blame/commit/37fa4b0f6a6b129932b455b27c06fe4df2c20aba/plugins/channelrx/demodatv/readme.md): only FM3 is accurate with respect to FM deviation. | The only open analog-TV FM demod with a streaming line decoder; confirms that cross-product shortcuts fail at video deviation. |
| **dump978** (GPL-2.0-or-later) | [dump978.c](https://github.com/mutability/dump978/blob/master/dump978.c): `static uint16_t iqphase[65536]`, `make_atan2_table()`, `convert_to_phi()` (unrolled table lookup per sample), `phi_difference()` with uint16 wrap | **one 2-D table lookup per sample** indexed by raw 8-bit I and Q | No division, no polynomial. | The model for our M7 kernel. |
| **C5VRX** (GPL-3.0-only, README) | [repo](https://github.com/Twotoz/C5VRX), [main/d32.bsasm](https://github.com/Twotoz/C5VRX/blob/main/main/d32.bsasm), [docs/FINDINGS.md](https://github.com/Twotoz/C5VRX/blob/main/docs/FINDINGS.md) | ESP32-C5 Wi-Fi radio diagnostic path, 4-bit I/Q at 40 MS/s, FM demod as a LUT phase tracker inside the BitScrambler peripheral (CPU not in the sample path), 6-bit resistor DAC to composite | Claimed (host model): colour noise 1.80 IRE for D32-R2 vs 1.37 for a float discriminator, luma grain ~4.4 IRE for all decoders; claimed "4-bit IQ lanes … lose essentially nothing". LUT has 1024 entries. No end-to-end latency published (it is a sample-in/sample-out pipeline). | Strong evidence that a coarse phase table is good enough for FPV video; our 8-bit phase at 15.36 MS/s is far finer than 32 sectors. |
| **UHSDR / mcHF** (GPL-3.0) | [audio_driver.c](https://github.com/df8oe/UHSDR/blob/active-devel/mchf-eclipse/drivers/audio/audio_driver.c) `AudioDriver_DemodFM()`: `atan2f(y, x)` of the conj product | float atan2 at audio rate | Audio rate only. | No video-rate MCU code to borrow; same for Malahit (closed). |
| **FPGA comparison** | Rice, Padilla, Nelson, *On FM demodulators in software defined radios using FPGAs*, MILCOM 2009 ([PDF](https://space.pitt.edu/sites/default/files/2024-10/On-FM-demodulators-in-software-defined-radios-using-fpgas.pdf)) | CORDIC arctangent + derivative vs differentiate-divide vs PLL | Conclusion: arctangent-differentiator is the best feed-forward structure in time/area, with no SNR penalty; PLL similar SNR, smaller area. | Confirms the structure; on the M7 the "CORDIC" becomes a table. |
| **libosmo-dsp** (GPL-2.0-or-later) | [iqbal.c](https://github.com/osmocom/libosmo-dsp/blob/master/src/iqbal.c) `osmo_iqbal_fix()`: `I' = I·(1+mag)`, `Q' = Q + phase·I`; `osmo_iqbal_estimate()`: FFT mirror-bin correlation power, minimised by `osmo_iqbal_cxvec_optimize()` | blind I/Q-imbalance correction | 2 multiplies + 1 add per sample for the fix. | Candidate for the herringbone (section 8). |
| **PySDR FPV chapter** (CC BY-NC-SA 4.0, ideas only) | [fpv_video](https://pysdr.org/content/fpv_video) | `np.angle(x[1:]*np.conj(x[:-1]))`, 301-tap low-pass after demod | — | Background only. |

**Why not the cross-product shortcut:** our measured sync tip is −1.25 rad/sample and white reaches about +1.6
rad/sample at 15.36 MS/s (HERRINGBONE-2026-12-08.md, `t_a0c`). `sin(Δφ)` is not monotonic above π/2, so
cross-product or quadricorrelator demodulators (SDRangel FM1/FM2) distort white and sync. A full four-quadrant atan2
is required at this sample rate.

---

## 4. The M7 memory system (the likely real wall)

- **ST AN4891** (STM32H7 system architecture, [PDF](https://www.st.com/resource/en/application_note/dm00306681-stm32h72x-stm32h73x-and-singlecore-stm32h74x75x-system-architecture-and-performance-stmicroelectronics.pdf)), section on
  memory placement: "If the data is fetched through the AXIM bus of the CPU, the D-cache must be enabled to increase
  the performance of the data access to memories and remove their latencies."
- **NXP i.MX RT community** (forum, [thread](https://community.nxp.com/t5/i-MX-RT/iMXRT1176-poor-OCRAM-read-performance/m-p/1360209), via search snippet; page itself returned 403):
  non-cached OCRAM reads on a Cortex-M7 about 12× slower than writes (claimed by a user); NXP: the AXI bus is built
  for bursts, use the cache.
- **Arm Cortex-M7 datasheet** ([PDF](https://www.arm.com/-/media/Arm%20Developer%20Community/PDF/Processor%20Datasheets/Arm-Cortex-M7-Processor-Datasheet.pdf)):
  64-bit AXI master; caches up to 64 KiB each, 32-byte lines; ITCM 64-bit and DTCM 2 × 32-bit interfaces; **AHBS
  slave port "for external master (such as DMA controller) to access Tightly-Coupled Memories"**; single-cycle dual
  16-bit MAC; dual 32-bit load channels. Arm does not publish a per-instruction cycle table for the M7
  ([Arm forum](https://community.arm.com/support-forums/f/architectures-and-processors-forum/8952/where-to-find-the-execution-cycles-of-cortex-m7-instruction)): benchmark whole loops.
- **What this means for us (derived):** two antennas at 15.36 MS/s is 15.36 M LDRD/s (123 MB/s). Our observed
  ceiling looks like ~8 M single uncached reads/s. Three ways out, in order of risk:
  1. Read with 64-bit `LDRD`/`LDM` instead of 32-bit `LDR` on the Normal-NC mapping (no config change).
  2. Map **only our relocated ring** (proposed 0x73280000, 512 KiB, size-aligned) through a spare MPU region as
     Normal write-through cacheable, non-shareable, and invalidate each 32-byte line (`DCIMVAC`, 0xE000EF5C) before
     reading it. Only if `CCR.DC` is already 1 in the stock AP (never turn the D-cache on ourselves: stock code would
     lose coherence). One line fill brings four ring steps.
  3. Let a DMA (the RXDFE dump engine itself, if its destination can be the AP DTCM through AHBS) write the ring into
     DTCM. Fastest, riskiest (wrong address = AP crash, recovered by reboot).

---

## 5. Measured on the host: the proposed M7 kernel (`fm_mrc_lut.h`)

Kernel per ring step `[a, b]` (both antennas): `dot = SMLAD(b0,b1,SMUAD(a0,a1))`, `cross = SMLSDX(b0,b1,SMUSDX(a0,a1))`
(post-detection MRC exactly like `cvbs_snap` `disc_mrc4()`), normalise with one `CLZ` so both fit 7 or 8 signed bits,
then one `LDRSB` from a 2-D table built at start-up by an integer CORDIC (no libm on the M7). Semantics of
`__smusdx` (`a[0]*b[1] − a[1]*b[0]`) per [Rust core::arch docs](https://doc.rust-lang.org/core/arch/arm/fn.__smusdx.html) (mirrors ACLE).
Static estimate: about 20–24 Thumb-2 instructions per step for two antennas (2 loads, 4 DSP MACs, ~9 ALU for
abs/CLZ/shift/index, 1 table load, 1 store), versus the current single-antenna path with a 64-bit negate, a loop, a
UDIV (3–19 issue cycles per a [third-party table](https://hardwarebug.org/?p=1021), unofficial) and branches. Cycle
counts must be measured with DWT on the device (M3 below).

**Measured** (by me, 2026-12-08, `test_fm_mrc_lut.c`, MSVC x64 on the laptop; synthetic NTSC-like FM at 15.36 MS/s
using the measured `t_a0c` sync/porch phase steps, two antennas, complex Gaussian noise, 12-bit quantisation; SNR is
the full 15.36 MHz band, mean error removed, so absolute values are pessimistic for video; compare columns):

| Case (amp a / b, CNR) | float MRC | float MRC → int8 (127=π) | **LUT 8-bit MRC (64 KiB), 127=1.6 rad** | LUT 8-bit MRC, 127=π | LUT 7-bit MRC (16 KiB), 127=π | current `fm_s8_ap` single antenna |
|---|---|---|---|---|---|---|
| 1500 / 1500, 35 dB | 33.84 | 31.69 | **32.18** | 30.95 | 29.14 | 28.90 |
| 1500 / 500, 30 dB, 150 kHz offset | 28.90 | 28.09 | **28.28** | 27.65 | 26.85 | 27.17 |
| 300 / 250, 20 dB | 18.87 | 18.78 | **18.74** | 18.68 | 18.48 | 16.44 |
| 40 / 30, 12 dB (clicks) | 10.80 | 10.79 | **10.73** | 10.72 | 10.64 | 8.78 |
| 120 / 100, 9 dB | 7.71 | 7.71 | **7.67** | 7.65 | 7.59 | 5.39 |

- Table vs float int8 at the same input: 8-bit table rms 0.42–0.45 codes, max 1 code (127=π); 7-bit table rms
  0.59–0.69, max 2. The CORDIC-built table differs from libm by at most 1 code in 0.2–0.3 % of entries.
- MRC gives +2.0–2.3 dB over one antenna at equal levels, matching the live finding that MRC beats either antenna.
- Mapping 127 codes to 1.6 rad instead of π buys +1.2–1.5 dB at high CNR (finer luma steps); FM clicks larger than
  1.6 rad saturate, which also limits click amplitude.
- Host speed (x64, relative only): 4.0–4.6 ns per two-antenna step for the table kernel vs 4.3–4.7 ns per
  single-antenna step for `fm_s8_ap` (x64 divides fast; on the M7 the gap is expected to be larger).

---

## 6. Design: continuous IQ → phase stream, ≤ 1–2 ms transport

### 6.1 Measure first (all volatile, one hook build, no stock state changed except the DWT enable)

| Id | What | How (existing commands where possible) | Decides |
|---|---|---|---|
| M0 | Cache and TCM present/enabled | `CMD_R32` reads: `CCR` 0xE000ED14 (bit16 DC, bit17 IC), `CTR` 0xE000ED7C, `ITCMCR` 0xE000EF90, `DTCMCR` 0xE000EF94, `MPU_TYPE` 0xE000ED90, `MPU_CTRL` 0xE000ED94; then all 16 MPU regions via `MPU_RNR`/`RBAR`/`RASR` (write only RNR to select). | Which of the three memory options in section 4 exists; where a 16–64 KiB table can live; which MPU region is free. |
| M1 | M7 clock | Enable `DWT_CYCCNT` (DEMCR 0xE000EDFC bit 24, DWT_LAR 0xE0001FB0 = 0xC5ACCE55, DWT_CTRL 0xE0001000 bit 0), read CYCCNT across 1000 ticks of `XTASK_GET_TICK`. | Cycle budget per sample (f/15.36 M). |
| M2 | SHARERAM read rate | New bench command: sum 64 KiB of the ring with `LDR`, `LDRD`, `LDM` ×8; report cycles. Repeat on the 0x61180000 SRAM and on DTCM for reference. | Whether option 1 is enough. |
| M3 | Kernel cycles | Run `fmk_mrc_block()` on data already in fast RAM, cycles per step. | Compute feasibility of full rate and 2:1. |
| M4 | `DEV_WRITE` cost | `s2_usb3_ctl bench 0x400000 0x61180000` vs `bench 0x400000 0x731d8000`, plus new sizes 1/2/4/8/16/64 KiB timed with CYCCNT around `DEV_WRITE`. | Whether the "USB limit" is per-call overhead, the copy source, or the link; the minimum chunk size. |
| M5 | Cached ring | Only if M0 shows DC=1 and a free region: map 0x73280000/512 KiB WT, invalidate per line, repeat M2. | Option 2. |

### 6.2 Data path (proposed)

1. **RXDFE ring:** relocate to 0x73280000, length 0x80000 (4.27 ms at 8 B × 15.36 MS/s). That is outside the
   foreign producer window [0x73200000, 0x73278000) recorded in notes-claude.md, inside the 0x1e8000 dump area, and
   size-aligned for an MPU region. Same `base+0x28/0x2c` writes as today.
2. **M7 reader task:** wakes every tick (or spins with a CYCCNT-bounded wait if M1 shows a coarse tick), reads the
   write pointer `base+0x5c`, processes everything new in contiguous spans with `fmk_mrc_block()` (or
   `fmk_one_block()` for one antenna), optional `fmk_decim2()` after the discriminator, writes into a ring of
   4–8 output slots of 8 KiB in the fastest RAM from M0. Free-running counters as in HackRF firmware
   (`produced`, `sent`), never blocking on USB.
3. **M7 USB task** (or the same task if M4 shows `DEV_WRITE` returns in ≪ 1 ms): sends each slot as
   `fmk_chunk_hdr_t` (16 B: magic, seq, ring position, AP timestamp, per-antenna peak) + 8192 B payload = 8208 B.
   8208 is not a multiple of 1024, so every chunk ends with a short packet.
4. **E3T reader** (`s2_sdr_daemon.c`, new streaming mode): 6–8 usbfs URBs of 9216 B (multiple of 1024, larger than a
   chunk) on mmap'ed buffers; one SCHED_FIFO thread blocked in `USBDEVFS_REAPURB`, resubmitting immediately;
   sequence gaps logged; payload handed to the streaming line decoder (decoder lane).
5. **Rates:** full rate int8 phase 15.36 MB/s (chunk = 0.53 ms) or 2:1 after the discriminator 7.68 MB/s
   (chunk = 1.07 ms). Both are inside what the link already showed.

### 6.3 Latency budget, RF sample → bytes in E3T memory (derived)

| Stage | Full rate (8 KiB = 0.53 ms) | 2:1 (8 KiB = 1.07 ms) | Basis |
|---|---|---|---|
| Wait for the chunk to fill (oldest sample) | 0.53 ms | 1.07 ms | chunk / rate |
| M7 polling granularity | 0–1 ms (tick) or ~0.05 ms (spin) | same | `VTASK_DELAY(1)` today |
| M7 compute of a chunk | ≤ 0.5 × chunk if the kernel runs at 2× real time | same | M3 |
| `DEV_WRITE` + link (8 KiB at SuperSpeed) | 0.02 ms + per-call overhead (M4) | same | link ~400 MB/s |
| xHCI IMOD + IRQ thread + usbfs wake | 0.05–0.15 ms | same | 40 µs IMOD (xhci-plat.c) + RT wake (estimate) |
| **Total, oldest sample** | **≈ 0.9–1.9 ms** | **≈ 1.5–2.6 ms** | |
| Today (snapshot) | ≈ 90 ms readout + 0–11 ms capture + wait | | measured |

The ≤ 1–2 ms target holds at full rate if M3 shows real time with margin and M4 shows per-call overhead ≪ 0.5 ms. If
the tick is 1 ms and spinning is not allowed, make the chunk "everything since the last tick" (about 1 ms of signal)
instead of a fixed 8 KiB; the short-packet ending keeps the host side correct for any length.

### 6.4 Fallbacks if a prerequisite fails

- **M2/M5 fail (M7 cannot read 123 MB/s):** one antenna only (61 MB/s of reads, half the words), or the RXDFE at a
  packed single-antenna layout if it exists (Q3 in notes-claude.md), or option 3 (DMA into DTCM).
- **M3 fails (compute):** 7-bit table (16 KiB, more likely to sit in TCM), single antenna, or move the atan2 to the
  E3T: send int8 `(cross, dot)` after CLZ normalisation (2 B/sample, 30.7 MB/s) and let NEON do the table/polynomial.
- **M4 fails (per-call overhead ≥ 1 ms):** bigger chunks (latency grows linearly), or drive our endpoint's DWC3 TRB
  ring directly with several TRBs queued (HackRF `usb_queue.c` pattern). That touches the USB controller that the
  stock interfaces share: medium-high risk, last resort.
- **Everything on the E3T (no M7 DSP):** zero-copy raw slices (today's `run_iq_stream_raw`) need ~123 MB/s; today 15.8–25.5 MB/s. Only viable with queued TRBs.

---

## 7. Dead ends (checked, not worth porting)

- **Throughput defaults** of librtlsdr (15 × 256 KiB), rtl_fm (inherits them), libhackrf (4 × 256 KiB), libairspy
  (16 × 256 KiB): 6–55 ms per transfer at their rates.
- **I/Q decimation before the discriminator** (our `run_iq_stream_i8()` 2:1 boxcar): FM at our deviation needs the
  whole 15.36 MHz; decimate only after the discriminator.
- **Cross-product / quadricorrelator FM** (SDRangel FM1/FM2; csdr-style `quadri` demods): not monotonic beyond π/2 per
  sample; our steps reach −1.25…+1.6 rad.
- **Per-sample division** (rtl_fm `fast_atan2`, `polar_disc_lut`, CMSIS `arm_atan2_q15`, our `fm_s8_ap.h`): replaced by
  CLZ + table with equal or better accuracy (section 5).
- **MCU SDR firmware** (UHSDR/mcHF `atan2f` at audio rate; Malahit closed): no video-rate code exists there.
- **CherryUSB DWC3**: the comment in `run_iq_stream_raw()` names "CherryUSB DWC3", but CherryUSB has no DWC3 device
  port ([port list](https://github.com/cherry-embedded/CherryUSB/tree/master/port)). The AP USB stack is unidentified;
  do not plan around CherryUSB internals.
- **Published NEON atan2 speed on A53/A55:** none found; measure on the E3T if that path is needed.
- **Visor Analog** (closed): the only product doing our exact chain; no transport details published.
- **Raw int16 I/Q to the E3T over today's `DEV_WRITE`**: needs 61–123 MB/s; measured 15.8–25.5 MB/s.

---

## 8. Hints for the open picture problems

**(b) No V-sync in about 1/3 of snapshots: geometry, not RF.** A 168k-sample snapshot at 15.36 MS/s lasts 10.94 ms;
an NTSC field lasts 16.68 ms. A random window contains the ~0.57 ms vertical interval with probability
≈ (10.94 − 0.57)/16.68 to 10.94/16.68 = 0.62–0.66, so 34–38 % of snapshots have no V-sync. The pair-mode ring
(0x1e8000 B = 249,856 steps = 16.27 ms) cannot hold one field plus the V interval (17.3 ms), even without the foreign
overwrite. Fixes: the continuous stream with a vertical flywheel (the real fix); meanwhile, time-stamp each capture
with `DWT_CYCCNT` in `run_iq_capture()` and carry the field phase between snapshots, so lines in a snapshot without
V-sync can still be placed.

**(a) Herringbone in MRC rows.** HERRINGBONE-2026-12-08.md already points at a radio-side image/spur beat (per-line
I/Q improperness ρ > 0.1 on 96.7 % of textured lines, different discriminator scale per chain). From this lane:
1. Per-antenna I/Q-imbalance correction in the kernel (`fmk_iqfix()`, model from libosmo-dsp `osmo_iqbal_fix()`,
   GPL-2.0-or-later): estimate `mag, phase` per antenna on the E3T from raw snapshots (mirror-bin correlation as in
   `osmo_iqbal_estimate()`), try it offline on `t_a0c`/`b5_0c` first, then push the two Q15 numbers to the M7.
   ~6 instructions per antenna per step.
2. The chunk header's per-antenna peak lets the E3T correlate texture with level/gain state live (the open
   "strong signal switches the RF chip into a broken-quadrature gain state" lead), at no extra USB cost.
3. In the streaming design, keep the per-snapshot diversity rule as a per-chunk rule decided on the E3T and sent down
   as `ant_mask`, so a distorted antenna can be dropped within ~1 ms.

---

## 9. Licenses (from the file headers or repo license files)

| Project | License | Use for us (AGPL-3.0) |
|---|---|---|
| librtlsdr, rtl_fm | GPL-2.0-or-later | port with attribution (via GPL-3) |
| libhackrf host | BSD-3-Clause | port with attribution |
| HackRF firmware | GPL-2.0-or-later | port with attribution |
| libairspy | BSD-3-Clause | port with attribution |
| LimeSuite | Apache-2.0 | port with attribution |
| libiio | LGPL-2.1 library / GPL-2.0 tools | ideas (port possible via LGPL-2.1-or-later terms if confirmed) |
| SoapyRTLSDR | MIT | port with attribution |
| Linux usbfs / xHCI | GPL-2.0-only | API use only, ideas |
| CMSIS-DSP | Apache-2.0 | port with attribution |
| GNU Radio | GPL-3.0-or-later | port with attribution |
| VOLK | LGPL-3.0-or-later | port with attribution |
| liquid-dsp | MIT | port with attribution |
| SDRangel | GPL-3.0-or-later | port with attribution |
| dump978 (mutability) | GPL-2.0-or-later | port with attribution |
| C5VRX | GPL-3.0-only | port with attribution (GPL-3 §13 allows combining with AGPL-3) |
| UHSDR | GPL-3.0 | port with attribution |
| libosmo-dsp | GPL-2.0-or-later | port with attribution |
| PySDR | CC BY-NC-SA 4.0 | ideas only |
| Visor Analog, Malahit | closed | ideas only |
| `fm_mrc_lut.h` (this lane) | AGPL-3.0-or-later, clean-room | ours |

---

## 10. Sources

- osmocom rtl-sdr: https://github.com/osmocom/rtl-sdr/blob/master/src/librtlsdr.c ,
  https://github.com/osmocom/rtl-sdr/blob/master/src/rtl_fm.c , https://sources.debian.org/src/rtl-sdr/2.0.2-2/src/rtl_fm.c
- HackRF: https://github.com/greatscottgadgets/hackrf/blob/master/host/libhackrf/src/hackrf.c ,
  https://github.com/greatscottgadgets/hackrf/blob/master/firmware/hackrf_usb/usb_api_transceiver.c ,
  https://github.com/greatscottgadgets/hackrf/blob/master/firmware/common/usb_queue.c
- Airspy: https://github.com/airspy/airspyone_host/blob/master/libairspy/src/airspy.c
- LimeSuite: https://github.com/myriadrf/LimeSuite/blob/master/src/protocols/Streamer.cpp ,
  https://github.com/myriadrf/LimeSuite/blob/master/src/protocols/dataTypes.h ,
  https://github.com/myriadrf/LimeSuite/blob/master/src/ConnectionFX3/ConnectionFX3.h ,
  https://github.com/myriadrf/LimeSuite/blob/master/COPYING ,
  https://discourse.myriadrf.org/t/minimising-round-trip-latency/2125
- libiio: https://analogdevicesinc.github.io/system-level/software/libiio/tips-tricks/ , https://github.com/analogdevicesinc/libiio
- SoapyRTLSDR: https://sources.debian.org/src/soapyrtlsdr/0.3.3-2/Streaming.cpp
- bladeRF: https://nuand.com/libbladeRF-doc/v2.6.0/sync_no_meta.html
- Linux: https://github.com/torvalds/linux/blob/v5.4/drivers/usb/core/devio.c ,
  https://github.com/torvalds/linux/blob/v5.4/drivers/usb/host/xhci-plat.c , https://docs.kernel.org/driver-api/usb/dwc3.html ,
  https://docs.kernel.org/driver-api/usb/URB.html
- USB 3 semantics: https://xillybus.com/tutorials/usb-superspeed-transfers-bursts-short-packets
- Hermes-Lite 2: https://github.com/softerhardware/Hermes-Lite2/wiki/Protocol
- CMSIS-DSP: https://github.com/ARM-software/CMSIS-DSP/blob/main/Source/FastMathFunctions/arm_atan2_q15.c
- GNU Radio: https://github.com/gnuradio/gnuradio/blob/main/gnuradio-runtime/lib/math/fast_atan2f.cc
- VOLK: https://github.com/gnuradio/volk/blob/main/kernels/volk/volk_32fc_s32f_atan2_32f.h
- liquid-dsp: https://github.com/jgaeddert/liquid-dsp/blob/master/src/modem/src/freqdem.proto.c
- SDRangel: https://github.com/f4exb/sdrangel/blob/master/plugins/channelrx/demodatv/atvdemodsink.cpp ,
  https://github.com/f4exb/sdrangel/blob/master/sdrbase/dsp/phasediscri.h
- dump978: https://github.com/mutability/dump978/blob/master/dump978.c
- C5VRX: https://github.com/Twotoz/C5VRX , https://github.com/Twotoz/C5VRX/blob/main/main/d32.bsasm ,
  https://github.com/Twotoz/C5VRX/blob/main/docs/FINDINGS.md ,
  https://circuitdigest.com/news/seven-resistors-and-an-esp32-c5-this-open-source-fpv-receiver-uses-the-wi-fi-radio-to-catch-analog-drone-video
- UHSDR: https://github.com/df8oe/UHSDR/blob/active-devel/mchf-eclipse/drivers/audio/audio_driver.c
- libosmo-dsp: https://github.com/osmocom/libosmo-dsp/blob/master/src/iqbal.c
- FPGA demod comparison: https://space.pitt.edu/sites/default/files/2024-10/On-FM-demodulators-in-software-defined-radios-using-fpgas.pdf
- PySDR: https://pysdr.org/content/fpv_video
- Arm / ST / NXP: https://www.arm.com/-/media/Arm%20Developer%20Community/PDF/Processor%20Datasheets/Arm-Cortex-M7-Processor-Datasheet.pdf ,
  https://www.st.com/resource/en/application_note/dm00306681-stm32h72x-stm32h73x-and-singlecore-stm32h74x75x-system-architecture-and-performance-stmicroelectronics.pdf ,
  https://community.nxp.com/t5/i-MX-RT/iMXRT1176-poor-OCRAM-read-performance/m-p/1360209 ,
  https://community.arm.com/support-forums/f/architectures-and-processors-forum/8952/where-to-find-the-execution-cycles-of-cortex-m7-instruction ,
  https://hardwarebug.org/?p=1021 , https://doc.rust-lang.org/core/arch/arm/fn.__smusdx.html
- CherryUSB ports: https://github.com/cherry-embedded/CherryUSB/tree/master/port
- Our files: `<opendji>/s2_ap_hook.c`, `fm_s8_ap.h`, `s2_usb3_ctl.c`, `s2_sdr_daemon.c`, `cvbs_snap.c`;
  `docs/latency/notes-claude.md`, `docs/latency/README.md`,
  `demod/cvbs_snap/HERRINGBONE-2026-12-08.md`.
