# 10-11 December 2026: from noise to a clean picture (v0.2)

v0.1 put an analog camera's picture into DJI Goggles 3, but it was noise and sparkle. This page is how it became
clean, problem by problem. All numbers are from my goggles (firmware 01.00.1400), a drone with an NTSC camera on
R1 5658 MHz, and replays of its recorded signal. Pictures are frames from the decoder's screen buffer unless I say
otherwise.

![A drone camera looking at a test chart, received by DJI Goggles 3: a clean black-and-white picture with the drone readouts](img/2026-12-11-gain0-clean-frame.png)

*Where the night ended: gain index 0, a still frame from the decoder's screen buffer.*

## The problems and how they went

| Problem | What I did | Result |
|---|---|---|
| Window 4 (10 December, evening), the v0.1 decoder: not flyable | 260 s of drone: test chart, a raw recording, flashes | No chart in 7 frames; lines missing for 25-60 ms about 10 times a second; no latency (the probe needs continuous rows). I kept the recording as the standard replay source |
| Which rows are damaged? | Replayed that recording on the goggles through the whole chain | 66 % of the noisy rows fell into one window of the capture ring, the one the radio's own DMA writes into (about a quarter of the ring) |
| Skip that window | Decoder r12 with `fmask` | Noisy lines -71 %, horizontal re-locks -80 %, frame re-locks 292 -> 9 (24 s replay). With `fmask` off r12 decodes byte for byte like r11 |
| A fine beat texture everywhere | Light smoothing along and across the lines (`hlp`, `vlp`) and a look at the spectrum | The texture is a receiver spur about 1.1 MHz from the tuning frequency, present with the drone off. The filters soften it; they do not remove it |
| Still noise with the drone close (window 5) | Raw I/Q samples with the drone on | The samples lay on a line instead of running around a circle: the phase that carries FM video was destroyed |
| "The samples wrap in our compact record format" | Counted the saturated samples | I and Q do clip at the limit, but only 0.01 % of them: not the cause |
| Turn the receiver down: gain index 9 | Wrote the gain the way AnalG3N does | Noisy lines 27 % -> 18 %. The register changed, the level did not drop |
| **Gain index 0** (window 6, drone 3-5 m) | Same decoder, 24 s each | Noisy lines 16.7 % -> **0.4 %** (884 of 224208), horizontal re-locks 280 -> 50, frame re-locks 18 -> **0**. A clean room scene with the drone's text |
| Gain or antenna? At gain 0 antenna B carried most lines | Window 7, same stand as window 5, gain 0 with both antennas, then antenna A alone | Both: **0.8 %** noisy, chart in 7 of 7 frames. A alone: 4.7 %, chart in 6 of 7 (stock gain with A: 26.5 %, no chart). Gain is the main cause; antenna B adds to it |
| Putting it in a package people can run | Start sets gain 0 on both receiver chips and reads it back; every exit path writes DJI's value back | Without a drone: set and read back, restored 22/22, `RESTORED` |
| The stop script said "NOT FULLY RESTORED" 30 s later | Read the registers with no writes of ours | In DJI's digital mode DJI's own automatic gain moves the live value (6, 8, 22, 40 within seconds). The stop check now looks at the gain table and that no value of ours is left |

![Drone 3-5 m away: stock gain and gain 0](img/2026-12-11-3to5m-stock-vs-gain0.png)

![The close stand, camera on a test chart: stock gain, gain 0, gain 0 with antenna A alone](img/2026-12-11-stand-stock-vs-gain0.png)

![Raw I/Q samples: drone off, drone on, and how it should look](img/2026-12-11-iq-scatter-overload.png)

## Looking through the goggles with the drone (about 01:15)

The package started, the gain read back as set, and 8700-9400 lines per second reached the screen. In the right
eyepiece the picture is clean. It is also **black-and-white**, and when the drone pans I see **a wave of rows
refreshing in turn, from bottom to top**. Flying with this is not realistic yet.

The run ended with `RESTORED`: the gain settings read back 22/22, the check in DJI's digital mode passed, DJI's app
kept running and left no new crash dumps.

The numbers above (noisy lines) do not catch this: they judge single lines, not how a moving picture is put on the
screen. So the next work is on the display path, with a test that can see the wave.

## The rolling wave: two causes (found the same night)

Found with a PC model of our path (a synthetic camera signal with a moving bar, our decoder and writer code, a model
of the 100.08 Hz panel), then **reproduced and fixed on the goggles with a replayed signal, no drone**. The live check
with a drone is still to come.

![Four combinations of capture ring and writer: only the new ring with field-by-field display gives a straight bar](img/2026-12-11-wave-causes.png)

1. **The wave comes from the data.** v0.2 reads a 16 ms capture ring, and another DMA of the radio writes into 4 ms
   of it. The decoder skips that part (`fmask`), so there is a 4 ms hole every 16 ms. An NTSC field is 16.68 ms, so the
   hole lands about 10.7 lines earlier in every field: a band of rows that do not refresh climbs the screen, and the
   rows in it stay old for about 6 fields. On a pan that is a slab climbing the picture. In the model 23 % of the rows
   on screen are 2 or more fields old.
2. **A tear on top.** The writer draws into the buffer the panel is scanning. On a clean stream 29.7 % of the panel
   refreshes show a crawling one-field tear.

**The fix:** a capture ring without the foreign window, plus a writer option `--fsync` that puts each field into a
buffer the panel is not showing. In the model: 0.3 % old rows, no tear, about 4.8 ms more delay. v0.2 does not have it.

**On the goggles:** the same synthetic pan, replayed in real time through the decoder and the real writer onto the
right eyepiece, filmed with a GoPro.

![Eight GoPro frames each: with v0.2 the bar breaks and a slab shifts, with the fix the bar stays straight](img/2026-12-11-wave-goggles-before-after.png)

- v0.2 (old ring, rows written into the frame on screen): the bar breaks, with a shifted slab in every frame.
- New ring plus `--fsync`: the bar stays straight, with only small notches. The writer shows a field once row 109 of
  240 is in; 891 of 893 fields went out that way, with 0 errors.

AnalG3N shows whole fields at vsync through DJI's compositor, so it has no tear; it reads the same old ring.

## Latency: closer, still not proven

Window 7, 436 screen flashes in 120 s on the clean picture: a response shows 35-55 ms after the flash (median about
48 ms), and 40 time-shifted schedules never reach it. But the probe caught it on only 19 % of the flashes and my test
needs 25 %, so I do not call it a measurement. The probe misses about half of the flashes; that is being fixed.

## v0.3.0-alpha: live with the drone

The same morning the fix went into a package, [v0.3.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.0-alpha): ring C (hook r13) and the whole-field
writer. The start also became stricter: up to 6 radio bring-ups, one is accepted only at 88 % coverage or more with
fewer than 1000 tracker rejects.

First live run with the drone, 15 minutes on R1: ready after 4 bring-ups (188 s), 7.7 minutes of drone signal at about
8970 video lines per second, capture coverage about 83 % while the drone was on, no foreign samples in any second,
`RESTORED` at the end. A second 20-minute run armed after 3 bring-ups. The rolling wave is gone, and I found the
picture flyable.

What I still see: fat and thin bars that flash now and then at different places, with what looks like a mirrored piece
of the picture from another part of the frame. Help wanted: [#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).

Not measured on v0.3: the latency. Here I pause my own development for a while.

## v0.3.1-alpha: the flashing bars

**Problem.** With the drone on, bars flashed across the picture.
**Cause.** The radio's dump writer for ring C stalls for 1-7 ms while there is a signal, and did not mark it. The
decoder took the samples as continuous and put rows in the wrong place ([#45](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/45)).
**Fix.** The hook now adds each stall to the sample index and flags the record (daemon flags 336281737), the daemon
r13gw handles the gap, and the decoder runs with `dec7=64`.

Replay on the goggles, v0.3 against the fix: lost horizontal sync 468 / 0, vertical drops 377 / 0, unplaced lines
58036 / 127. Live with the drone: armed on the first bring-up (coverage 93.8 %), rows refreshed 82.2 % on average
(75-88 %, about 66 % before), about 11800 lines per second, foreign 0 % in every second
([per-second lines](../data/2026-12-11-bars-fix-live-status.txt)).

What I saw: the bars are much smaller. On fast turns left, right, up and down the screen still splits into horizontal
bands, some of which lag. Calm flying is fine.

**Second problem.** Every two minutes the screen went black for a few seconds, where one live piece ended and the next
started. **Fix:** one daemon and one writer now run for the whole session (up to 30 minutes per run). Run on the goggles:
420 s with no restart and no gap in the per-second lines, then a clean restore (drone off in that run).

**Third problem.** Right after the goggles were switched off and on, the start refused after 3 minutes with
`dji_glasses not running`, although DJI's screen was up. This was in v0.2.0 and v0.3.0 too.
**Cause.** On a fresh boot SELinux is enforcing, and our root shell cannot see DJI's processes. Every hardware run
before this one happened in a boot that was already permissive, so nothing caught it.
**Fix.** The script asks Android's init for the service state (`init.svc.dji_glasses`), and the tests now include the
enforcing boot. **The check that was missing:** one start on a freshly switched-on pair of goggles before a release.

Here I stop for now: a working solution with flaws. The open problems are tasks in [#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).

## Open after this night

- Bands that lag on fast turns (what is left of the flashing bars). Then colour.
- Range: gain 0 was tested up to 5 m. Far away a higher gain may be needed; an automatic gain is the plan.
- Lines still missing: about 9300 of NTSC's 15734 per second reach the screen.
- The receiver spur texture.
- Why the radio's raw ADC samples look clean while the samples after its processing collapse.
- The first proven glass-to-glass number, then the way to 20 ms or less.

The gain method is from [AnalG3N](https://github.com/0x796935/AnalG3N) (MIT-era code, commit `0df2675`).
