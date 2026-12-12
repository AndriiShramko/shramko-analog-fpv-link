# Prepare your drone: NTSC and the lowest power

Before you put the goggles on, two small settings on the drone make the difference between a picture and no picture.
This release shows **NTSC only** (the other common analog standard, PAL, is not decoded yet — see the release
[README](../../release/v0.3.1/README.md), "Known issues"), and it wants the **video transmitter on its lowest power**
so the bench does not disturb the neighbours and the receiver is not overloaded. This page tells you, in plain words,
how to check the camera's TV standard, how to switch common analog cameras to NTSC, and how to set the transmitter's
power and channel. Where a source was not found, the line says "not found" — an honest gap beats a guess.

A few words first. **NTSC** and **PAL** are the two analog TV standards; NTSC is about 60 pictures (fields) a second,
PAL about 50. The **video transmitter (VTX)** is the part on the drone that sends the picture by radio; its **power**
is how loud it "shouts" (25 mW, 200 mW, 800 mW …), and its **channel** is which of the 5.8 GHz radio channels it uses.
**Betaflight** is the free software for the drone's flight controller; its Configurator runs on the PC.

## How to tell whether your camera is NTSC or PAL

- The camera's own menu says so. Most analog FPV cameras have a small menu (reached with a button on the camera or a
  "menu board" that comes with it) with a **TV System** or **TV Mode** entry that reads NTSC or PAL.
- The label or the model name sometimes says it. Some cameras are sold as "NTSC ONLY" or "PAL ONLY"; those are fixed
  — there is no switch.
- In these goggles it shows itself: this release decodes NTSC only. If the camera is on PAL, the picture will not lock
  correctly (it will be wrong or absent). The release README says to "set the camera to NTSC" for this reason.
- If you have a monitor or an oscilloscope that shows the field rate, NTSC is about 59.94 fields per second and PAL
  about 50.

If your camera is already NTSC, you are done with this part. If it is PAL, switch it with the steps below.

## Switching common analog cameras to NTSC

Find your camera (or the one on your ready-to-fly whoop) in the table. The steps are quoted from the maker's own
manual or help page, linked in the last column. Open the link before you trust the steps — manuals change between
versions.

| Camera | How to switch it to NTSC | Manual / source |
|---|---|---|
| RunCam Eagle | On the camera's OSD menu (TV System). | RunCam help center: [How to switch PAL/NTSC on RunCam Eagle](https://support.runcam.com/hc/en-us/articles/115005662847-How-to-switch-PAL-NTSC-on-RunCam-Eagle) |
| RunCam Split | Via the app: App > Settings > AV-OUT SETTING > TV Mode > NTSC. Or via the OSD menu: OSD Menu > TV OUT > TV Mode > NTSC. | RunCam help center: [How to switch PAL/NTSC on RunCam Split](https://support.runcam.com/hc/en-us/articles/115012478628-How-to-switch-PAL-NTSC-on-RunCam-Split) |
| RunCam Hybrid 4K (and Hybrid 2 Split HD) | In the SYSTEM menu, press the middle button to switch NTSC/PAL; it works only after you exit the menu and reboot the camera. | [RunCam RC Hybrid 4K manual (PDF)](https://manuals.plus/runcam/b08npckxg2-rc-hybrid-4k-fpv-and-hd-recording-camera-manual.pdf) |
| RunCam Nano 4 | NTSC ONLY — it is already NTSC and has no switch. Nothing to do. | [RunCam product page](https://runcam.com/) (the model is labelled "NTSC ONLY") |
| Caddx Ratel 2 | NTSC/PAL switchable with the included menu board: open the menu board, set TV System to NTSC. | [Caddx Ratel 2 manual (PDF)](https://fpvitem.de/wp-content/uploads/2021/06/caddx-ratel-2-manual.pdf), also [manuals.plus](https://manuals.plus/asin/B08T74F3WB) |
| Caddx Ratel Pro | NTSC/PAL switchable (the Ratel family uses the menu board / OSD menu, as above). | [Caddx Ratel Pro product page](https://www.caddxfpv.com/products/caddxfpv-ratel-pro-analog-camera) |
| Foxeer Razer Mini | PAL/NTSC switchable. The product page confirms it; the exact button/menu steps are in the Foxeer Razer manual (the online manual covers the OSD menu; the TV-system step is in the printed manual). | [Foxeer Razer product page](https://www.foxeer.com/1200tvl-foxeer-mini-standard-razer-fpv-camera-pal-ntsc-switchable-4ms-latency-g-266), [Razer manual (PDF)](https://download.foxeer.com/Razer_Cam_Manual.pdf) |
| Foxeer Razer Micro | PAL/NTSC switchable, same family and same manual as the Razer Mini. | [Foxeer Razer manual (PDF)](https://download.foxeer.com/Razer_Cam_Manual.pdf) |

**Ready-to-fly whoops** (BetaFPV Meteor / Cetus, Happymodel Mobula, and the many others): these carry a small
camera-and-transmitter board that is sold either as NTSC or as PAL, and on many of them the standard is fixed at the
factory and there is no switch. **not found** — a single switching procedure that covers all of them. Check the label
on the board or the product page you bought it from; if it says NTSC, you are already set.

## Setting the lowest power and a channel

The start script scans the 68 channels in its own table and tunes to the strongest one that carries video, so you do
not have to match a channel exactly — but setting the transmitter to a calm channel and its lowest power (or **pit
mode**, the bench power) is what the release asks for. Two ways to do it:

**From Betaflight on the PC** (the [Video Transmitter tab](https://betaflight.com/docs/wiki/app/vtx-tab) in the
Configurator):

1. In the **Ports** tab, turn on **VTX telemetry** for the UART your transmitter is wired to. The Betaflight docs are
   blunt about it: "It is important to have VTX Telemetry (SmartAudio or Tramp) enabled in the Ports tab to use this
   feature." Without it, neither the Configurator nor the OSD menu can talk to the transmitter.
2. Open the **VTX** tab. Pick the **band** and **channel**, then pick the **power** level — choose the lowest one, or
   turn on **pit mode** ("a very low power mode to let the quad be on at the bench without disturbing other pilots.
   Usually the range of this mode is less than 5m").
3. Click **Save** to write it to the flight controller. The **Current Values** box then shows the live band, channel,
   frequency and power, so you can see it took.

**From the transmitter, without a PC:** with VTX telemetry (SmartAudio or Tramp) enabled as above, the flight
controller's OSD menu (seen through the video, in these goggles) lets you change the band, channel and power in the
air with the transmitter's stick commands — open the OSD menu, go to the VTX page, and step the power down to its
lowest. Some transmitters and some VTX boards also have a physical button or a 3-position switch for the VTX power;
if yours does, that is the quickest way on the bench. The Betaflight VTX page above is the source for the OSD-menu
route.

If your transmitter is **not** controlled by SmartAudio or Tramp (some older or budget transmitters are not), the
power and channel are set by a small jumper or button on the transmitter board itself, or by the Betaflight VTX table
alone — **not found** here as a single procedure, because it depends on the exact transmitter board. The Betaflight
VTX tab is still the place to check what your flight controller thinks the power and channel are.

## A note on the channel the script uses

The start script's channel table (lines 64-69 of `analog_start.sh`) names the 68 channels it scans, for example
`R1=5658`, `R2=5695` … `X8=5200` (band letter + number = a frequency in MHz). With `--channel R1` or `--freq 5658`
you tell the script to skip the scan and go straight to that channel; without it, the script scans and picks the
strongest channel that carries video. So set your transmitter to any channel in that table (or leave it on a common
one such as R1, 5658 MHz) and the script will find it.