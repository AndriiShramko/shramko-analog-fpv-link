# any-goggles: gates over whatever the goggles show

Branch `ar-gates-screen`. Goal: a third picture source for the layer, `far-layer --screen`, so that an ordinary DJI drone's video plays the same game as the analog receiver. One program; only the source is new.

## Steps

- [x] `goggles/layer/screen.c`: the picture of display plane 4, read through WhoopGates' `panel.c`, `torn.c`, `pace.c`; time, number and field are ours. `--look N` reads and draws nothing.
- [x] `goggles/layer/test/screen_test.c`: made-up driver texts and a file in place of `/dev/mem`; each rule once more with the rule switched off.
- [x] Rates of 30 to 100 a second: `far_field.every_ns`, `layer.c` `pace()`, how far ahead (`main.c`, `ahead_of`), `record/rec.py` grid and losses, `record/record.py` "FEW FIELDS"; `record/test_rate.py`.
- [x] `ar.py fly --map | scan --video analog|screen`; `scan/lens-dji-o4-guess.json`.
- [ ] The whole layer with `--screen` on the PC, build for the goggles, documents, checks of the repository.

## What nobody has seen yet

Nothing of this has run on goggles. First run `--look`, which takes no plane and stops no service.

## Cost notes

- Most turns went into reading: main.c, far.h and WhoopGates' panel and pace. What would have made it cheaper: a list in `docs/` of which constant believes in 59.94 fields a second.
