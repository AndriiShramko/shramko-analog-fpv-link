# What a person sees, why, where to look

29 December 2026, the row about jumping gates 31 December. "Proved by" is the check or the number that has to change when it is mended.

| What is seen | Why | Where | Proved by | State |
|---|---|---|---|---|
| Over live video the gates jump in all directions, worst when the picture turns | about 19 followed points carry them from field to field, each off by about half a small pixel | seen with a layer newer than the one in this folder, rule `today.shown_over_a_live_drone` | | **open**; a steadier way is being built by the maintainers |
| No gate for the first seconds | the drone stands still: two views that agree are asked for | `tracker/sure.py`, rule `place.two_views_before_a_gate` | `tracker/test_sure.py` | wanted; move the drone |
| The gate has holes over lamps, books, window frames | the mask for the flight text takes bright edges for text | `mask_text` in `goggles/layer/layer.c`, rule `gates.failed.text_mask` | share of the gate seen, `chain/film.py` with `--holes` | **open**, task 2 |
| A side of the gate is cut in the middle of the picture | the middle is kept free | `FAR_WINDOW_W` in `goggles/layer/far.h`, rule `gates.middle_stays_free` | | wanted |
| Gates vanish near a wall and come back a second later | too few points on a bare wall, then a second of agreement is asked for | `trust` in `goggles/layer/layer.c`, rules `place.failed.bare_wall`, `gates.back_after_a_second_of_agreement` | `goggles/layer/test/hides.sh` | **open**, task 6 |
| A gate flashes up in a wrong place for a moment | an answer from few points on a flat surface | `shake` in `tracker/sure.py` | `tracker/wrong.py`: wrong pictures | 15 to 0 in one test; not on a real flight |
| Gates stand right, but for another picture | a second drone is on the channel | rule `place.failed.second_drone_on_the_channel` | `noise/tally.py` | **open**, task 4 |
| The whole picture and the gate jump up or down together | the analog picture rolls | rule `place.failed.rolling_picture` | `noise/seen.py` | **open**, task 3 |
| The gate swims at the edges of the picture | the lens is measured badly | rule `place.measure_the_lens` | `scan/own_lens.py` | `ar.py scan` once more: it finds the lens in the pass |
| Fewer gates than expected, picture soft | lens out of focus, vibration | rule `place.focus_the_lens` | | mend the drone |
| All gates one step ahead of a stored picture | time added that did not pass | `when_seen` in `goggles/layer/layer.c`, rule `gates.failed.one_field_ahead` | `goggles/layer/test/three.sh` | mended; next: measured again on goggles |
| The place program ends at the start with `KeyError` | the first search took longer than the pictures were kept | `push` in `tracker/ghostline/rt_track.py`, rule `place.failed.forgot_the_first_picture` | five live starts | mended |
| Next to no gate on a PC that does other work | the answer comes later than the 100 ms that the layer accepts | `FAR_HOLD_MS` in `goggles/layer/far.h` | time from the picture to the answer, `chain/judge.py` | nothing else on the card and the processor while it runs |
| A download has another SHA-256 each time | the network inside WSL | rule `work.failed.downloads_inside_wsl` | | download on Windows |
| A test ends with "is not WhoopGates v0.2.4" | another version, or one changed file | `goggles/whoopgates.sh`, rule `work.pinned_downloads` | | take the named commit |

Not in the table? Search the rules with the person's words, then the issues. Then see the fault once more yourself, write down what you did and what came, and open an issue. A diagnosis without a repair is worth as much.
