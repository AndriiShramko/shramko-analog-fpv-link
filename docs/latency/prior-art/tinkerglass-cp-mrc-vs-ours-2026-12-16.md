# Lane: tinkerglass-cp-mrc-vs-ours — tinkerglass #154 CP-core 4-ant MRC offload vs our AP-core FM phase stream

> **Paths.** Repo paths are relative to the repo root. The tinkerglass side was read from a shallow clone of
> `github.com/tinkerglass-org/tinkerglass` (v0.4.0, `mods/analog/hook/`); our side from this repo
> (`demod/stream/`, `release/v0.3.1/source/hook_r13/`, `docs/latency/prior-art/kernel/`). Nothing was run on the
> goggles this pass — there is **no hardware benchmark** here; every number is marked **measured** (by whom, how),
> **claimed** (no method published), or **derived** (my arithmetic from the cited constants).

Date: 2026-12-16. Author: Qwen Code (local Qwen4-35B-A3B), contributor `andriishramko-fpv`. Scope: the eco-scan
follow-through of issue #189 — compare tinkerglass PR #154 ("analog: offload 4-antenna MRC onto Sparrow2 CP core")
against our own on-radio-core analog path, and decide what (if anything) is worth porting. This is a docs-only
decision note; no code changes, no radio/odji_ctl/traces touched.

---

## 0. Short answer

**We already have the core technique; tinkerglass #154 does not unlock a new capability for us, it offers a better
combiner.** Both projects run a volatile hook on a Sparrow2 Cortex-M7 radio core and ship a compact 1-byte-per-sample
stream to the host. Our hook is on the **AP** core and turns I/Q straight into **phase** (FM discrimination); their
hook is on the idle **CP** core and does **4-antenna weighted MRC** on I/Q, taking the phase downstream. Their
headline wins (8× less USB, −45.5 % host CPU) are measured against a *host-side IQ8X4* baseline that our streaming
path already avoids — we send 1-byte phase over USB today, so those particular numbers do not transfer.

What *is* genuinely better on their side is the **MRC algorithm itself** (`cp_mrc4.h`): a proper integer-only
weighted maximal-ratio combiner with reference-antenna tracking, unit-tested and DSP-SIMD-optimised, versus our
equal-weight conjugate-product sum. That is a real upgrade candidate — **but gated on hardware** (antenna count and
a glass-to-glass benchmark), and our own `fm_mrc_lut.h` kernel is itself still "proposal, not yet on hardware".

**Decision: idea + selective algorithm port, deferred to a hardware-backed follow-up. No wholesale CP-offload port.**
Details and rationale in §3–§4.

---

## 1. What tinkerglass #154 does (read from `mods/analog/hook/`, v0.4.0)

The analog mod (`mods/analog/`, authors @MacieGx and @0x796935; #154 by @0x796935, shipped in v0.4.0) moves 4-antenna
combining off the Linux host onto the radio's idle CP core. Three files matter:

- **`hook/cp_offload.h` — SPDX MIT.** The shared lock-free ABI between the Sparrow2 **AP** (bank `0x00`) and the
  **CP** (bank `0x20`, 624 MHz Cortex-M7). The memory map is **verified on Goggles 3 e3t_zv902 fw 01.00.1600 and is
  credited to OpenDJI-Analog** (`s2_cp_offload.h`): CP ITCM hook at `0x0006e500` (6 912 B free), a 1-word patch of the
  CP FreeRTOS **Idle** loop at `0x00004118` (`wfi; b.n .-2` → `b.w 0x6e500`), a 56 KiB LK-SRAM output buffer at
  `0x611f0000`, and a 4 KiB strictly-non-cacheable control page `cp_ctrl_t` at `0x611ff000`. Opcodes: `CP_OP_MRC4_IQ8`
  = "4-antenna 8-bit I/Q MRC → 8-bit I/Q".
- **`hook/cp_hook.c` — SPDX AGPL-3.0-or-later.** The volatile CP hook. It is 100 % RAM (leaving analog reloads stock
  firmware), zeroes its BSS, sets up MPU regions + DWT, publishes `CP_READY_MAGIC`, then spins on `cp_ctrl_t`. When the
  AP bumps `req_seq` with `CP_OP_MRC4_IQ8`, it reads `n_samps` of 4-antenna 8-bit I/Q from the SHARERAM ring
  (`src_addr`), runs `cp_mrc4_run()`, cleans the D-cache, and writes the combined 8-bit I/Q to the LK-SRAM buffer
  (`dst_addr`), echoing `done_seq`, cycle count and per-antenna smoothed power.
- **`hook/cp_mrc4.h` — SPDX AGPL-3.0-or-later.** The combiner: *integer-only 4-antenna maximal-ratio combining,
  8-bit I/Q in and out.* Weights are recomputed from every 64th sample (`CP_W_STEP`) over each 4096-sample block
  (`CP_W_BLOCK`), with reference-antenna tracking, an int8 weight set (`sum|W| ≤ 252`) and a DC bias. The inner loop
  is Cortex-M7 DSP SIMD (`shadd8`/`sxtb16`/`smlad`/`smuad`), stated in the source as **30.1 cycles/sample at 20 MHz
  (stride 4) — measured**. A sparse peak scan runs every 32nd sample. The phase is **not** taken here: the header says
  "the goggles filter the result and take its phase (`view/iqlp.c`)". Unit test: `test/cp_mrc4_test.c` (+ `cp_mrc4_asm.c`).

**Claimed numbers (PR #154 body, via the eco-scan; no method published here):** −45.5 % host CPU, +28.9 pp goggles
idle, 8× less USB traffic (PHASE8 15.36 MB/s vs IQ8X4 122.88 MB/s), zero ring/decoder loss, on fw 01.00.1600, with a
transparent fallback AP → Linux NEON `mrc4.c` when the off is on or the hook fails its check.

---

## 2. What we already do (read from this repo)

Our analog path is also a volatile hook on a Sparrow2 Cortex-M7, but on the **AP** core, and it discriminates to
**phase** on-core rather than combining I/Q:

- **`release/v0.3.1/source/hook_r13/s2_ap_hook.c` — AGPL-3.0-or-later.** "Volatile Sparrow2 AP Cortex-M7 SDR hook for
  DJI Goggles N3 (fw 01.00.0900)" with a `TARGET_G3_1400` build for Goggles 3 (e3t_zv902, fw 01.00.1400). Installed in
  volatile AP ITCM at `0x00051000` by patching one word in the AP `do_system_init` table; reads the hardware I/Q DMA
  buffer from SHARERAM `0x731d8000`. F7: on-AP FM-S8 discriminator streams phase bytes. F8: `CMD_IQ_STREAM_PH`
  continuous `[ph_hdr_t][int8 phase]` records from a worker task.
- **`demod/stream/stream_ph.h` — AGPL-3.0-or-later.** The wire format: the payload is **one signed byte per ring step**
  (FM phase increment, 127 codes == π rad), under a 32-byte `ph_hdr_t` carrying a 64-bit `sample_index` (gaps show as
  index jumps), a `lane` field (0 = antenna A, 1 = B, 2 = MRC), `m7_cycles` and per-antenna noise `q_a`/`q_b`.
  `PH_FLAG_MRC` (0x4) = "conjugate-product sum of both antennas. EXPERIMENT ONLY, off by default".
- **`release/v0.3.1/source/hook_r13/stream/ap_ph_kernel.h` — AGPL-3.0-or-later.** The chunk kernel: stages the ring in
  256-step blocks (LDM/STM bursts, because the ring is uncached), then runs `fm_mrc_lut.h`'s `fmk_one_block()` /
  `fmk_mrc_block()`. Both antennas keep their own discriminator state, so a lane switch at a chunk boundary still
  yields the true phase step of the new lane.
- **`docs/latency/prior-art/kernel/fm_mrc_lut.h` — AGPL-3.0-or-later, clean-room.** The reference FM discriminator:
  `z = a1*conj(a0) + b1*conj(b0)` — a **two-antenna post-detection MRC as a conjugate-product sum** — in four DSP
  instructions (`SMLAD`/`SMUAD`/`SMLSDX`/`SMUSDX`), then `out = LUT[cross>>sh][dot>>sh]`, a four-quadrant atan2 by one
  16 KiB table load, no division (one CLZ to normalise). Its own header calls it a **"proposal, not yet on hardware"**,
  and the hook's margin-plan comment confirms the default live path streams ABS8/ABS8-D2 with the fmk LUT FM-MRC path
  behind `-DAP_HOOK_FM`. Ideas are credited (Rice/Padilla/Nelson MILCOM 2009; dump978 `iqphase`, GPL-2.0-or-later;
  CMSIS-DSP `arm_atan2_q15`; rtl_fm; GNU Radio).
- **`demod/dsp/antsel/`** — lane selection with hysteresis and a dwell (`ANSEL_LANE_MRC = 2`: combine when both lanes
  are clean and comparable).

---

## 3. Side-by-side

| | **shramko-analog-fpv-link** (ours) | **tinkerglass #154** |
|---|---|---|
| Radio core used | Sparrow2 **AP** Cortex-M7, hook @ `0x00051000`, patched into `do_system_init` | Sparrow2 **CP** Cortex-M7 @ 624 MHz, hook @ `0x0006e500`, patched into FreeRTOS **Idle** |
| Input to the hook | hardware I/Q DMA ring, SHARERAM `0x731d8000`, 12-bit values in int16 | 4-antenna 8-bit I/Q (`IQ8X4`) in SHARERAM |
| On-core work | FM **discrimination → phase byte**; 2-ant conjugate-product MRC (`fmk`) | 4-ant **weighted MRC** (int8 weights, ref-antenna tracking, DC bias) → 8-bit I/Q; phase taken downstream (`view/iqlp.c`) |
| Antennas combined | 2 (A/B) | 4 |
| MRC style | equal-weight conjugate-product sum (post-detection) | weighted MRC, weights refreshed every 64 samples per 4096-block |
| USB stream | **1-byte phase** (`CMD_IQ_STREAM_PH`) — already minimal | CP emits 8-bit I/Q (2 B/sample); compact phase stream downstream (eco-scan reports PHASE8 1 B) |
| DSP inner loop | `SMLAD`/`SMUAD`/`SMLSDX`/`SMUSDX` + CLZ + 16 KiB atan2 LUT | `shadd8`/`sxtb16`/`smlad`/`smuad`, **30.1 cyc/sample @ 20 MHz (measured, in-source)** |
| Licence | AGPL-3.0-or-later, clean-room | `cp_mrc4.h`/`cp_hook.c` AGPL-3.0-or-later; `cp_offload.h` MIT; memory map from OpenDJI-Analog |
| Hardware status | `fm_mrc_lut.h` is "proposal, not yet on hardware"; the shipped hook streams ABS8 by default | verified + measured on Goggles 3 fw 01.00.1600 |

The two designs are **convergent**: same radio family, same Cortex-M7 class, same "do the DSP on the radio core, ship
a compact stream" idea. The differences are *which* core (AP vs idle CP), *how many* antennas (2 vs 4), and *what*
the core computes (phase directly vs combined I/Q then phase).

---

## 4. Porting decision

**(a) The CP-offload mechanism — already have / not a priority.** We already run on a Sparrow2 Cortex-M7 (the AP) and
already ship a 1-byte-per-sample phase stream, so the USB is already as small as tinkerglass's PHASE8 path. Their
−45.5 % host CPU and 8× USB figures are measured against a *host-side IQ8X4* baseline (8 bytes/sample) that our
streaming path never used — those numbers do not transfer. Porting their hook machinery (ITCM patch of the FreeRTOS
Idle loop, the lock-free `cp_ctrl_t` ABI, the LK-SRAM double buffer) would buy us little unless the AP core itself
becomes the bottleneck, which nothing so far indicates (our hook is the main SDR work on the AP). **Skip.**

**(b) The 4-antenna weighted MRC (`cp_mrc4.h`) — port as an idea + reference algorithm, gated on hardware.** This is
the one genuinely better piece: a proper weighted combiner (reference-antenna tracking, per-block int8 weights) beats
our equal-weight conjugate-product sum, it is integer-only (fits the M7), AGPL-3.0-or-later (compatible with ours),
and unit-tested. But three gates block a straight port:

1. **Antenna count.** `cp_mrc4.h` assumes 4 antennas; our hook handles 2 (`stream_ph.h` ant_mask is A/B only). We must
   first confirm how many antennas the Sparrow2 radio DMA actually exposes on Goggles 3 / N3. If it is 2, their
   weighted MRC reduces to a better-weighted version of what we already do — a smaller win.
2. **Shape mismatch.** Their combiner is I/Q → I/Q with the phase taken downstream (`view/iqlp.c`); our `fmk` kernel
   goes conjugate-sum → phase directly. An adaptation is needed: either run their MRC on the I/Q and then our FM
   discrimination on the combined result, or fold their weighting idea into `fmk_mrc_block()`.
3. **Hardware validation.** Our own `fm_mrc_lut.h` is still "proposal, not yet on hardware", so *both* combiners need a
   real glass-to-glass benchmark before either is trusted. This pass has no hardware (budget), so the benchmark is
   deferred.

**Verdict: idea + selective algorithm port.** Treat `cp_mrc4.h` as the reference for upgrading our MRC from an
equal-weight conjugate sum to weighted combining, **deferred to a hardware-backed follow-up** that (1) confirms the
antenna count on Goggles 3 / N3 and (2) benchmarks glass-to-glass against our current path. Do **not** port the
CP-offload plumbing. If the follow-up ports any `cp_mrc4.h` code, keep its AGPL-3.0-or-later header + copyright and
add a `THIRD_PARTY.md` entry (§10.6); the OpenDJI-Analog memory map should be re-verified against its own licence
before any direct reuse.

---

## 5. Open questions for the hardware pass

- How many antennas does the Sparrow2 radio DMA expose on Goggles 3 (fw 01.00.1400/01.00.1600) and N3 (01.00.0900)?
- Is the AP core ever the bottleneck, or is the idle CP core worth waking for our hook?
- Does our `fm_mrc_lut.h` kernel, once shipped behind `-DAP_HOOK_FM`, hold its host-simulated accuracy on real I/Q?

---

## 6. Prior art and sources

- **tinkerglass** — `github.com/tinkerglass-org/tinkerglass` (AGPL-3.0-or-later, 189★), `mods/analog/hook/` at v0.4.0:
  `cp_offload.h` (MIT), `cp_mrc4.h` (AGPL-3.0-or-later), `cp_hook.c` (AGPL-3.0-or-later); PR #154 by @0x796935; the
  analog mod's main authors are @MacieGx and @0x796935 (credit per their PR #178 "credit everyone who built the mod").
  **Authors to invite** (if a port happens): @0x796935, @MacieGx.
- **OpenDJI-Analog** (`s2_cp_offload.h`) — the source of the CP/AP memory map tinkerglass verified on fw 01.00.1600.
- **Ours** — `s2_ap_hook.c`, `ap_ph_kernel.h`, `stream_ph.h`, `fm_mrc_lut.h`, `demod/dsp/antsel/`.
- Related lanes: `docs/latency/prior-art/sdr-transport-mcu-dsp.md` (our M7 transport/demod report, which wrote
  `fm_mrc_lut.h`), `docs/latency/PRIOR-ART.md` (the decision document), and eco-scan issue #189.

---

*Docs-only note, 2026-12-16. No code, radio path, odji_ctl verbs, traces, or main/master touched. The port decision
is deliberately conservative: the one better piece (`cp_mrc4.h`) is gated on a hardware pass this budget could not run.*