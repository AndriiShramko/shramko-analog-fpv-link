# GGL-P17 raw run, 2026-12-09 (laptop tester, DJI Goggles 3)

Raw output only, no analysis. Task GGL-P17 (from Qwen): retune the internal-SDR probe to 5865 MHz (Band A1) with a live analog VTX on air and wait for a video lock.

- Goggles 3 `e3t_zv902` on USB. The Sparrow2 hook was down after a power cycle, so it was brought up again with `s2_ap_bringup.py` (`POST-SDRS_AGENT USB 3.0 PING OK`).
- VTX switched on by hand on 5865 MHz (Band A1). `p17_ui.sh` ran 12:26:05 to 12:26:43, rc=0.
- `LOCK-ACQUIRED-5865: cvbs=1 at poll 2/12`. Poll 2: `link=1 signal_db=-53 frames=23 hsync=100 cvbs=1`. Poll 1: `link=0 signal_db=-97 hsync=26 cvbs=0`. The 5805 fallback did not run.
- Daemon scan line: `SCAN DONE: ch=47 hits=19 med_rms=6 best=H1(5653MHz -44dBm)`.
- Rollback done: `dji_glasses` back on the stock service, `s2_sdr_daemon` stopped, `analog-on` removed. SELinux stays permissive until the goggles power off.
- There is no GoPro clip of the eyepiece for this run (recording failed on the tester's side).

Files: `p17_ui.txt` (the full script output), `analog.status`, `scan-results.txt`, `sdr-daemon.log`, `loader.log`, `frames`, `state.txt`, `sdr-canvas.bin` (921664 bytes, pulled while the VTX was on), `p17_pull.txt`, `p17_rollback.txt`.
