# Lane A status (cvbs_stream) — 2026-12-08

Build: `sh stream/cvbs_stream_build.sh` (host exe, `laneA_tcs` A55 static, freestanding a53 link check).
Data: `stream/cvbs_stream_data/` (syn_clean.ph, syn_hard.ph + .truth, real .ph from iq2ph, PGMs).
Acquisition / re-lock tests: `sh stream/cvbs_stream_tests.sh [workdir]` (26 synthetic cases, prints "N of 26 passed";
env `T=` selects another harness build, e.g. one linked with an older cvbs_stream.c for a negative control).

- [x] cvbs_stream.c / cvbs_stream_impl.h (contract unchanged; added cvbs_stream_set_codes_per_pi, cvbs_stream_clock_ns)
- [x] iq2ph.c (.iq -> .ph via fm_mrc_lut.h; --lane, --float, --dc, --fs; --s8 [--laps])
- [x] gen_ntsc_fm.py (+ .truth), test_cvbs_stream.c (--chunk --truth --snap --vpreset --fs --pll --bench --pgm)
- [x] proof 1, 2 (100 %), chunk invariance (1/7/4096/15360 same hash), A55 speed (CPU2/3), lag
- [x] review fix (must_fix "threshold never re-measured"): while unlocked the level histogram keeps running in
      16384-sample windows and the slicer level is re-adopted when it moved >= click_thr/35 codes; every (re)lock
      resets the level clamp history; the line counter is projected across a loss of lock with a slow mean of L from
      confident lines only, and the V phase is dropped when the new edge is out of line phase (new source).
      gen_ntsc_fm.py: --dc --pre-noise --mid-noise --same-src --ppm2 --dc2; test_cvbs_stream: per-segment truth.
      Tests: new code 26/26 (see result), old code 13/26 (dc +-0.5..0.8 and all new-source relocks never lock).
      syn_hard hash unchanged (31e9bc992c2bea9e), real-capture PSNR unchanged.
- [x] round 2 (commit a7169cd + next): a backwards jump or a forward jump > 2 frames (CVS_RESTART_FRAMES) is a full
      restart at O(1) cost; all positions relative to st->base (free-running counter safe); render uses * 65536
      (no signed left shift); n_since saturates; re-lock projection int64 and dropped when too old.
      impl.h layout changed (base, s_restarts, jump_thr, hold_run): lane D must rebuild.
      Suite now 29 cases (+ jgarb62, jgarb0, joff62): new 29 of 29, old 27 of 29 (jgarb62 hangs, joff62 never locks).
      UBSan build: old traps on t_a0cb / syn_hard / s8_6, new clean, syn_hard hash unchanged.
- [x] proof 3 cause isolated (not fixed, the stream is the steadier one): per-row horizontal shift between the
      decoders. t_a0c B: 23.59 dB as is, 33.32 dB after a sub-pixel shift per row, 35.10 dB with per-row gain+offset.
      Edge residual vs a straight-line H fit: stream PLL 0.42, stream raw 0.71, snap 1.04 samples rms (s8_6: 0.08 /
      0.12 / 0.65; b5_0c B: 0.06 / 0.17 / 0.39; s8_1: 0.32 / 0.36 / 0.49). Script: stream/cvbs_stream_edgeres.py (dumps from test_cvbs_stream --dump, --pll 1 0, --pgm).
- [x] click jump rule tried (CVS_JUMP, compiled out): synthetic 100 %, s8_6/s8_1/b5 unchanged, but t_a0c B clean
      rows 68 -> 2 (hold+count) or PSNR 23.66 -> 17.65 dB (hold only, 1.9 rad; 15.86 at 1.6 rad). Not kept.
- [x] cvbs_stream.h comments: field 0/1 definition (field 1 = one frame line lower), stats.samples = next index.
- [ ] render is 22 of 31 ns/sample on the A55: FIR at integer positions + one lerp would cut it ~2x
- [ ] A55 speed of the round-2 build not measured (no device in this lane): lead runs laneA_tcs --bench
- [ ] a DC step of +0.6 rad while tracking costs an H unlock (16 lines) + re-lock (~5 ms); the tracking threshold
      follows levels only at 1/64 per line

## Cost notes
- Most turns went to the real-capture PSNR hunt (threshold jitter, then PLL frequency kick); a per-row
  shift/bias decomposition script from the start would have found both in one run.
- Review fix round: most turns went to the re-lock side effects found after the threshold fix (projection with the
  6-line acquisition L, false edges in noise moving the reference); running the reviewer's relock_* scenarios
  right after the first fix, before writing the suite, would have shown them in one step.
- Round 2: most turns went to proof 3 (edge dump + row-shift script) and the click-rule variants; a harness
  --dump of per-line edges and a compile-switch build matrix from the start made each a single run.
