# Prepare your analog drone: NTSC and the lowest video-transmitter power

Before you try [Shramko Analog FPV Link](../../release/v0.3.1/README.md) there are two small things to set on your
drone, and every piece of gear does them a little differently. This page collects the steps for common gear so you
can get past them before the goggles even come out. Where a maker's page does not say something, this page says
*not found* rather than guess — an honest gap beats a wrong step. If you know the answer for a piece of gear that is
marked *not found*, please [add it](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues).

The project shows an analog picture in **NTSC only**, and asks for the video transmitter at its **lowest power**
([release README](../../release/v0.3.1/README.md), "Start, step by step"). So: set the camera to NTSC, and set the
transmitter to the lowest power and to a channel the start script knows (its 68-channel table is in
[`analog_start.sh`](../../release/v0.3.1/analog_start.sh)).

## Is my camera NTSC or PAL?

NTSC and PAL are the two analog video standards — the two "languages" an analog camera and the goggles have to agree
on. If they do not match, you get no picture, or a black-and-white picture that rolls or flashes. Three ways to find
out which one your camera is set to:

- **The camera's own menu or on-screen display.** Most FPV cameras with an OSD have a *System*, *TV System* or
  *Video Format* entry in their menu that shows NTSC or PAL. This is the quickest check.
- **The maker's specification.** The product page or manual lists the video system as NTSC, PAL, or "NTSC/PAL
  switchable". The table below collects what the makers state.
- **By eye, once it is on the goggles.** A PAL picture on an NTSC setting (or the reverse) looks wrong — rolling,
  flashing, or the picture height is off. This project decodes NTSC only, so set it to NTSC.

## The common cameras and whoops, and how to set NTSC

The links below were opened and checked on 13 December 2026. "Switchable" means the camera supports both NTSC and
PAL; the exact button or menu step is in the manual the link points to. Where the pages I checked do not state the
video system, the row says *not found* — please report what your gear does.

| Camera / whoop | NTSC or PAL, and how to set it | Manual / product page |
|---|---|---|
| RunCam Nano 4 | **NTSC only** — there is nothing to switch; it is already NTSC. (The product name itself says "NTSC Only".) | [runcam.com product page](https://runcam.com/products/runcam-nano-4-ntsc-only) |
| Caddx Ratel 2 | **NTSC and PAL, changeable.** The product page states "Video Format: NTSC & PAL (changeable)"; the exact step is in the manual. | [caddxfpv.com support page](https://en.caddxfpv.com.cn/support/ratel-2.html) |
| Foxeer Razer Micro | **PAL/NTSC switchable.** The product page states "TV System: PAL/NTSC Switchable"; the exact step is in the manual. | [foxeer.com product page](https://www.foxeer.com/1200tvl-foxeer-micro-razer-fpv-camera-pal-ntsc-switchable-1-8mm-lens-4ms-latency-g-265) |
| RunCam Phoenix 2 | The manual covers the camera's settings; check its *System* / *TV System* menu for NTSC. | [RunCam Phoenix 2 manual (PDF)](https://dl.runcam.cn/runcam/download/manual/Phoenix_2-Manual.pdf) |
| BetaFPV Meteor65 (C03 camera) | *not found* — the product page lists the C03 camera and M03 VTX but does not state the video system. Check the camera's OSD menu, or report what yours does. | [betafpv.com product page](https://betafpv.com/products/meteor65-brushless-whoop-quadcopter-1s) |
| Happymodel Mobula6 | *not found* — the manual page is a download hub and does not state the camera's video system inline. | [happymodel.cn Mobula6 manual page](https://www.happymodel.cn/index.php/2020/01/07/manual-documents-for-mobula6/) |
| EMAX Tinyhawk II | *not found* — the support page covers firmware, CLI and binding, not the camera's video system. | [emaxusa2.freshdesk.com Tinyhawk II manual page](https://emaxusa2.freshdesk.com/support/solutions/articles/19000108757-tinyhawk-ii-rtf-bnf-manual-firmware-cli-binding) |
| GEPRC Tinygo | *not found* — the downloads page offers the binding and remote-controller manuals, not a camera video-system setting. | [geprc.com Tinygo downloads page](https://geprc.com/downloads/tinygo/) |

If your camera or whoop is not in the table, the quickest check is its own OSD menu (look for *System* or *TV
System*), and then please [tell us](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) so the table can
grow.

## Set the video transmitter to the lowest power and a channel

The start script wants the transmitter at its lowest power (so the signal is clean at a few metres) and on one of its
68 channels. Two ways to set it:

**From Betaflight** (for a quad whose flight controller talks to the transmitter over SmartAudio or Tramp). In the
Betaflight Configurator open the **Video Transmitter** tab: load the VTX table for your transmitter, then pick the
**band**, the **channel** and the **power** — choose the lowest power level and a channel that matches one the start
script scans. The same settings are also CLI commands (`vtx_band`, `vtx_channel`, `vtx_power`), and you can change
them in flight from the **OSD menu** using the transmitter's sticks. Betaflight talks to the transmitter over
**TBS SmartAudio** or **IRC Tramp**, so the VTX table you load has to match your transmitter.
([Betaflight VTX guide](https://betaflight.com/docs/wiki/guides/current/VTX),
[Betaflight SmartAudio guide](https://betaflight.com/docs/wiki/guides/current/SmartAudio).)

**With a button.** Some flight controllers and transmitters have a physical **VTX button** you press to cycle the
power and channel; the Betaflight VTX guide mentions this for certain flight controllers. *not found* for a
transmitter-button method that works across brands — it depends on your radio and transmitter module. Please report
your transmitter model and what its button does, and the page can say.

Whichever way you set it, the goal is the same before you start the script: **lowest power**, and a **channel from
the start script's table** (or let the script scan and find it for you).