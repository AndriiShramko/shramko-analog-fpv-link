# Lane C status (bionic toolchain, laneC_hello, sdr_plane_out, RUNBOOK)

- [x] Toolchain without NDK: `bionic_min.h`, `crt_bionic.c` (`_start` -> `__libc_init`), stub `libc.so`/`libdl.so`
      (`stub_libc.c`), `build.sh`, `elfcheck.py` (both binaries `ELFCHECK OK`; it caught a Git-Bash-mangled PT_INTERP).
- [x] `laneC_hello` on the goggles 2026-12-08: PASS 0 failed, sdk 28, 48 libc/libdl symbols, shared futex, 21 HAL
      symbols found, none called. Device files deleted afterwards (0 `laneC_*` left).
- [x] `plane_core.h` + `test_plane_host.c`: PASS; three mutations of plane_core.h each fail it (9, 8, 1 checks).
- [x] `sdr_plane_out.c` (pattern, shm, front, log-pop, watchdog, signals, crash handler, dry-run) builds; NOT run
      on the goggles (lead only).
- [x] `RUNBOOK.md`.
- [x] Review fix 2026-12-08: step 5 used `pkill -9 -f sdr_plane_out`, which also kills the adb `sh -c` running the
      line, so the plane check never printed. Now single-quoted `kill -9|-TERM|-INT|-HUP $(pidof sdr_plane_out)`,
      a wait loop, `alive=[...]`, `/proc/display/plane` and the log tail. `test_kill_runbook.sh` runs the four
      RUNBOOK lines verbatim on the goggles with the stand-in `laneC_sigdummy` (no HAL, no display): PASS 0 failed;
      the old line is its negative control (0 output lines, check never reached).
- [ ] Lead: steps 2-7 of RUNBOOK on hardware.

Open: frame descriptor +0x50/+0x6c meaning (knob `--no-desc-valid`), `mem_sync` direction values (knob `--sync`),
whether the natartos overlay (fb_gui_hide) is on these goggles; if not, the GUI plane stays above VIDEO0.

## Cost notes
- 2026-12-08 lane C: most turns went to reading natartos sources piecemeal and one heredoc that ate `\n` escapes
  (python patch through bash). Cheaper: grep the natartos FRM_/dispout facts in one call, and write every patch
  containing backslashes with Edit/Write only.
- 2026-12-08 lane C review fix: 10 turns; most went to designing a device check that proves the RUNBOOK text without
  running sdr_plane_out. Cheaper: write every RUNBOOK device line single-quoted and test it with a stand-in from the
  start (Git Bash would also have expanded a double-quoted `$(pidof ...)` locally).
