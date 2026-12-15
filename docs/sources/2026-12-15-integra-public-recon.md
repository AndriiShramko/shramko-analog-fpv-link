# Integra public recon 2026-12-15: what is publicly known about the DJI Goggles Integra's radio, firmware and menus

Working note for issue [#74](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/74) (light level).
Method: public pages read on 2026-12-15 (dji.com, oscarliang.com, dronedj.com, heliguy.com, xcopter.com), plus the
self-reported README of the OpenDJI project (`github.com/LAP87/OpenDJI`) and the fpv-wtf project pages. **No device
was touched; nothing was run on any goggles; no serial was read.** Quoted numbers and part names are third-party
claims attributed to their source; we did not measure or confirm them. Where nothing public was found, the entry is
**unknown** — as the issue asks.

This note answers the issue's read-only first steps **3** (radio chip and receive bands, from public sources) and
**4** (any official or public command-shell path), and adds firmware builds and menus. It does **not** answer steps
1–2 (exact firmware and USB enumeration of a real unit): those are bench reads, kept out of this public-sources note.
The author **does own an Integra** and can produce steps 1–2 (and the issue's proof items 1–2, 5–7) as a read-only
follow-up — see §6.

## 0. Short answer

- **The Integra's radio chip is unknown from public sources.** No teardown names it. The one public project that
  names goggles radio silicon (OpenDJI) covers Goggles 2, Goggles 3 and N3 only, and **does not mention the Integra
  at all**.
- **No public service-mode / adb / root path for the Integra exists.** The two community root ecosystems either
  exclude it by name (wtfos) or target other hardware (margerine → V1/V2/Air Unit/Vista; OpenDJI → N3 + G3). So the
  "way in" that the Goggles 3 method depends on is, for the Integra, **unproven in public**.
- **The Integra is spec-close to the Goggles 2** (DJI's own comparison; Oscar Liang calls the software side
  "essentially identical"). That makes the Goggles 2 radio generation (**"Pigeon", `ZV900`** in OpenDJI's naming) the
  first hypothesis to test — **a hypothesis, not a finding** (see §5).
- The owner's other project (shramko-goggles-link) already drives the Integra through a **stock on-screen menu** with
  no service mode and nothing installed (§4). That is the only confirmed Integra access path in this ecosystem, and it
  is not the radio path the analog method needs.

## 1. Model and platform identity

| Item | Value | Source |
|---|---|---|
| Marketed model | DJI Goggles Integra | dji.com Integra page |
| Video transmission | DJI O3+, "latency as low as 30 ms" (digital) | dji.com Integra page |
| Analog video support | **No** — DJI FAQ: "Does DJI Goggles Integra support analog video transmission? No." | dji.com Integra FAQ |
| Link bands (digital) | 2.4 GHz and 5.8 GHz auto band selection (DJI's own digital link, not analog) | dji.com Integra specs |
| Relation to Goggles 2 | DJI: similar in size, video-transmission performance and screen. Oscar Liang: software side "essentially identical" to Goggles 2. Differences are physical (integrated battery headband, physical buttons replace touchpad, no wireless streaming/speaker/diopter). | dji.com store comparison; oscarliang; heliguy |
| Internal host / model code | **unknown**. The Goggles 3 host identity used by this repo is `e3t_zv902`; OpenDJI's codes are G2 `ZV900`, G3 `ZV902`, N3 `ZV300`. **No public `ZV…`/host code for the Integra was found.** A retailer spec sheet lists a model string but it was not verifiable as the internal code. | OpenDJI README; see note |

> **Caution on `e3t`.** The issue already warns that some Goggles 3 were once mistaken for an Integra because of the
> `e3t` name they give on USB. OpenDJI confirms `e3t` is the **Linux host platform** name (the ARM64 host running the
> SDR daemon), shared across these goggles, **not** a model identifier. Any future Integra inventory script must
> identify the model by a verified `ZV…`/host code read from the unit, never by `e3t` alone — the same rule this
> repo already applies to the Goggles 3 (`e3t_zv902`).

## 2. Radio chip and receive bands (issue step 3)

| Goggles | Internal code | Radio chip (OpenDJI naming) | Analog RX claimed? | Source |
|---|---|---|---|---|
| Goggles 2 | `ZV900` | **Pigeon** | "internal Pigeon receiver decoded live NTSC video in colour on the G2 OLEDs" — "Bench verified (G2)" | OpenDJI README (self-reported) |
| Goggles 3 | `ZV902` | **Sparrow2** (Cortex-M7 AP + RXDFE2/3) | live 5.8 GHz NTSC analog on G3, 5805 MHz A4, −38 dBm; receive-only (TX hard-blocked in SW) | OpenDJI README (self-reported) |
| Goggles N3 | `ZV300` | **Sparrow2** | 5.8 GHz SDR listed live on N3 | OpenDJI README (self-reported) |
| **Goggles Integra** | **unknown** | **unknown** | **unknown** | no public source |

- **Integra radio chip: unknown.** No teardown, FCC photo set or project read on 2026-12-15 names it.
- **Receive bands of the Integra radio: unknown.** DJI's spec page lists the *digital link* bands (2.4 / 5.8 GHz);
  it says nothing about an analog receive path, and DJI states the Integra does not do analog.
- OpenDJI's chip names and bands are the **project's own, self-reported** claims (read from its README landing page,
  not a measured datasheet). Treat them as leads to verify, not as settled facts.

## 3. Firmware builds

| Version | Date | Note | Source |
|---|---|---|---|
| v01.01.0000 | 2023-03-28 | Launch (with DJI Fly v1.9.8) | xcopter release-notes PDF |
| v01.02.0000 | 2023-04-25 | Added product support | xcopter release-notes PDF |
| v01.03.0000 | 2023-07-25 | Original DJI FPV compatibility | xcopter release-notes PDF |
| v01.04.0000 | 2023-09-25 | DJI Air 3 support | xcopter release-notes PDF |
| v01.05.0000 | 2023-12-21 | DJI Mini 4 Pro support | xcopter release-notes PDF |
| v01.06–v01.09 | — | **not confirmed publicly** (intermediate builds exist — see below — but no release notes found) | unknown |
| ~v01.09.00.00 | — | Reported working by an Integra owner for the owner's *shramko-goggles-link* PC-screen feature | shramko-goggles-link warnings |
| v01.10.0000 | 2026-10-20 | "mostly bug fixes" | DJI Integra downloads page; dronedj |

- Note the two numbering styles seen in the wild: DJI's `v01.0X.0000` and the 4-group `01.09.00.00` the sibling
  project quotes. A real inventory script should record the raw string the unit reports, not a normalised form.
- Full release notes for v01.06–v01.09 were not found on 2026-12-15; the DJI download page should be re-checked for
  the complete v01.10 notes and any intermediate builds.

## 4. Service mode / command shell (issue step 4)

**No public way to get a command shell on the Integra was found.** Details, each with its source:

| Project / path | Covers | Integra? | Source |
|---|---|---|---|
| wtfos | V1/V2 FPV Goggles, Air Unit, Vista root | **Excluded by name**: "currently no plans to support the O3 Air Unit, Goggles 2 or Goggles Integra" | github.com/fpv-wtf/wtfos |
| margerine (root exploit / adb enabler) | Air Unit (wm150), Vista (lt150), FPV Goggles V1 (gl150), V2 (gl170/gp150) | Not covered | github.com/fpv-wtf/margerine |
| OpenDJI | N3 (`ZV300`, fw 0900) + G3 (`ZV902`, fw 1400) adb/root; BootROM `2ca3:0040` → `brload` → Little Kernel | **Not covered** (no Integra mention) | OpenDJI README |
| Android generic adb | Needs USB debugging in Developer options | The Integra firmware is not confirmed to expose that menu | developer.android.com |

- The **only** confirmed Integra access path in this ecosystem is the owner's own *shramko-goggles-link*, which uses
  the stock **More > DJI Virtual Flight** on-screen menu: **"No service mode, no adb, nothing installed on the
  goggles."** It was run on the owner's Integra and reported working on firmware 01.09.00.00 by another owner. That
  path puts a **PC screen** on the goggles through a stock feature; it is **not** the radio/SDR path the analog method
  needs, and it gives no shell.
- Conclusion for step 4: **as of 2026-12-15, a command shell on the Integra is unknown / unproven in public.** Per the
  issue, that is itself a valid result — write it down, change no firmware.

## 5. Hypotheses (explicitly not findings)

These follow from §1–§4 but are **unverified** and must not be treated as facts:

1. **Integra ≈ Goggles 2 silicon → possibly the "Pigeon" radio.** If the Integra shares the Goggles 2 platform (as
   the spec closeness and "software essentially identical" claim suggest), its radio could be Pigeon (`ZV900`) rather
   than Sparrow2. If so, OpenDJI's claim that Pigeon decoded NTSC in colour on the G2 would make an analog receive
   path on the Integra *plausible*. **To verify needs an Integra on the bench** (read the model/host code and the
   radio identity) — out of scope for the light level.
2. **O3+ marketing ≠ radio generation.** DJI markets the Integra with "O3+", but that is a video-transmission brand,
   not proof of which SDR die is inside. The chip question stays open until a teardown or an on-device read settles
   it.

## 6. What this means for the issue's levels

- **light (this note):** the public picture is now written down with sources. Headline: radio chip and shell path are
  **unknown**; the Integra is spec-close to the Goggles 2, whose radio OpenDJI calls Pigeon; no community root tool
  covers the Integra.
- **medium and up:** the first make-or-break facts (model/host code, firmware string, radio identity, whether any
  service mode exists) can only come from an Integra on the bench, read-only, following the issue's steps 1–2 and the
  repo's device-safety invariants. Until then, a medium-level inventory script can be written and tested against
  **dry-run fixtures** with no goggles, exactly as the issue allows ("keep the code in dry-run form with tests").

## Sources

- dji.com/goggles-integra — O3+ transmission, "latency as low as 30 ms".
- dji.com/goggles-integra/faq — "Does DJI Goggles Integra support analog video transmission? No."
- dji.com/goggles-integra/specs — digital link bands (2.4 / 5.8 GHz auto selection).
- store.dji.com/selection/goggles-2-vs-goggles-integra — DJI's own Integra vs Goggles 2 comparison.
- oscarliang.com/dji-goggles-integra — review; software side "essentially identical" to Goggles 2.
- oscarliang.com/dji-goggles-3-visor-analog-hack/ — Visor supports Goggles 3 only (fw v01.00.1600); N3, Goggles 2,
  Integra, V2 not supported.
- heliguy.com/blogs/knowledge-base/what-are-the-differences-between-dji-goggles-integra-and-dji-goggles-2… — physical
  differences Integra vs Goggles 2.
- xcopter.com/download/DJI_Goggles_Integra_Release_Notes_U5_ENo.pdf — Integra firmware v01.01–v01.05 (2023).
- dji.com/downloads/products/goggles-integra — download/release-notes page (v01.10.0000, 2026-10-20).
- dronedj.com/2026/10/23/dji-fpv-goggle-firmware-update/ — v01.10.0000 "mostly bug fixes".
- github.com/fpv-wtf/wtfos — "no plans to support the O3 Air Unit, Goggles 2 or Goggles Integra".
- github.com/fpv-wtf/margerine — root/adb enabler for V1/V2/Air Unit/Vista (not Integra).
- github.com/LAP87/OpenDJI — README (self-reported): goggles/chip table (G2 `ZV900` Pigeon, G3 `ZV902` Sparrow2, N3
  `ZV300` Sparrow2), `e3t` as the host platform, N3+G3 adb/root and BootROM path; **no Integra mention**.
- github.com/AndriiShramko/shramko-goggles-link — Integra supported via stock *More > DJI Virtual Flight* menu, no
  service mode / adb / install; reported working on fw 01.09.00.00.
