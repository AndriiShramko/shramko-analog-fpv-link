# What it is, and the state on 2 January 2027

Somebody flies a small analog drone in a room. In DJI Goggles 3 they are to see gates that are not there: the gates stand still in the room, and one flies through them. This page is true on the day in its title. Newer things stand in the README of the repository and in its closed pull requests.

## What works, and where it was seen

| What | Where | Result | Rule |
|---|---|---|---|
| Seven gates in a real flat, over the live video of a drone that was carried through it by hand; the map came from a pass with the same drone | DJI Goggles 3 with a laptop, 1 January | 9629 of 16306 answers had a place; every one in the good stretch of 130 s, gaps before and after it | `today.gates_in_a_real_flat` |
| The sample room, from a clean copy of the repository: look, gates, a flight over a recording | one laptop, no goggles, 2 January | a gate in 3586 of 3670 pictures, the first after 0.4 s | `today.sample_room` |
| One window, `ar.py open`; gates moved with the mouse and changed during a flight; the map made in the background waits for a flight | one laptop, 1 and 2 January | works; the change during a flight has been tried with a recording only | `today.gates_by_mouse` |
| Gates over the live video of an analog drone that stood on a table before a monitor with a film of a flight through a scanned room | DJI Goggles 3 with a laptop beside them, twice ten minutes, 31 December | up to 17 gate frames in sight at once, all drawn, no field lost by the receiver; **but the gates jump** | `today.shown_over_a_live_drone` |
| The place in a map out of a pass with the drone, and a map made on the way, `ar.py fly` with a recording in place of the goggles | one laptop, 1 January | it starts, answers and ends clean; how steady the gates are is not judged by it | `today.nothing_to_install`, `place.map_first` |
| The whole way: analog signal, real receiver code, place of the camera, gate drawn | one PC, drawn room and scan of a real room, 29 December | answer 39 to 44 ms after the picture for half, gate about 3 points off in a picture 1440 wide, none in a wrong place | `today.whole_chain_numbers` |
| One gate on the panel of the goggles, over a stored flight | DJI Goggles 3 on a table, firmware 01.00.1600 | told to stop ten times, gone within 80 to 100 ms each time | `goggles.stop_measured` |
| One gate beside the live analog receiver | the same goggles, ten minutes | at most 0.02 % of the receiver's pictures lost | `goggles.ten_minutes_beside_analog` |
| No gate in the map of another room | PC, 17 626 pictures | none | `place.wrong_room_gives_no_gate` |

"Drawn room" means made by a program, with a made-up analog signal played into the real receiver code. It is the kindest case: no faults of a scan, no changing light, no bent lines of a fast camera.

## What does not work, or was never tried

- Nobody has flown with it: every walk was by hand, and slow.
- Over live video the gates jumped on 31 December and still tremble, worst when the picture turns; in the fastest turns they go away for 0.5 to 1.6 s. A map out of a pass with the drone may tear where it was turned fast.
- 3D things with faces and light are drawn, but their look changes from second to second, because the time for drawing runs out.
- The layer in this folder, `far-layer-21`, draws a whole track. It is newer than the one of the last shows, is cleared for a table, a drone in the hand and sitting, and drew the gates of the flat on 1 January.
- It is an alpha: a folder, no installer. One command, `ar.py`, says what is missing on a PC, puts the parts together and opens the window; with the sample or a recording it needs no goggles. `fly --no-map` makes the map on the way, has run on a PC only and is **a trial: its gates do not hold yet**. In a calm walk with our drone there was a place 98 % of the time, but the turns were wrong by as much as 98 degrees; in a fast one there was a place 44 % of the time, and the turns were wrong by 8 degrees (two recordings, 1 January 2027). The receiver that hands its pictures on, Shramko Analog FPV Link v0.11.0-alpha, is not out yet.
- Ending the drawing by force beside live video is not passed: the test that judged it was itself too slow (`goggles.failed.gap_judged_by_slow_reading`).
- A start 25 minutes after power-on hung once; the newer source holds its memory, and that was tried on a PC only (`goggles.failed.drawing_hung_after_power_on`).
- That a gate stands exactly in its place on the goggles' own screen is not proven.
- Other goggles, other firmware, PAL cameras: not tried. Times come from one RTX 4090 and, for the whole chain in the drawn room, from one RTX 4070 with 12 GB; no smaller card was tried, and there are none yet from the laptop of 31 December.

## What a person needs for the whole of it, later

DJI Goggles 3; Shramko Analog Link in a version that hands its pictures on; a small drone with an analog NTSC camera whose lens `ar.py scan` finds in the pass through the room; Windows with WSL2, and for a 3D scan an NVIDIA card; a map of the room (a scan as Gaussian splats, a slow pass with the drone, or none: then it is made on the way); a USB cable. For helping a PC is enough.

## How to say it to a person

Say: "On 1 January seven gates stood in a real flat in real goggles, over the video of a drone that was carried by hand. There were gaps, and the gates tremble in quick turns. Nobody has flown with it. On your PC you can try a sample room today, without goggles. You can help to get it there." Do not say: ready, safe, supported, soon. It is not a flight aid, and it is not made, approved or supported by DJI.
