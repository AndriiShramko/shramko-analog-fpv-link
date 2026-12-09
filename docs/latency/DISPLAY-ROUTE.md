# Display route study for Goggles 3 analog (2026-12-09 night)

Everything here is a model unless it says "measured". Glass-to-glass (G2G) has not been measured yet; the loop test
in drone window 2 will do it. Camera type (PAL or NTSC) is named for every number.

## 1. Where the milliseconds go (PAL camera, today's chain, model)

| Stage | Cost | Note |
|---|---|---|
| Camera field sampling | 10.0 mean (NTSC 8.3) | a point is read once per field; physics |
| Camera pipeline and exposure | about 2 | our camera is not measured |
| CVBS line, VTX, RF, DDC | 0.1 | |
| Wait for the 1 ms record to close | 0.5 | |
| Radio-core kernel and USB write | 0.8-1.0 | measured cycles, assumed lag |
| Record holes | coverage 87-90 % | a lost line stays stale for a field |
| Listening share (stock idle scan) | drone heard about 40 % of the time | mute-lock work, see journal |
| USB and reap | 0.1-0.3 | estimate |
| Decode on the A55 | replay age p50 0.75, p99 1.04 | measured |
| Row publish to the plane | p50 0.035, p99 0.25-0.50 | measured |
| Scan-out wait (front buffer, free-running 100 Hz) | 5.0 mean | pop period measured 9.99 ms |
| Display chain after the plane, panel | about 0.1 assumed | a frame store would add about 10; unknown |

With full listening and no holes the model gives 19.1 mean / 29.6 p95 (PAL). Our receiver-plus-display part alone
(line out of the decoder to light) is 7.1 mean / 13.1 max in the model.

## 2. Scan direction

The panel scans along our plane rows (1080 lines of 1920 pixels), top to bottom, so racing the beam is valid: the
floor is not a whole panel frame. The native mode (100.079 Hz) scans its 1080 rows in 9.705 ms. A PAL field delivers
its picture over 18.43 ms (NTSC 15.38 ms). The difference of 8.73 ms across the height means locking the 100 Hz
mode to the camera helps only the row it is phased for; for the whole picture the model gain is about 0.4 ms, so we
do not do it. Rolling rows are checked by the loop test with top and bottom bands.

## 3. Why under 10 ms mean glass-to-glass is impossible with an analog camera

An analog camera samples each point once per field. That costs 10.0 ms on average for PAL and 8.3 ms for NTSC, and
the camera pipeline adds about 2 more. With an ideal receiver the PAL floor is about 12 ms (10.6 with a very fast
camera) and the NTSC floor about 10.3 ms. So a mean under 10 ms glass-to-glass cannot happen, whatever we build.

What can be under 10 ms:
- **Our own part** (receiver plus display): 7.1 mean today in the model, 3.2 mean / 4.7 max with a display locked to
  the camera. That is the 5 ms dream, for our part.
- The G2G minimum (best single event): 3-4 ms.
- The share of events at or below 10 ms: 7 % now, 24-29 % in the best options.

The 20 ms mean target stays reachable: with listening and coverage near 100 %, the model says PAL 19.9 / 30.4 and
NTSC 18.2 / 27.5 (mean / p95). PAL is close to a coin flip against 20; NTSC has more margin. The best whole chain in
the model is NTSC with the 59.912 Hz mode locked to the camera, 13.6 / 21.1, but that rests on unchecked
assumptions (row-arrival jitter, a mode slightly faster than the camera). We report G2G and our part separately.

## 4. PAL against NTSC

NTSC wins by about 1.7 ms on the sampling wait and has a shorter field scan (15.38 against 18.43 ms). The
loop test needs one series on each. The camera must be switched by its on-screen menu once.

## 5. The thin dji_glasses layer

The rule "never restart dji_glasses" was our own precaution of 2026-12-08, not a DJI rule. The "three crashes means
safe mode" behaviour belongs to the mod loaders (natartos, OpenDJI), which fall back to stock themselves. Goggles
Link restarts dji_glasses in every session.

Decision: use dji_glasses as a thin control layer, not as the display path. Our writer keeps the picture in plane 4
(the VIDEO0 plane, front buffer); moving the picture into dji_glasses would gain nothing and feed it through a
slower compositor tick. The layer adds 0 ms to the mean in the model and prevents:
- the 59.912 Hz panel mode (+3.3 mean, +5.4 p95);
- screen-off while the goggles are not worn (matters for the loop test with a camera at the eyepiece);
- later rewrites of a camera-locked timing.

Plan in outline:
1. Our own passive mod only logs the display timing, output and plane-blend calls and counts frames, always
   forwarding every frame at once.
2. A guard holds the native 100 Hz mode while our analog heartbeat is fresh and lifts by itself when it stops.
3. A menu (analog on/off, band, channel) and auto-start, later, after the 20 ms gate. Menu ideas are ported from
   OpenDJI (MIT) with credit; the GUI-transparency pattern comes from natartos (credit zuim).

Safety procedure in outline (details are in our private working notes; the rules are):
- one operator, with the goggles locked against other users, and the owner at home;
- snapshot of the state first, our writer stopped, hook and radio left alone;
- our own respawn loop with our own build only; at most 3 starts in 120 s, then stock start;
- at most 3 restart cycles per session; one failed cycle ends the route for that session;
- rollback to stock without a power cycle, confirmed by the service property and by no maps of our files;
- never suppress or delay a frame push, never touch other DJI services, never load other projects' binaries.

## 6. Firmware

We stay on 01.00.1400. Our radio hook and bring-up are verified only there, a rollback from 1600 is unverified, and
a public report shows a black screen on 1600 with a display hook. One firmware research agent was stopped by its
model's safety safeguards; no firmware change follows from it.

## Credit

AnalG3N (MIT) and free-visor for the radio, mute-lock and scan-cycle groundwork; OpenDJI (MIT) and natartos for the
interposition patterns.
