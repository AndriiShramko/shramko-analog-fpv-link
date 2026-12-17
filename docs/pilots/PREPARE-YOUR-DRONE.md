# Prepare your drone: NTSC, lowest power, and a channel

A plain-language guide for pilots. This project shows an analog 5.8 GHz FPV picture on
DJI Goggles 3, and the decoder expects **NTSC** video. For bench tests the project also
asks you to keep the video transmitter (VTX) at **low power, a few metres away**
(see the project README). So before you start, set your camera to NTSC and your VTX to
its lowest power on a channel you choose. This page shows how.

A word or two, explained once:
- **NTSC / PAL** — the two analog video standards. NTSC is ~30 pictures/second; PAL is 25.
  This project decodes NTSC. Many cameras can be switched between the two; some are NTSC only.
- **OSD menu** — the little settings menu the camera draws on the video picture. You open it
  with a small joystick/button board, or from the flight controller's "camera control".
- **VTX** — the video transmitter that sends the 5.8 GHz picture.
- **SmartAudio / Tramp** — the two common ways the flight controller talks to the VTX to set
  its channel and power.

---

## 1. Is my camera NTSC or PAL? Three ways to tell

1. **Read it in the camera's own menu (surest).** Open the camera's OSD menu and find the
   video-standard item. Makers label it differently but it means the same thing:
   `TV System`, `VIDEO STANDARD`, `SYSTEM`, or `N/P`. Whatever it shows (NTSC or PAL) is the
   current setting. (Menu paths per camera are in the table below.)

2. **Let the goggles tell you.** Analog goggles and monitors detect the standard when they
   lock the signal and show/record at the matching resolution; many have an `NTSC / PAL / Auto`
   selector. Example, from the Skyzone Cobra X V2 manual: *"The NTSC and PAL system format can
   be supported to be automatically switched"* and the screen shows the detected resolution.
   Source: <https://defense.terra-drone.net/css/UserManual_Skyzone%20Cobra%20X%20V2.pdf>

3. **Tell by the picture or the recording.** NTSC is **525 lines total (~480 visible), ~29.97
   fps**; PAL is **625 lines (576 visible), 25 fps**. So a DVR file that is 640/720×480 is NTSC;
   720×576 is PAL. PAL looks a little taller/sharper but slower; NTSC is a touch lower latency.
   Sources: <https://pysdr.org/content/fpv_video.html> and
   <https://oscarliang.com/fpv-camera-latency/>

**If the standard is wrong, you will see it.** A mismatch between camera and goggles shows as a
**rolling/scrolling picture, a black bar, loss of colour (black-and-white), or a dark image**.
The fix is to set camera and goggles to the same standard (NTSC for this project).
Source (symptoms): the Skyzone Cobra X V2 manual, above.

---

## 2. Camera by camera: how to switch to NTSC

All links were opened and confirmed to load during research. Where only a retailer or
EU-distributor copy of the maker's manual could be opened (the makers' own sites block
automated reading), that is said plainly, and the maker's own page is named too. Exact in-menu
wording that could not be read off a page we opened is marked, so you can check it against the
paper manual in the box before trusting it.

### Cameras you switch (NTSC/PAL selectable)

| Camera | How to set NTSC | Manual / source (opened & loads) |
|---|---|---|
| **Caddx Ratel 2** | Connect the menu board (joystick), power up, open the OSD menu, set **TV System → NTSC**. Ships in PAL. | [team-blacksheep.com](https://team-blacksheep.com/products/prod:caddx_ratel_2_r) — lists "TV System: NTSC & PAL (switchable)". Exact menu label from the Ratel 2 paper manual (not read off an opened page): verify in the box. |
| **Caddx Baby Ratel 2** | Short-press the joystick on the menu board → **MAIN MENU → VIDEO setting → NTSC/PAL → SAVE EXIT**. | [Baby Ratel 2 manual (EU distributor copy)](https://www.rotorama.com/assets/docs/cceb27227ad5fca864de5ca2565e099a/46382-1/caddx-baby-ratel-2-manual-en.pdf). Maker page: caddxfpv.com (could not be opened). |
| **Caddx Ant** | Use the included 3-pin control cable → open menu → **VIDEO SETTING → VIDEO STANDARD → NTSC**. | [team-blacksheep.com](https://team-blacksheep.com/products/product:4383) — "TV System: NTSC or PAL", "MENU: Support". Note: the **Ant AIO** (camera+VTX combo) is NTSC-only. |
| **Foxeer Razer Micro** | No buttons on the camera — use the included OSD cable + board. Press the centre/menu button, move up/down to **Standard**, press left/right to pick **NTSC**, exit. | [newbeedrone.com](https://newbeedrone.com/a/p/products/foxeer-micro-razer-fpv-camera-1200tvl) — "PAL/NTSC Switchable". Exact button steps from Foxeer's guide (not read off an opened page): verify. |
| **Foxeer Predator 5 (Mini)** | On the OSD 5-button board, **hold UP 3 s → DISPLAY menu → `N/P` → LEFT/RIGHT to NTSC → SAVE ALL**. Default is PAL. | [Predator 5 Mini manual (EU distributor copy)](https://www.rotorama.com/assets/docs/4869b2d0a3ca8508d7eb4543a1d4ce7e/49196-1/foxeer-predator-5-mini-manual-en.pdf). Maker page: foxeer.com (could not be opened). |
| **RunCam Phoenix 2** | Plug in the RunCam joystick, open the OSD menu, set **VIDEO STANDARD → NTSC**. (Can also be driven from the flight controller / camera-control pin.) | [Component doc that loads](https://docs.cirkitdesigner.com/component/3ff509c3-7c76-465a-8042-f7ba2dcdbc39/runcam-phoenix-2) — "PAL/NTSC (Switchable)". Maker page: <https://www.runcam.com/runcam-phoenix-2/> (rate-limited, not read). |
| **RunCam Racer Nano 4** | Hold the camera's **UP button ~3 s** to open the OSD → **SYSTEM → NTSC**. | Racer Nano 4 manual (SYSTEM = NTSC/PAL) read via search, e.g. [kiwiquads copy](https://web.archive.org/web/20250505112948/https://www.kiwiquads.co.nz/wp-content/uploads/Racer-Nano4-Manual_EN.pdf). Maker page: runcam.com (rate-limited). **Watch the name** — see below. |
| **RunCam Robin 3** | Switch **NTSC/PAL in the OSD menu** over the camera-control cable. | Maker page <https://shop.runcam.com/runcam-robin-3> could **not** be opened this session; the OSD-menu method is from a third-party manual. Treat the exact path as **not fully verified** until you read RunCam's manual. |

### Cameras / whoops that are NTSC only (nothing to set)

These ship NTSC and have no PAL switch — they are already right for this project. Just set your
goggles to NTSC (or Auto) and pick a channel.

| Drone / camera | Why nothing to set | Source (opened & loads) |
|---|---|---|
| **RunCam Nano 4 ("NTSC ONLY")** | RunCam's own download page names the product "RunCam Nano 4 (NTSC ONLY)" — fixed NTSC. | <https://www.runcam.com/download/racernano/Racer-Nano-Manual.pdf> (served RunCam's download listing). |
| **Happymodel Mobula6** (RunCam Nano 3) | Spec lists "Signal System: NTSC" only. | <https://www.happymodel.cn/index.php/2019/11/22/happymodel-mobula6-1s-65mm-brushless-whoop-drone/> |
| **EMAX Tinyhawk II** (RunCam Nano 2) | Fitted RunCam Nano 2 is an NTSC camera; no PAL switch. | <https://shop.emax-usa.com/products/emax-tinyhawk-2-indoor-fpv-racing-drone-rtf> (manual PDF is image-only, not quotable). |
| **BetaFPV Cetus FPV Kit** (C02 cam) | C02 camera is NTSC; VTX fixed at 25 mW. | <https://betafpv.com/products/cetus-fpv-kit> |
| **BetaFPV Meteor65 (analog)** (C01/C02 cam) | Stock camera is NTSC only; there is **no** Betaflight setting that changes an analog camera's standard. | BetaFPV C01/C02 pages could **not** be opened this session (rate-limited); the NTSC-only fact is from retailer listings — **not maker-verified** here. |

**Name trap — RunCam "Nano 4".** There are two different cameras: a **"RunCam Nano 4 (NTSC
ONLY)"** (fixed, nothing to set) and a **"RunCam Racer Nano 4"** (switchable in the OSD under
SYSTEM). Check which one you actually have.

> **A note on `not found`.** Where this guide says a maker page "could not be opened" or a menu
> label is "not verified", that is an honest gap: the makers' own sites blocked automated
> reading during research. The paper manual in your camera's box is the final word — check the
> exact menu path there before relying on it.

---

## 3. Set the lowest power and a channel

Two ways: from Betaflight, or with the button on the VTX itself.

### A) From Betaflight

1. **Tell Betaflight about the VTX.** In the Ports tab, set the VTX's UART to **"TBS
   SmartAudio"** or **"IRC Tramp"**. On Betaflight 4.1+ you must also load a **VTX Table**:
   Configurator → **Video Transmitter** tab → **Load from file** → **Save** (writes the table
   to the flight controller).
2. **Pick the lowest power.** From the Betaflight VTX guide, word for word:
   *"If the VTX can be turned off then POWER 0 will turn off the VTX and POWER 1 will set the
   VTX into its lowest power output. If the VTX cannot be turned off then POWER 0 will set the
   VTX into its lowest power output."* So **POWER 1 is the lowest real output** (usually 25 mW);
   POWER 0 is off / pit mode. CLI power steps, verbatim: *SmartAudio "0=25mW, 1=25mW, 2=200mW,
   3=500mW, 4=800mW"*; *IRC-Tramp "0=25mW, 1=25mW, 2=100mW, 3=200mW, 4=400mW, 5=600mW"*.
3. **Pick a channel** in the CLI: `set vtx_band = 4`, `set vtx_channel = 6`, then `save`
   (band/channel numbers to taste).
4. **Handy for the bench:** `set vtx_low_power_disarm = ON` — verbatim, *"If ON and the flight
   controller is disarmed, the video transmitter output power will be set to its lowest value
   (vtx_power=1)."*
5. **Or use the OSD menu on your goggles:** enter the OSD menu (throttle centre + yaw left +
   pitch up), go to **Feature → VTX SA** (SmartAudio) or **VTX TR** (Tramp), set **Band /
   Channel / Power** (choose the lowest power), then **SET → Confirm**. Turn on the "VTX
   Channel" OSD element to see the current channel and power on screen.

Sources: Betaflight VTX guide <https://betaflight.com/docs/wiki/guides/current/VTX> (all quotes
above) and the OSD walk-through <https://oscarliang.com/vtx-control/>.

### B) With the button on the VTX

Many VTXs have a single button. Betaflight's documented button pattern (hold, then release):

| Hold the button for… | What it does | LED flashes |
|---|---|---|
| 25 ms – 1 s | Cycle **channel** | 4 |
| 1 s – 3 s | Cycle **band** | 3 |
| 3 s – 5 s | Cycle **power** | 2 |
| 5 s or more | **Save** to the flight controller | 1 |

Verbatim: *"While the VTX button is held the STATUS 2 LED will flash N times per second
indicating the action that will be taken when the button is released."* and *"The VTX button
works with ALL VTX systems including onboard RTC6705, Tramp and SmartAudio."* So a short press
changes channel, a longer press changes band, longer still changes power.
Source: <https://betaflight.com/docs/wiki/guides/current/VTX>

> **`not found`:** the exact hold times vary by brand on **stand-alone VTX modules**. Each
> module's own manual is the authority there — this guide lists the Betaflight pattern, which is
> the common one, but check your module's manual for its own timings.

---

## 4. Quick checklist for this project

1. Camera set to **NTSC** (section 2), or a camera that is NTSC already.
2. VTX at its **lowest power** — POWER 1 / 25 mW (section 3).
3. A **channel** you know, from the table the start script scans (e.g. `R1 = 5658 MHz`; the full
   list is in `release/v0.3.1/analog_start.sh`).
4. Keep the drone **a few metres from the goggles** on the bench (project README).

---

*Built for issue #48. Sources were opened and confirmed during research; honest `not found` /
"not verified" notes mark the places where a maker's own page could not be read and the paper
manual in the box is the final word. Reference files: `release/v0.3.1/README.md`,
`release/v0.3.1/analog_start.sh` (the channel table), `docs/contribute/README.md`.*
