# Community research 2026-12-06: internal radio vs external receiver, and the latency yardstick

Working note. Method: public pages read on 2026-12-06 (oscarliang.com, blog.unmanned.tech, visor.technology) plus
the local read-only clones `refs/Rosiv-analog-rx` and `refs/goggles3-analog`. Quoted numbers are third-party claims
attributed to their source; we did not measure them. This note corrects three assumptions in
[FEASIBILITY.md](../FEASIBILITY.md) — see section 6.

## 1. Visor Analog is released — the existence proof for the internal route

Visor (visor.technology) ships a paid **Analog VRX** plugin for **DJI Goggles 3 only**: analog 5.8 GHz FPV video
received on the goggles' **own internal radio and antennas**, with **no extra hardware**.

| Item | Value | Source |
|---|---|---|
| Device | DJI Goggles 3 only (not N3, Goggles 2, Integra, V2) | oscarliang |
| Required firmware | v01.00.1600 ("V01.00.16" in places — same version) | oscarliang |
| Extra hardware | None — internal SDR + stock antennas, automatic antenna selection | oscarliang |
| Method | Gain root → reverse-engineer the SDR hardware to control reception → decode 5.8 GHz in real time in software | oscarliang |
| Latency | ~20 ms average; developer-recorded lows 8–12 ms; spikes raise the average | oscarliang review |
| Channels | 56 incl. Raceband; 4:3 and 16:9 selectable | oscarliang |
| Image quality | Reported sharper than SkyZone 04X Pro + RapidFire | oscarliang review |
| Price | $80 (review page) / $60 (user comment dated 2026-12-04) — both recorded, unresolved | oscarliang |
| Other plugins | Native Video Output $100, Mobile Bitrate $30, PiP $50, Custom OSD Fonts $10, Simulator Display $20 | oscarliang |
| Install | Check firmware → visor.technology account → DJI Assistant 2 + Visor Companion → USB data cable → enable plugin. No opening, no soldering. | oscarliang |
| Install cost | **Factory reset**; reinstall stock firmware twice if ADB/mods were present | oscarliang review |
| Reversibility | Software mod, not a permanent flash; uninstallable | oscarliang |
| Warranty | No guarantee DJI cannot detect mods | oscarliang review |
| Annoyances | Analog mode does not auto power-off; digital↔analog switch 10–20 s; DJI native DVR choppy, Visor DVR smoother but stutters | oscarliang review |
| Latency consistency | Varies with signal strength (unlike fixed-latency analog goggles) | oscarliang review |

`visor.technology` itself renders as an empty SPA/marketplace shell: no machine-readable spec or latency data was
obtainable from the vendor page directly.

**Why it matters.** It proves (a) the internal radio *is* capable of analog reception, (b) the enabler is root plus
knowledge of how to command the SDR — not necessarily re-signing modem firmware — and (c) ~20 ms glass-to-glass is
reachable on this hardware today. The missing piece is a private command contract, closed-source.

## 2. The latency yardstick (so "minimal latency" is a number, not a wish)

unmanned.tech method ("half-frame latency"): show a latency-test page on a monitor, film it with the FPV camera and
a slow-motion camera at once, anchor on the mouse cursor, count frames; camera FPS calibrated with a 250 ms cycle.
Half-frame latency = time until ~half the image is visible — the practical proxy for reaction. Total latency is
dominated by the **camera** (a Ratel 2 adds ~40 ms), which is drone-side and identical for every goggles option.

| Chain | Half-frame latency |
|---|---|
| **DJI Goggles 3 + Visor Analog** | **~20 ms avg, 8–12 ms lows** |
| DJI Goggles 3 + O4 Pro Air **Race** | ~19 ms |
| DJI Goggles 3 + O4 Standard | ~30 ms |
| Analog goggles class (general) | 16–30 ms |
| SkyZone 04X Pro (diversity) | ~16 ms |
| HDZero 90FPS + Fetchak HDO2 | best in class |
| DJI V1 (Vista + WASP) | ~23 ms |
| DJI V2 (analog mod) | ~29–30 ms |
| **External-dongle bridge (this repo's fallback, measured by its author)** | **46.6 ms median glass-to-glass (~50 ms trimmed)** |
| Worst goggles+camera chain | ~71 ms (unsafe) |

**Consequence:** the internal route is latency-preferable by ~2.3× over the open external bridge and is the only
route landing inside the analog-goggles class (16–30 ms), matching DJI's own digital race mode (~19 ms). If minimal
latency is the priority, an external receiver is a demo rig, not the answer.

## 3. What our own device access actually shows

Verified on real goggles through temporary root (read-only), `refs/Rosiv-analog-rx`:

- The Sparrow2 control surface is reachable: `dji_mb_ctrl -S test -R diag -g 14 -t 0 -s 9 -c <cmd> <hex>`
  (host 14 = our own S2, 9 = peer). Reading `-c 0x2c 544D190500000000` returns ASCII `Sparrow` from `adb shell`
  once SELinux is permissive; the request routes to host `0x0e00` = `sdr_agent`.
- The text shell `/system/bin/sdr_shell` (cmd_set `0x9`, id `0x55`, payload `00640018` + ASCII + `\r`) is **silent**
  — error `-1002`. It exists but does not serve us.
- The live S2 console (`/blackbox/flightNNNN/sdrs/SDUART-*.log`, format `{task}INFO:<SDRAP>[T=TAG]KEY="..."`) shows
  DJI's own capture grabs: `[LOCAL_CMD][capture][RX] local cmd: 0x8018` **every cycle**, `0x8001` once at connect,
  and `cmd 0x091a set to cp ret 0` at connect. CP commands fire only on state transitions; the pattern "ask the CP to
  capture" is already visible in the logs — we do not own its parameters.
- Idle: mode GND, `cps` link0 search, hop set `REAL_V1_FREQ 8-11`. Connected hop set: 9,10,11,18,21,22,26,31,38
  (indices, not MHz). `cp_role=2`, sdr `state=6`, S2 hardware version `0x8ccd0000`.
- `S2Whole-*.log` is a ~100 MB binary trace written roughly every 7 minutes.
- Userspace (`dji_sdrs_agent`, `dji_wlm`, `dji_amt`) exposes **no** `iq` / `adc` / `spectrum` / `capture` RF symbols —
  they are opaque payload forwarders. `dji_amt`'s factory RF test path is gated by `mp_state=production` and
  `secure_debug=0`.
- The stock radio does **not** react to an analog VTX: it stays in digital GND search. Analog reception must be
  *commanded*; it will not happen by tuning in the existing UI.
- All RX capture/tune logic lives in the Sparrow2 CP firmware (`/vendor/modem_firmware/sparrow2/`, bootarea/cmpu),
  which is **encrypted and not dumpable** at our access level.

**Reading:** the "key" is a command contract inside a signed, encrypted blob. Nothing observed requires defeating
secure boot *for read-only understanding*; it requires either obtaining and decrypting the images, or inferring the
contract from observable behaviour.

## 4. The open external route (works today, at ~47 ms)

`refs/goggles3-analog` (juliensnz, AGPL-3.0) is a working, fully open chain:

```
analog quad -> TP-Link Archer T3U Plus (RTL8822B, USB 2357:0138, ~EUR 15)
            -> Mac: kepyur kp_live (SDR analog RX)
            -> x264 ultrafast / zerolatency, 60 fps
            -> tinkerglass "PC Display" bridge
            -> goggles act as a USB monitor
```

Requires Apple silicon macOS 15+. The bridge is the eyepiece protocol v4 (protobuf over USB bulk, interfaces
`ff/54/03`). Author's stage budget: capture 0.5 + USB 0.6 + encode 1.35 + decode 1.3 + display 2.3 ≈ 6 ms
Mac→goggles; total glass-to-glass **46.6 ms median**, ~50 ms after trimming. `Pwn3dP4nd4/FPV-PitScope` is the
Windows/Linux variant of the same idea.

**Honest read:** excellent as a *test harness* — a known-good analog stream and a measurement baseline, reversible and
open — but hardware-plus-laptop tethered and about 2.3× the latency target, so it does not satisfy "minimal latency"
as an end state.

## 5. Safety notes collected (hard constraints for any tester step)

- **Never** run Sparrow2 reflash/OTP scripts: `burn_otp_sparrow2_0.sh`, `pro_sparrow2_0.sh`,
  `get_upload_sparrow2_0.sh`. OTP burn is permanent and bricks the radio.
- Never write `/system`, the bootloader, or `/vendor/modem_firmware`: dm-verity, and there is no published recovery
  procedure for this unit.
- Receive-only. Do not transmit from the S2 PA without an antenna attached (PA burn).
- Temporary root (toolya / grom-labs) is one DUML frame `01 1b 2a 07 64 40` on USB bulk → temporary `uid=0` ADB;
  SELinux is made permissive by a busybox `devmem` poke of `selinux_state` and resets on reboot. The toolya DUML
  interface 4 (endpoints `0x04`/`0x85`) exists only **before** ADB comes up; `adb shell` cannot write `/tmp` until
  permissive (`dji_mb_ctrl` lock).
- Three rapid `dji_glasses` crashes trigger **SAFE MODE** (clear by resetting the bootcount).
- Prefer the tinkerglass mod platform over raw `natartos` hacks: mature, non-destructive, never writes `/system`,
  ships a health-check rollback, AGPL, targets firmware 01.00.1600.

## 6. Corrections to FEASIBILITY.md

1. **"analog plugin unreleased as of late 2026"** is outdated — Visor Analog is released for Goggles 3 at
   firmware v01.00.1600, ~20 ms average, no extra hardware. Route B is demonstrated to work by a third party.
2. **Route B does not obviously require a firmware-signature bypass.** Visor's published method is root +
   reverse-engineering the existing SDR + software decode — i.e. *containing* firmware that is already signed. The
   wall is more likely private knowledge of the command contract than the signature check. Read-only investigation
   stays inside this project's scope; actually loading our own unsigned modem firmware would not.
3. **Raw I/Q over USB is not the only internal option.** The earlier argument that Route A needs 20–25 MSPS
   (~40–100 MB/s) and therefore cannot cross USB 2.0 still holds for *streaming raw I/Q to a host*. It does not
   apply to decoding **inside the goggles**, where the samples never leave the SoC — which is what Visor does. Route
   A should be framed as "demodulate on-device", with host-side raw capture demoted to an analysis aid.

## Sources

- oscarliang.com/fpv-system-latency/ — latency table and half-frame methodology.
- blog.unmanned.tech/dji-goggles-3-visor-mod-osd-usb/ — Visor Analog hands-on, install and reset requirements.
- visor.technology — vendor marketplace (SPA; no machine-readable specs obtainable).
- Local read-only clones: `refs/Rosiv-analog-rx` (PLAN.md, DUML probes, S2 console logs),
  `refs/goggles3-analog` (kepyur + tinkerglass PC Display chain, stage latency budget).
