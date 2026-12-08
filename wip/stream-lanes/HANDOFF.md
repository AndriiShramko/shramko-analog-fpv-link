# Handoff: streaming analog path, 2026-12-08 ~19:20 CET (laptop tester, subscription limit reached)

Read this first if you continue the low-latency analog work on another computer.
This folder is a snapshot of the laptop's private work dir `C:/dev/ggl-analog-fix` (sources only;
binaries, I/Q data and .truth files are left out; regenerate them with the build scripts and
`stream/gen_ntsc_fm.py`). It is work in progress, not reviewed for main. The public contract
headers already on main are in `demod/stream/`.

## What is where
- `stream/STREAM-SPEC.md` - the spec: lanes A-D, safety rules, proofs.
- Lane A, streaming NTSC decoder: `stream/cvbs_stream.c`, `cvbs_stream_impl.h`, `cvbs_stream.h`,
  `test_cvbs_stream.c`, `gen_ntsc_fm.py`, `iq2ph.c`, `cvbs_stream_tests.sh`, status `cvbs_stream_STATUS.md`.
- Lane B, Sparrow2 M7 hook stream (CMD_IQ_STREAM_PH 16, CMD_AP_BENCH 17): `s2_ap_hook.c`, `s2_ap_hook.ld`,
  `stream/ap_ph_kernel.h`, `ap_ph_kernel_test.c`, `ap_build.sh`, `s2_usb3_ctl.c`, status `stream/ap_STATUS.md`.
- Lane C, our own VIDEO0 plane writer: `stream/plane/` (sdr_plane_out.c, RUNBOOK.md, STATUS-laneC.md).
- Lane D, daemon `--stream` / `--replay`: `s2_sdr_daemon.c` (laned_*), `stream/daemon_stream.h`, `daemon_test.c`,
  status `stream/daemon_STATUS.md`. Integration notes: `stream/laneI_STATUS.md`.
- `stream/round1_result.json` - round 1: build, adversarial review, fix and integration results of all lanes.
- `stream/round2_partial_results.json` - round 2 results that finished (lanes A and D).
- `round2-workflow.js` - the round-2 orchestration script (fix -> adversarial review -> re-fix -> integrate).
- `FINDINGS-hw-2026-12-08.md` - hardware results from the goggles tonight. READ IT: it has the new defects.
- `sdr_plane_out.order-experiment.c` - the one-line `--order N` experiment that put our plane above the GUI.

## State of each lane (local commits listed in order)
- Round 1 (all lanes): built, reviewed, must-fix items fixed. See round1_result.json.
- Round 2, stopped at the limit:
  - A done (a7169cd, 82756ed): O(1) restart for index jumps over 2 frames, no signed left shift, field and
    stats definitions in cvbs_stream.h, click jump rule tried and compiled out, proof-3 edge analysis.
  - D done (3b30c7f, c73a68b): bounded reap pass, latest-wins backlog, usbfs mmap off by default, weak
    decoder symbol (builds without lane A), SDR_ROWS_PATH moved to tmpfs `/tmp/odji_rows.shm`, field parity,
    clock calibration. 8 mutants caught.
  - B committed but its report did not return (717a9d0, 5e71c40, 8b7d0ae): shared driver `apk_run` called by both
    the hook and the host test, bounded stop/stall paths, no silent inline fallback, reply trailer with mode,
    bw codes 0/3/4 only, MPU dump opt-in. Check `stream/ap_STATUS.md`.
  - C partial, NOT reviewed (9b7fb21 field placement; 8394164 WIP signal logic, host prelude, test_plane_sig.c).
  - No round-2 adversarial review ran. Next agent: run the review stage of round2-workflow.js on all four lanes,
    then the integration stage, before any hardware step with the new binaries.

## Proven on the goggles tonight (no drone, no radio hook)
- Rows shm on tmpfs: worst line age 1.1 ms, 0 lines over 20 ms in 60 s (ext4 path: 35.9 ms worst).
- Our process owns VIDEO0 (plane 4): 908 frames, every HAL call 0, clean release. With blending order 2 our
  picture is full-screen ABOVE the DJI GUI (seen in the composed-screen dump of plane 7).
- New defects for lane C (details and numbers in FINDINGS): C1 SIGSEGV in duss_hal_display_close after the last
  release_plane (do not call it); C2 crash cores go to /blackbox (91 % full) - setrlimit(RLIMIT_CORE,0) in every
  binary, `ulimit -c 0` in every runbook line; C3 pacing locks at 50 Hz (fold intervals to the 9.992 ms panel
  period); C4 tearing (renders into a buffer still scanned out); C5 release keeps blending order 2 - restore
  order 0 before release (the lead restored it tonight, state now `order: 0, alpha: 0` as before the tests).

## Next steps, in order
1. Fix C1-C5 in lane C; run the round-2 review on A-D; integrate; build the binaries.
2. Hardware (lead only, one at a time, Goggles 3 on the laptop tester): plane writer at 100 Hz with order 2 and
   restore; then the M7 hook: load, ping, bench, G2 probe, testvec stream, stop path, 60 s live noise
   (lane B lead_hw_steps in round1_result.json); then the full chain without a drone; then ONE drone window.
3. Drone window (owner powers the drone and the stand GoPro once, one scenario): live --stream select -> tmpfs
   shm -> sdr_plane_out --shm --order 2; capture status keys, PGM and plane-7 dumps; GoPro for glass-to-glass.
4. Update main (README + docs/STATUS.md) after each verified milestone, two-stage review first.

## Safety rules that still apply
Volatile only; never /system, bootloader, /vendor/modem_firmware; never Iris registers; dji_lcdc params read only;
never burn_otp / pro_sparrow2 / get_upload scripts; agents never reboot the goggles (owner's power button);
three dji_glasses crashes = safe mode; never kill dji_glasses; mask serials in anything published.
