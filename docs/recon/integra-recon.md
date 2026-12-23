# DJI Goggles Integra — recon (issue #74)

Read-only identification of the DJI Goggles Integra for the analog-port call in
[#74](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/74): the model
code, the USB id, the radio chip and whether any command-shell path exists.

This note is assembled from public sources, from the owner's other project Shramko Goggles
Link (ggl), which already drives an Integra, and from Canaill51's PR #169 — the read-only
inventory tool **plus a bench run on a real Integra** (fw 1.09.0000, Linux, stock mode). The
light-level public sweep is Canaill51's note
[`docs/sources/2026-12-15-integra-public-recon.md`](../sources/2026-12-15-integra-public-recon.md)
(PR #166); the read-only inventory tool is
[`tools/recon/integra_recon.py`](../../tools/recon/integra_recon.py) (PR #169).
This note adds the one value that note left **unknown** and that ggl already proves:
the **model code `ZV901`**.

No DJI firmware is redistributed here — only names, paths, USB ids and model codes,
each with the source that states it.

## Summary

| Item | Value | Source |
| --- | --- | --- |
| Model code (DUML identity) | **`ZV901`** | ggl `orchestrator/feedback.py` `IDENTITY_MODELS`; ran live on a real Integra (ggl `mac/goggles_link_bridge_mac.py`) |
| USB id (stock mode) | `2ca3:0020` — **shared** with Goggles 3 / Goggles 2, does not name the model | ggl `orchestrator/winpnp.py` |
| USB name (stock mode) | generic `e3t-<serial>` (the `e3t` host platform), **not** the model | ggl `orchestrator/device_profiles.py`; #74 light note §1 |
| Radio chip / baseband | **Pigeon (P1)** — community-sourced, not bench-verified: FCC photos show a P1-logo chip + a separate E3T; an Integra owner's images parse as G2-structure Pigeon | fpvwiki (P1 = Pigeon); OpenDJI#82; Canaill51 FCC read |
| Receive bands (analog) | **unknown** — DJI states the Integra does no analog video | dji.com Integra FAQ; #74 light note §2 |
| Service mode / adb / shell | **no adb in stock normal mode (bench-confirmed, fw 1.09.0000); other service mode / shell unproven in public** — no community root tool covers the Integra | #169 bench run; #74 light note §4; ggl `orchestrator/device_profiles.py` |
| Firmware builds (public) | v01.01.0000 … v01.05.0000 (2023), ~v01.09.00.00 (owner-reported), v01.10.0000 (2026-10-20) | #74 light note §3 (xcopter PDF, DJI downloads, dronedj) |

For comparison: Goggles 2 is `zv900` / Pigeon ([g2-radio-recon.md](g2-radio-recon.md)),
Goggles 3 is `zv902` / Sparrow2, N3 is `zv300`. The Integra's `zv901` sits between the
G2 and G3 codes, but the code alone does **not** say which radio generation is inside.

## How each value was established

### Model code — `ZV901` (issue step 2, the part public sources do name)

ggl maps the DUML identity answer to a marketing name, and its author ran the bridge
live on a real Integra:

```python
# ggl orchestrator/feedback.py
IDENTITY_MODELS = {'ZV900': 'DJI Goggles 2', 'ZV901': 'DJI Goggles Integra', 'ZV902': 'DJI Goggles 3'}
```

```python
# ggl orchestrator/device_profiles.py — the bus name "…Integra…" maps to the same code
def _name_code(bus_name):
    ...
    if 'integra' in low:
        return 'zv901'
```

The macOS port states the live run: *"run live by its author on a DJI Goggles Integra
(ZV901) only"* (ggl `mac/goggles_link_bridge_mac.py`). So `ZV901` is a **verified**
Integra model code from a public source — it corrects the #74 light note's "no public
`ZV…`/host code for the Integra was found".

**Caveat that keeps the tool honest:** a stock Integra enumerates on USB as the generic
`e3t-<serial>` (the `e3t` host platform shared across models), which does **not** carry
`zv901`. The code is only visible in a DUML identity answer or a driver-named bus string.
So `tools/recon/integra_recon.py` keeps `zv901` in `INTEGRA_CODES`, but a string carrying it
is recorded as a corroborating **hint**, never a standalone "Integra" claim — identification
stays operator/menu-based (`--menu-model`) until a DUML read is added (Canaill51's review,
this PR).

### USB id — `2ca3:0020`, shared (issue step 2)

ggl `orchestrator/winpnp.py`: *"DJI uses the same USB id (2CA3:0020) for several
products (Goggles 3, Goggles 2, Integra, …)"*. The id alone does not name the model; the
Goggles 2 / Integra bridge layout is `MI_00 RNDIS + MI_02 mass storage + bulk MI_03..07`
and **no ADB** (ggl `orchestrator/device_profiles.py`), and a Goggles 3 in stock mode can
show the same layout — so name and layout do not separate the Integra from a Goggles 3
either (ggl field finding 1.7.1). Only the DUML identity answer does.

### Radio chip and receive bands (issue step 3)

The light note left the radio **unknown**; public sources now name it, though none is a bench
read of our own. Canaill51's FCC read of the internal photos (filing `SS3-RCDS1322`, "DJI
Goggles SE") finds the antenna boards printed `ZV901` (so the Integra) and a main-board chip
carrying the DJI **`P1`** logo beside a separate **`E3T`** chip. fpvwiki's chipset history
equates the two — "The Pigeon 1 aka P1", and an OcuSync 3 product "uses the P1 along side a
second media processor such as the E3T" (the P1 as modem, the E3T as media processor). And in
OpenDJI#82 an Integra owner (ZV901, fw 01.09.0000) reports the Pigeon images parse cleanly and
"structure matches G2". So the Integra's radio is the **Pigeon (P1)** family — the same as
Goggles 2 (`zv900`), not the Sparrow2 of Goggles 3 / N3 — and an analog port should start from
OpenDJI's Goggles 2 work. This stays **community-sourced, not bench-verified** by us; OpenDJI's
own docs still cover G2/G3/N3 and do not name the Integra. DJI's FAQ states the Integra does no
analog video and its spec page lists only the *digital* link bands (2.4 / 5.8 GHz), so whether
the Pigeon receive path can be pointed at analog channels is still open (see "What remains").
Full table and sources: #74 light note §2.

### Service mode / command shell — unknown / unproven (issue step 4)

No public way to get a shell on the Integra was found (light note §4): wtfos excludes it
by name, margerine does not cover it, OpenDJI does not cover it. ggl independently
confirms the stock Integra has **no ADB** (`orchestrator/device_profiles.py`: ZV900/ZV901
show "no ADB"). The only confirmed Integra access path in this ecosystem is ggl's stock
*More > DJI Virtual Flight* menu — a PC-screen path, not the radio/SDR path the analog
method needs, and it gives no shell. Per the issue, "no way in" is itself a valid result:
write it down, change no firmware.

## Bench reads on a real Integra — #169 settled items 1–2; what remains

Canaill51's PR #169 ran the tool on a real Integra (fw 1.09.0000, Linux, stock normal mode),
which settles the first two #74 proof items:

1. **Step 1 — exact firmware: done.** The unit under test runs fw **1.09.0000** (#169); the
   public list above is still not a read of any one device, but #169 is.
2. **Step 2 — USB enumeration: done.** #169's stock-mode read, serials masked: `2ca3:0020`,
   product `e3t-<unit id>` — the bus name carries only `e3t`, **not** `zv901` — RNDIS on
   interfaces 00/01, mass storage on 02, five vendor bulk interfaces on 03–07, and **no adb
   interface** (not listed by `adb devices -l`). So "no ADB" is now a bench result on
   1.09.0000 in normal mode, not only a ggl statement.

What remains:

3. The **radio receive path** — whether the Pigeon (P1) radio's receive path can be pointed at
   analog channels is still the make-or-break fact for the port (the chip itself is now named
   above, community-sourced).
4. Whether **any service mode / adb / shell** exists beyond stock normal mode on the Integra's
   firmware builds in the wild (a rooted unit's `lsusb` + `getprop` would settle it); #169 only
   confirms stock normal mode has no adb.

`tools/recon/integra_recon.py --menu-model "DJI Goggles Integra" --menu-firmware "<as shown>"`
is the read-only host-side inventory; Part B (on-device radio images and hashes) stays unrun
until a shell path is known.

## Scope

- No Integra hardware of our own for this note; assembled from public sources, the ggl code
  and Canaill51's PR #169 bench run on a real unit.
- Strictly read-only; nothing was run on any goggles; no serial was read.
- No DJI firmware, `.bin`, NVRAM dumps or images are included — references by name and
  path only.
- Builds on Canaill51's #74 light note (PR #166) and medium tool + bench run (PR #169); the
  `ZV901` finding, the `INTEGRA_CODES` hint semantics and this note are this PR's contribution.

Refs #74