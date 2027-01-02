# Why no gate was drawn over Goggles Link's picture on 2 January 2027, 12:40

Branch `ar-draw`. The film of the harness had the wrong shape. The layer, the place program and ar.py were right; the layer's binary is not changed.

## The cause

- The sample's film is rendered in 960 x 720, 4:3 (`out/any/film60.mp4`). For the PC's screen it was made into `out/any/film720.mp4`, 1280 x 720, **pulled wide instead of set in the middle**: compared point by point, `film720` is the pulled film (correlation 0.998-0.999) and not the one with black beside it (0.12-0.45).
- The layer takes the middle 1440 x 1080 of the goggles' 1920 x 1080, as it must: a 4:3 camera stands there. Of the pulled film that is the middle three quarters, a third too wide. The room's lens does not fit such a picture, so the place program knows hardly any place, and with the few it says the gates stand 250 to 380 px beside their spot.
- All the words of the log follow from that: an answer without a place counts as `wrong`; the layer's own solve has nothing to go by, `bad fits`; without answers that fit for a second it says `NOT BELIEVED` and draws nothing.
- Not the cause, tried one by one: numbers and times of the fields, doubled and left-out pictures, a moment of 6 ms more or less, a start in the middle of the flight, the brightness of the two ways.

## Steps

- [x] The film's pictures through `place_live` with the numbers and times of the real run, old film against the film in its true shape.
- [x] `out/draw-fault/film-middle.mp4`: 1280 x 720, 60 a second, the room in the middle 960 x 720, black beside it.
- [x] `ar.py --video screen` gives the layer 7.5 ms of work for a picture (`--target-ms`), so that a round is over before the next of 90 a second; `test_ar_video.py`, red on the old ar.py.
- [x] The whole chain on the PC, the layer built from these sources over made-up goggles: 60 and 90 a second and uneven pictures as Goggles Link gives them, 78 a second.
- [ ] The same from second 24 of the film for 47 seconds, as the run on the goggles went (`chains.sh real24:wide real24:middle`): written, not run, the PC was taken. So the counts "held against it 72, against the picture 13" have no twin yet.
- [ ] On the goggles, by the lead: `out/ggl-1104/draw_eye.py` with `cam_eye.FILM` set to `film-middle.mp4`.

## Numbers of the place program alone

Share of the pictures that were asked and got a place; gates against the film's true camera, pixels of 1440 x 1080, half / 95 of 100.

| fields | the film as shown | the film in its true shape |
|---|---|---|
| even, 60 a second, from the beginning | 14.4 %, 328 / 618 px | 94.8 %, 6.6 / 20.5 px |
| even, from the middle of the flight | 14.9 %, 385 / 559 px | 93.9 %, 8.5 / 24.0 px |
| numbers and times of the run on the goggles | 11.4 %, 260 / 339 px | 95.2 %, 7.9 / 21.3 px |
| the same, each picture up to 6 ms beside its time | 15.7 %, 248 / 684 px | 95.3 %, 7.9 / 23.2 px |
| the same, from the beginning of the film | 6.4 %, 249 / 267 px | 94.9 %, 6.9 / 19.8 px |

For the pulled film the true spot of a gate is the pulled one. The run on the goggles had 347 answers with gates of 2820, 12.3 %. In the true shape two to three seconds without a place remain: where the film jumps from its end to its beginning.

## Numbers of the whole chain

The layer as the goggles get it (its sources, with a list of its poses added), `place.py` and `place_live`; 20 seconds of film. A gate in sight of the film's true camera, and one drawn; px as above. Compared is the picture on the panel 40 ms after the field the layer had read: of 0 to 70 ms that fits best in all three, and the layer does draw ahead. With the picture at 0 ms the half is 9.0, 14.7 and 10.4 px.

| pictures | the film as shown | the film in its true shape |
|---|---|---|
| 60 a second | drawn in 0 of 785; answers 0, wrong 1024, bad fits in all 1200 fields | drawn in 804 of 804, 5.7 / 27.5 px |
| 90 a second | 0 of 989; answers 73, wrong 691, bad fits in all 1796, NOT BELIEVED | 1060 of 1060, 7.3 / 39.3 px |
| 78 a second, uneven, 478 of 1560 doubled | 0 of 967; answers 0, wrong 798, bad fits in all 1549 | 1025 of 1030, 6.5 / 55.8 px |

The uneven pictures have one bad spot: in a turn of 200 degrees a second, film second 19, the gates were up to 280 px off for 0.7 s and came back. With even pictures the same turn has no gate over 60 px off. It is the way a PC's screen gets into the goggles; whether a drone's pictures come evenly has to be looked at with `--look`.

The made-up goggles were more than 2 ms late with 51 of 1200, 581 of 1800 and 106 of 1560 pictures in the right column: the numbers for 90 a second are on the bad side.

## How to do it again

`out/draw-fault` on the PC of the tests: `fields.py`, `fields2.py` (the film as the layer makes it small), `jobs.py` (numbers and times), `replay.sh` in WSL, `judge_rec.py`; for the whole chain `chains.sh` in WSL and `judge_chain.py`.

## Cost notes

- Most turns went into times and numbers of the fields, because the log speaks of them, and because a look at a picture of the goggles had said "the film is shown true to a pixel": it was, and the film itself was the pulled one. Cheaper: compare the first small picture the place program gets with the same picture of the run that worked, before reading any code.
