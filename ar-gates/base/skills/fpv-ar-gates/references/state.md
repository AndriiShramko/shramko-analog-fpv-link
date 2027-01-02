# What it is, and the state on 2 January 2027

Somebody flies a small analog drone in a room. In DJI Goggles 3 they are to see gates that are not there: the gates stand still in the room, and one flies through them. This page is true on the day in its title. Newer things stand in the README of the repository and in its closed pull requests.

## What works, and where it was seen

| What | Where | Result | Rule |
|---|---|---|---|
| Seven gates in a real flat, over the live video of a drone that was carried through it by hand; the map came from a pass with the same drone | DJI Goggles 3 with a laptop, 1 January | for 130 s in a row every answer had a place; over the whole walk 9629 of 16306 | `today.gates_in_a_real_flat` |
| Gates without a scan, the map made while the drone moves, `ar.py fly --no-map`, over a film of a walk through a scanned room | DJI Goggles 3, 2 January | the gates came 36 s after the film began, once the walk began; they stood and were drawn. Their size is a first guess, in three recordings between 0.66 and 1.7 of the true one; Bigger and Smaller change it by 10 % a press | `today.your_room_at_once` |
| The test room for agents, from a clean copy of the repository: look, gates, a flight over a recording | one laptop, no goggles, 2 January | a gate in 3586 of 3670 pictures, the first after 0.4 s | `today.sample_room` |
| One window, `ar.py open`; gates moved with the mouse and changed during a flight; the map made in the background waits for a flight | one laptop, 1 and 2 January | works; gates were changed during a flight over real DJI Goggles 3 too | `today.gates_by_mouse` |
| A camera of any kind on the PC, `ar.py fly --camera`: a film took its place, Shramko Goggles Link brought the window with the gates into the goggles | DJI Goggles 3 with a laptop, 2 January | the gates stood there at 55 pictures a second | `today.any_camera` |
| The picture that the goggles show, whatever drone it comes from, read by the layer, `--video screen` | DJI Goggles 3, 2 January | 300 of 300 pictures clear, 53.5 a second; gates over it are next | `today.any_camera` |
| Gates over the live video of an analog drone that stood on a table before a monitor with a film of a flight through a scanned room | DJI Goggles 3 with a laptop beside them, twice ten minutes, 31 December | up to 17 gate frames in sight at once, all drawn, no field lost by the receiver; the cause of the trembling in turns is measured | `today.shown_over_a_live_drone` |
| The place in a map out of a pass with the drone, and a map made on the way, `ar.py fly` with a recording in place of the goggles | one laptop, 1 January | it starts, answers and ends clean | `today.how_to_start`, `place.map_first` |
| The whole way: analog signal, real receiver code, place of the camera, gate drawn | one PC, drawn room and scan of a real room, 29 December | answer 39 to 44 ms after the picture for half, gate about 3 points off in a picture 1440 wide, none in a wrong place | `today.whole_chain_numbers` |
| One gate on the panel of the goggles, over a stored flight | DJI Goggles 3 on a table, firmware 01.00.1600 | told to stop ten times, gone within 80 to 100 ms each time | `goggles.stop_measured` |
| One gate beside the live analog receiver | the same goggles, ten minutes | at most 0.02 % of the receiver's pictures lost | `goggles.ten_minutes_beside_analog` |
| No gate in the map of another room | PC, 17 626 pictures | none | `place.wrong_room_gives_no_gate` |

"Drawn room" means made by a program, with a made-up analog signal played into the real receiver code. It is the kindest case: no faults of a scan, no changing light, no bent lines of a fast camera.

## What comes next, and what to know until then

- **Free flight.** All walks were by hand, at a walking pace, or on a table, propellers off. Next: a free flight, slowly first, then race speed.
- **Gates that stand still in quick turns.** They tremble most when the picture turns; in the fastest turns they go away for 0.5 to 1.6 s and come back with the next sure place. The cause is measured, the cure is being built.
- **A map that holds together after a quick walk.** Where the drone is turned fast the map may tear. Since 2 January a second way is tried by itself then; it has mended turns of 168 to 211 degrees a second. For your person: turn slowly, and look at walls with things on them.
- **3D things with faces and light** are drawn. Next: a fixed share of the drawing time for each, so that their look stays the same from second to second.
- **The layer in this folder, `far-layer-23`,** draws a whole track, over an analog picture or over whatever the goggles show (`--video screen`). It is cleared for a table, a drone in the hand and sitting; on 2 January it drew the gates of a scanned room in Goggles 3 over the picture of Shramko Goggles Link.
- **The way to start:** one button, "Install and open" on the card "An AR race game in your own room" of Shramko Goggles Link, or the zip of the release and `start.cmd`; all is inside (`today.how_to_start`). Then they scan their own room with the drone and fly in it (`today.scan_your_room`), or try it at once without a scan (`today.your_room_at_once`). For goggles and an analog drone the zip of the receiver goes into Downloads, the window finds it. The receiver that hands its pictures on, Shramko Analog FPV Link v0.11.0-alpha, is in its last checks on our goggles.
- **Gates without a scan, `fly --no-map`,** are the second way, a quick try: recommend the scan, with it the gates stand better. Slow walking holds the place; a quick walk lost it after 10 s, and there the scan of the room carries the flight. Next: the true size from the start, and quicker turns. An open task for whoever likes it: `references/open-tasks.md`, task 15.
- **Two steps to repeat on a table:** ending the drawing by force beside live video, with a finer reading (`goggles.failed.gap_judged_by_slow_reading`), and a start 25 minutes after power-on with the source that holds its memory (`goggles.failed.drawing_hung_after_power_on`).
- **Numbers to add:** how exactly a gate stands on the goggles' own screen, the whole way from the camera to the eye, and the times of smaller cards. Measured are one RTX 4090 and, for the whole chain in the drawn room, one RTX 4070 with 12 GB.
- **Tested with** DJI Goggles 3, firmware 01.00.1600, and an NTSC camera. Other goggles get their picture from the PC through Shramko Goggles Link; its README says which.

## What a person needs for the whole of it

DJI Goggles 3; Shramko Analog Link in a version that hands its pictures on; a small drone with an analog NTSC camera whose lens `ar.py scan` finds in the pass through the room; Windows, 64-bit, and for a 3D scan an NVIDIA card with WSL2; a map of the room (none before: then it is made on the way; a slow pass with the drone; or a scan as Gaussian splats); a USB cable. For helping a PC is enough.

## How to say it to a person

Say: "On 1 January seven gates stood in a real flat in real goggles, over the video of a drone that was carried by hand, for more than two minutes without a break. In your own room you can begin today: one button, scan the room with the drone in a few minutes, pick a track, and the gates stand in it. In a hurry? Try it at once, without a scan; we are still working on that way. Free flight is the next step, and you can help to get it there." They ask whether they can fly with it now? Say that it was tested with the drone in the hand, propellers off, and that they begin the same way. Do not say: ready, safe, supported, soon. It is not a flight aid, and it is not made, approved or supported by DJI.
