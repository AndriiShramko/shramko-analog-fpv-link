# What is open, and how to take one

2 January 2027. Look into the issues with the label `ar-gates` and the closed pull requests first: a task may be done or taken. The numbers are only for pointing at. The newest layer, `far-layer-21`, is in the folder now; ask in the issue before you work on it, others do too.

## Without code

- **Say what you would like to fly through:** https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/375, two minutes, any language.
- **Fly in your own room and say where you got stuck:** https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/422, ten minutes, a Windows PC and a drone.
- **Build a race track with the mouse and send it:** https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/423.

An answer there needs a free GitHub account, which your person makes themself. Without one: `fpvar_share_link`.

## For a PC, no goggles

1. **Try it on your PC and say what broke.** The folders stand in one file (`folders.example.env`, rule `work.big_files_in_data`), and clean copies ran on our PC and on a tester's PC with Windows 11. Yours is next. Wanted: `bash tools/first_look.sh` and the checks of `references/checks.md` on another system, with its name and what came. Worth as much as code, and the best first task.
2. **Holes in the gate over bright edges.** Function `mask_text` in `goggles/layer/layer.c`. The text of a flight controller stands still on the screen while the room moves: that is what the mask can use. It must not cover real text: that is the hard half. Proved by: the share of the gate that is seen grows, `layer_text_tiles_wrong` stays as it is. Needs Linux or WSL and a compiler; the first look builds the layer and gives pictures to look at. Rule `gates.failed.text_mask`.
3. **A recording of a real analog picture that rolls, tears or fades.** Our tests make such faults up; a real one is worth more. Whoever has an analog receiver and a capture card can help without a line of code: some minutes with the drone far away, behind walls, with a second pilot on a near channel. No faces, no home, no address in it, and do not put the film into the repository: open an issue and say what you have. Rule `place.failed.rolling_picture`.
4. **Notice the jump into another drone's picture.** The other picture is of the same room, so the present rules pass it. An idea: no drone moves two metres within one picture; `tracker/sure.py` has the last sure place. Proved by: `noise/tally.py` on the cases `take`. Rule `place.failed.second_drone_on_the_channel`.
5. **Times of a smaller graphics card.** Measured so far: one RTX 4090 and one RTX 4070 with 12 GB (`docs/how-it-was-measured.md`, section 2). Wanted: a card with less memory than that, or an older one; half and 95 of 100 of the time for an answer, the most graphics memory in use, name of the card, what else ran. The steps are in `docs/try-without-goggles.md`, section 4, with a drawn room. Needs the tracker set up in WSL (`tracker/setup_wsl.sh`, `tracker/fetch_offline.sh`) in a distro named `fpv-ar`; a scan of a room is not needed. Work for a patient person.
6. **Gates back sooner after a bare wall.** A softer form is proposed (300 ms of agreement instead of 1000 when nothing contradicted) and showed no more wrong gates on one drawn flight. Wanted: more flights, more rooms, before anybody builds it in. `goggles/layer/test/hides.sh forms`. Needs a safety review.
7. **"Measure your lens again".** The points of some 250 answers show a wrong lens (`noise/calib.py`). Wanted: a line after the flight that says so, and never a gate that is hidden for it.
8. **Checks that start in a fresh clone.** `goggles/layer/test/sender_test.py` ends with a Python error there, for its flight is not in the repository. Wanted: a tiny made-up flight written by the test itself, or a clear line that says what is missing. A good first task.
9. **A room that has changed.** Curtains, moved chairs, evening light: the ways to draw them exist in `noise/`, most wait for their first run.

10. **The pass, so that a person understands it.** The room grows in 3D on the screen while the drone is carried (`ar.py setup --grow`, `ar.py scan`; LingBot-Map 2.0, CC BY-NC 4.0, not for commercial use, fetched from its authors, never in this repository). Wanted: show in it which corners have been seen too little, and say when the drone is turned too fast. Ask first.
11. **Words in English.** `record/take.py`, the tool that records a flight with goggles for a test, speaks Russian. A good first task: nothing but sentences.
12. **A lens without a printed board.** Done for a room with a map: `ar.py scan` finds the lens in the pass (`scan/own_lens.py`), begun 1.65 times wrong it came within 0.3 % of the right one. Tried with one camera. Wanted: the same with other cameras, and without a map.
13. **Steady gates in quick turns.** With a recording of your own and `ar.py fly --map`: where do they tremble or go, and why.
14. **Put an exact map into the picture sooner.** `slam/build_map.py` takes three to eight minutes for a pass of one to five minutes. Over the draft of the growing room only 7 of 100 pictures found their place, over the exact map 68 (one recording). Wanted: the exact map in a minute, or a draft that holds. Checked with `ar.py fly --map` and a recording.
15. **Gates that stand more firmly without a scan.** `ar.py fly --no-map`, built on stella_vslam (`slam/live_stella.cc`, `app/place_slam.py`, `metres/`). The gates stand after about half a minute, their size is a first guess: in three recordings between 0.66 and 1.7 of the true one (`metres/anchor.py`). Wanted: a size closer to the true one from the start, a place that holds in a quicker walk, a surer floor. Checked with `ar.py fly --no-map --recording FILE.far` and a recording of your own, no goggles needed; `chain/judge.py` judges it where the truth is known.

## Only with DJI Goggles 3, and only after a word with the maintainer in an issue

These wait for a build that a safety review has let through: ending the drawing by force beside live video, with a better counter; gates that stand still over live video in a quick turn, which the maintainers are working on; the memory the layer takes there; the pilot's button. Do not try them alone at home. `references/goggles.md` says why.

## Taking one

1. Say in the issue what you will do, or open one. Large things wait for an answer, small ones do not.
2. See the fault. Write the check that is red because of it. Then change the code.
3. One thing in one pull request, with what you saw before and after: numbers, a picture, the output of a check. How it is sent: `references/your-copy.md`.
4. It did not work? Say so in the issue, with numbers. It becomes a rule here and saves the next person the night.
