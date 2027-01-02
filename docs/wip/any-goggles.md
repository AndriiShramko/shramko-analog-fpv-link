# any-goggles: gates over whatever the goggles show

Branch `ar-gates-screen`. Goal: a third picture source for the layer, `far-layer --screen`, so that an ordinary DJI drone's video plays the same game as the analog receiver. One program; only the source is new.

## Steps

- [x] `goggles/layer/screen.c`: the picture of display plane 4, read through WhoopGates' `panel.c`, `torn.c`, `pace.c`; time, number and field are ours. `--look N` reads and draws nothing.
- [x] `goggles/layer/test/screen_test.c`: made-up driver texts and a file in place of `/dev/mem`; each rule once more with the rule switched off.
- [x] Rates of 30 to 100 a second: `far_field.every_ns`, `layer.c` `pace()`, how far ahead (`main.c`, `ahead_of`), `record/rec.py` grid and losses, `record/record.py` "FEW FIELDS"; `record/test_rate.py`.
- [x] `ar.py fly --map | scan --video analog|screen`; `scan/lens-dji-o4-guess.json`.
- [x] The whole layer with `--screen` on the PC (`test/line.sh screen`), build for the goggles, `test_ar_video.py`, documents, credits, `checks/list.jsonl`.

## On goggles, and next

- [x] On goggles, 2 January 2027, beside Shramko Goggles Link: `far-layer --screen --look 300 --folder .`, 300 of 300 pictures clear, 53.5 a second, half of them read in 3.8 ms; begun and ended cleanly with the whole program over it.
- [ ] `ar.py scan` and `fly --map` with `--video screen` and a DJI drone.
- [ ] `fly --no-map --video screen`: `app/engine.py` (look_analog, step_receiver, step_layer) asks for the analog receiver, so ar.py refuses these words together.
- [ ] The choice of the video in the window (`home/`) and for agents (`ar_mcp.py`).
- [ ] A measured lens of an O4.
- [ ] A film of the album on plane 4 is taken for a camera.

## Said on purpose

- `goggles/layer/build.sh` forbade the text "/dev/mem" in the program. Now it must be there once, opened for reading only. That is the price of this source.
- The field is the middle 1440 x 1080 of the panel. Of 16:9 an eighth on each side is neither read nor drawn on.

On a new pair of goggles run `--look` first: it takes no plane and stops no service.

## Cost notes

- Most turns went into reading: main.c, far.h and WhoopGates' panel and pace. What would have made it cheaper: a list in `docs/` of which constant believes in 59.94 fields a second.
