# Lane B status (Cortex-M7 hook) — 2026-12-08

Build and host proofs: `bash stream/ap_build.sh` (output in `stream/ap_out/`, log `build.log`).

- [x] `stream/ap_bench.h`: `ap_bench_t`, `ap_probe_t`, `CMD_AP_PROBE` = 18, stream option bits 8-11 (`RING_G2`, `INLINE`, `WORD1`, `DWT_UNLOCK`)
- [x] `stream/ap_ph_kernel.h`: LDM-staged `fmk_one_block` / `fmk_mrc_block`, per-lane state hand-off, noise measure, selection with hysteresis (100 ms dwell, 25 % margin), testvec generator and expected-value function
- [x] `stream/ap_ph_parse.h`: libc-free record parser + testvec checker (used by `s2_usb3_ctl phstream` and the host test)
- [x] `s2_ap_hook.c` F8: `CMD_IQ_STREAM_PH` in a worker task (any new command stops it, bounded 2 s), `AP_PH_FLAG_INLINE` fallback, `CMD_AP_BENCH`, `CMD_AP_PROBE`, G2 ring option
- [x] `s2_usb3_ctl.c`: `bench` (G1), `phstream`, `probe`; the old TX bench is now `benchtx`
- [x] host test `stream/ap_ph_kernel_test.c` PASS; negative control (`-DAPK_NEG_CONTROL`) FAIL as required
- [x] review fix (2026-12-08): TESTVEC loop wrapped `rd_off` with one subtraction (n 15360 > ring 4096 steps, reads
      past `g_tv`). Bookkeeping now in `ap_ph_kernel.h` (`apk_pos_init` / `apk_plan` / `apk_advance`, `rd_off` kept
      < steps by modulo; `apk_chunk` reduces any offset modulo the ring), used by the hook and by test T4
      (testvec loop + live producer on both ring sizes). Negative control `-DAPK_NEG_WRAP` (old wrap) FAILs T4.
- [x] round 2 (2026-12-08): the whole record loop is `apk_run()` in `ap_ph_kernel.h`; the hook gives it the device
      through `apk_io_t`, host test T5 gives it a simulated producer/clock/USB (T5a-k). Work bound (sleep every
      <= 4 records / 2 ticks), stop only at record boundaries, stall/pointer/dead-pipe bounds, trailer
      (`ap_ph_end_t`, mode + end reason + bw words found) after every CMD_IQ_STREAM_PH, no inline fallback
      (errors 0xe0000004/7/8), inline 1..2000 records + 10000 ticks, bw 0/3/4 only (stream and bench), 64-step
      read guard, foreign-window flag (old ring), single-antenna q in its own field, lap estimate from cycles
      < 2000 ticks, dwell scaled by rate, MPU dump opt-in (bench flag 0x10), timer nesting guard. CLI default bw
      is now 0 (keep). 7 mutation controls (`-DAPK_NEG_<NOYIELD|MIDSTOP|GUARD|FOREIGN|QFIELD|LAPS|BW>`) each fail.
- [ ] hardware (lead): .bss range check, testvec inline, testvec worker + PING stop, bench, live stream (lane result)

Not proven on the host (only the hardware testvec run proves it): the LDM staging asm and the ACLE
`__smuad/__smusdx` path (the host builds the C fallbacks); that run means something only with this build.
Order on hardware: first `phstream 64 0x0c 0x2 - inline`, then worker mode, because concurrent DEV_WRITE (worker)
and DEV_READ (command task) on one handle is unverified.

Open: DEV_WRITE semantics (blocking or not; concurrency with DEV_READ in another task); M7 clock; whether the
DWT needs the LAR unlock; the kernel is ~25 instructions per sample (see the lane result) and may need a
hand-scheduled loop if the clock is below ~450 MHz; KAL priority order (worker and command task both 0x1a; the
forced yield makes the order irrelevant for stopping); 0x61191004..0x6119de54 unused by stock firmware.

## Cost notes
- Lane B: most turns went to reading the 1000-line hook and the CLI in slices and to finding that zig strips ELF
  symbols (needs `-g`) and has no objdump/map; a note in STREAM-SPEC on "use -g for symbols, -S for assembly"
  and the path of the reference `s2_ap_hook_g3.bin` would have saved ~3 turns.
- Lane B review fix: 9 turns, most of them to design the shared bookkeeping and the T4 test; the bug existed because
  the hook loop had its own copy of the ring arithmetic, which no test ran. Keeping hook bookkeeping in testable
  header functions from the start would have saved this round. neg_control.py needs git; this dir has none, so the
  control is a compile-time mutation (`-DAPK_NEG_WRAP`) in ap_build.sh.
- Lane B round 2: ~30 turns; most went to designing the io-abstracted driver and the simulated producer/clock/USB for T5 (one test bug: the mid-record trigger hit a one-write record). A host-testable loop with an io struct from round 1 would have made rounds 1 and 2 one round.
