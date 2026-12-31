# What it is, and the state on 31 December 2026

Somebody flies a small analog drone in a room. In DJI Goggles 3 they are to see gates that are not there: the gates stand still in the room, and one flies through them. This page is true on the day in its title. Newer things stand in the README of the repository and in its closed pull requests.

## What works, and where it was seen

| What | Where | Result | Rule |
|---|---|---|---|
| Gates over the live video of an analog drone that stood on a table before a monitor with a film of a flight through a scanned room | DJI Goggles 3 with a laptop beside them, twice ten minutes, 31 December | up to 17 gate frames in sight at once, all drawn, no field lost by the receiver; **but the gates jump** | `today.shown_over_a_live_drone` |
| The whole way: analog signal, real receiver code, place of the camera, gate drawn | one PC, drawn room and scan of a real room, 29 December | answer 39 to 44 ms after the picture for half, gate about 3 points off in a picture 1440 wide, none in a wrong place | `today.whole_chain_numbers` |
| One gate on the panel of the goggles, over a stored flight | DJI Goggles 3 on a table, firmware 01.00.1600 | told to stop ten times, gone within 80 to 100 ms each time | `goggles.stop_measured` |
| One gate beside the live analog receiver | the same goggles, ten minutes | at most 0.02 % of the receiver's pictures lost | `goggles.ten_minutes_beside_analog` |
| No gate in the map of another room | PC, 17 626 pictures | none | `place.wrong_room_gives_no_gate` |

"Drawn room" means made by a program, with a made-up analog signal played into the real receiver code. It is the kindest case: no faults of a scan, no changing light, no bent lines of a fast camera.

## What does not work, or was never tried

- Nobody has flown with it. No gate has stood in a real room, only before the monitor.
- Over live video the gates jump in all directions, worst when the picture turns: about 19 followed points carry them from field to field, and each is off by about half a pixel of the small copy they are followed in. A steadier way is being built and is not in the goggles yet; at three times the speed even that is not good enough so far.
- 3D things with faces and light are drawn, but their look changes from second to second, because the time for drawing runs out.
- The layer that was shown on 31 December is newer than the code in this folder and is not here yet. The one here draws three gates at most (`gates.three_at_most`).
- There is no package. The receiver that hands its pictures on has not been built for the goggles in a version for people.
- Ending the drawing by force beside live video is not passed: the test that judged it was itself too slow (`goggles.failed.gap_judged_by_slow_reading`).
- A start 25 minutes after power-on hung once; the newer source holds its memory, and that was tried on a PC only (`goggles.failed.drawing_hung_after_power_on`).
- That a gate stands exactly in its place on the goggles' own screen is not proven.
- Other goggles, other firmware, PAL cameras: not tried. Times come from one RTX 4090 and, for the whole chain in the drawn room, from one RTX 4070 with 12 GB; no smaller card was tried, and there are none yet from the laptop of 31 December.

## What a person needs for the whole of it, later

DJI Goggles 3; Shramko Analog Link in a version that hands its pictures on; a small drone with an analog NTSC camera whose lens was measured once with a printed board; Windows with WSL2 and an NVIDIA card; a scan of the room as Gaussian splats in true metres; a USB cable. For helping a PC is enough.

## How to say it to a person

Say: "On 31 December gates were drawn in real goggles over the video of a live drone, but the drone stood on a table before a monitor, and the gates jump. No gate has stood in a real room, and nobody has flown with it. You can help to get it there." Do not say: ready, safe, supported, soon. It is not a flight aid, and it is not made, approved or supported by DJI.
