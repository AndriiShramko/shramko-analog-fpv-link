# sdr_plane_out runbook (lane C, for the lead)

SPDX-License-Identifier: AGPL-3.0-or-later. Display method ported from natartos (zuim) `mods/eyepiece/bridge/dispout.c`.

All paths below are on the goggles unless they start with `C:/`. `A` is the adb binary:
`export MSYS_NO_PATHCONV=1; A=C:/dev/_tools/platform-tools/adb.exe`. Everything is volatile: the plane is ours only
while the process lives, the GUI-hide lease is a `flock`, nothing is written outside `/data/local/tmp`.

## 0. Build and pre-checks (laptop, no goggles)

```
bash C:/dev/ggl-analog-fix/stream/plane/build.sh
C:/dev/ggl-analog-fix/stream/plane/out/test_plane_host.exe
```
Expect two `ELFCHECK OK` lines (laneC_hello, sdr_plane_out) and `test_plane_host: PASS (0 failed)`.

## 1. Push and toolchain recheck (no display)

```
$A push C:/dev/ggl-analog-fix/stream/plane/out/laneC_hello   /data/local/tmp/odji/laneC_hello
$A push C:/dev/ggl-analog-fix/stream/plane/out/sdr_plane_out /data/local/tmp/odji/sdr_plane_out
$A shell "chmod 755 /data/local/tmp/odji/laneC_hello /data/local/tmp/odji/sdr_plane_out"
$A shell "cd /data/local/tmp/odji && ./laneC_hello"
```
Expect `laneC_hello: PASS (0 failed)`, `android sdk=28`, 21 `dlsym ... found`. (Lane C run, 2026-12-08: PASS, uid 0,
SELinux `u:r:su:s0`, `/dev/dji_display` R/W yes; `/dev/ion0` "no" is expected: it is a HAL device name, not a node.)

## 2. Dry run (no HAL, no display, safe)

```
$A shell "cd /data/local/tmp/odji && ./sdr_plane_out --pattern --dry-run --seconds 3 --log-pop"
```
Expect (by design; lane C was not allowed to run sdr_plane_out on the goggles, so this is unverified):
`pop[final]: n=~290 period mean ~10.0 ms`, `dry-run end: pushed ~300 popped ~299`, `exit 0`.
With lane D's replay writing `/data/local/tmp/odji/laneD_rows.shm`, also:
`./sdr_plane_out --shm /data/local/tmp/odji/laneD_rows.shm --dry-run --seconds 5 --log-pop` (expect
`shm: ... magic 31574f52`, `rows_applied` > 0, `row age at push p50` in ms).

## 3. Before the first display test: record the state

```
$A shell "cat /proc/display/plane" > C:/dev/ggl-analog-fix/stream/plane/out/plane_before.txt
$A shell "pidof dji_glasses; ls -l /data/local/tmp/fb_gui_hide* 2>&1"
```
VIDEO0 (plane 4) should not be held by anyone else (no eyepiece, no live view). Note the `dji_glasses` pid.

## 4. T5: pattern on VIDEO0 (GoPro on the eyepiece)

```
$A shell "cd /data/local/tmp/odji && ./sdr_plane_out --pattern --seconds 20 --log-pop --log /data/local/tmp/odji/plane_t5.log"
```
Expected log, in order (every HAL call prints `hal <call> -> <rc>`):
- `duss_hal_initialize(ion0, dji_display) -> 0`, `device_open(/dev/ion0) -> 0`, `device_start(ion0) -> 0`,
  `device_open(/dev/dji_display) -> 0`, `mem_alloc(buf 0..2, 2494464 bytes) -> 0`, `mem_map -> 0`;
- `display_open(vop 0) -> 0`, `display_aquire_plane(vop 0, mode 6) plane=4 -> 0`,
  `plane_blending_set(vop 0, plane 4, offset +240+0) -> 0`, `register_frame_cycle_callback -> 0`;
- `gui-hide: overlay acknowledged` (natartos overlay present) or `no acknowledgement in 1 s` (then the GUI plane stays
  on top and may hide VIDEO0: the dump in step 5 still proves the plane);
- `first frame pushed to 1 VOP(s)`; every 2 s `pop[2s]: ... period mean ~10.0 ms ... jitter ...`;
- after 20 s: `watchdog: 20 s reached`, `display_release_plane -> 0`, `display_close -> 0`, `exit 0`.
Picture: a white 48 px vertical bar moving right at 960 px/s over dark grey, a 16-step grey ramp across the top 1/8,
1440x1080 centred (black side bands are the panel outside the plane).

While it runs (second shell), proofs from PRIOR-ART §6 step 6:
```
$A shell "cat /proc/display/plane"
$A shell "echo dumpframe,vop=0,plane=4,num=1,path=/data/local/tmp/odji/laneC_dump.bin > /proc/display/testcmd"
$A pull /data/local/tmp/odji/laneC_dump.bin C:/dev/ggl-analog-fix/stream/plane/out/
```
`/proc/display/plane` must show plane 4 enabled with an input frame; the dump's luma must show the ramp and the bar.

Knobs if the plane stays black: `--no-desc-valid` (descriptor +0x50/+0x6c left 0, exactly as natartos allocates;
default sets them to the luma/chroma byte sizes, the values a decoded frame carries are unknown), `--ts now`,
`--sync 0` / `--sync 1` (duss_hal_mem_sync before push, direction values unknown), `--size 1920x1080`.
`push_frame -> -1001` a few times at start is normal (queue full, natartos saw 6-8); continuous -1001 is not.

## 5. Kill test (release on death)

Single quotes, so `$(pidof ...)` runs on the goggles and not in Git Bash. Never `pkill -f sdr_plane_out` here: it
also matches the adb `sh -c '...'` running the line (its command line contains the name), kills it, and nothing
after the kill prints (shown on the goggles by `test_kill_runbook.sh`, below).

SIGKILL (no handler runs; the kernel closes the HAL fds and drops the flock):
```
$A shell 'cd /data/local/tmp/odji && (./sdr_plane_out --pattern --seconds 60 > plane_kill.log 2>&1 &) ; sleep 5; kill -9 $(pidof sdr_plane_out); sleep 1; echo "alive=[$(pidof sdr_plane_out)]"; cat /proc/display/plane; ls -l /data/local/tmp/fb_gui_hide* 2>&1; tail -3 plane_kill.log'
```
SIGTERM, SIGINT, SIGHUP (handler, full cleanup, `exit 0`); one line each, the loop waits out the 5 s cleanup bound:
```
$A shell 'cd /data/local/tmp/odji && (./sdr_plane_out --pattern --seconds 60 > plane_kill.log 2>&1 &) ; sleep 5; kill -TERM $(pidof sdr_plane_out); for i in 1 2 3 4 5 6 7 8; do pidof sdr_plane_out > /dev/null || break; sleep 1; done; echo "alive=[$(pidof sdr_plane_out)]"; cat /proc/display/plane; tail -15 plane_kill.log'
$A shell 'cd /data/local/tmp/odji && (./sdr_plane_out --pattern --seconds 60 > plane_kill.log 2>&1 &) ; sleep 5; kill -INT $(pidof sdr_plane_out); for i in 1 2 3 4 5 6 7 8; do pidof sdr_plane_out > /dev/null || break; sleep 1; done; echo "alive=[$(pidof sdr_plane_out)]"; cat /proc/display/plane; tail -15 plane_kill.log'
$A shell 'cd /data/local/tmp/odji && (./sdr_plane_out --pattern --seconds 60 > plane_kill.log 2>&1 &) ; sleep 5; kill -HUP $(pidof sdr_plane_out); for i in 1 2 3 4 5 6 7 8; do pidof sdr_plane_out > /dev/null || break; sleep 1; done; echo "alive=[$(pidof sdr_plane_out)]"; cat /proc/display/plane; tail -15 plane_kill.log'
```
Expect on every line: `alive=[]`, then `/proc/display/plane` with plane 4 no longer held; the GUI back on the GoPro
within ~0.1 s (the overlay sees the lock drop); a leftover `fb_gui_hide` is harmless (no lock on it).
- `-9`: the log just stops (no handler, no `exit` line).
- TERM / INT / HUP: log tail `signal 15: stopping` (2 for INT, 1 for HUP), `cleanup (normal exit): ...`,
  `hal display_release_plane(#0, plane 4) -> 0`, `hal display_close(#0) -> 0`, `hal device_close(dji_display) -> 0`,
  `hal device_stop(ion0) -> 0`, `hal device_close(ion0) -> 0`, `gui-hide: released (...)`, `exit 0`.
- `alive=[<pid>]`: the cleanup hangs in the HAL; the hard alarm ends it within 5 s more (`fatal signal 14`). Check
  `pidof sdr_plane_out` again; never touch `dji_glasses`.

Command check without the display (laptop + goggles, 30 s; runs the four lines above verbatim with the stand-in
`laneC_sigdummy` instead of `sdr_plane_out` and `echo PLANE_CHECK_REACHED` instead of `cat /proc/display/plane`, plus
the old `pkill -9 -f` line as the negative control; deletes its files afterwards):
`bash C:/dev/ggl-analog-fix/stream/plane/test_kill_runbook.sh` -> `test_kill_runbook: PASS (0 failed)`.

## 6. T7: front buffer (one push, then in-place writes)

```
$A shell "cd /data/local/tmp/odji && ./sdr_plane_out --pattern --front --seconds 10 --log /data/local/tmp/odji/plane_t7.log"
```
Expect `front: buffer pushed once; drawing in place from now on`, then nothing per frame. The GoPro must see the bar
move. Two dumps 20 ms apart must differ:
```
$A shell "echo dumpframe,vop=0,plane=4,num=1,path=/data/local/tmp/odji/laneC_f1.bin > /proc/display/testcmd; sleep 0.02; echo dumpframe,vop=0,plane=4,num=1,path=/data/local/tmp/odji/laneC_f2.bin > /proc/display/testcmd; cmp /data/local/tmp/odji/laneC_f1.bin /data/local/tmp/odji/laneC_f2.bin"
```
If the bar freezes: the display copies or caches the frame at push time -> T7 fails on this path; try `--sync 0|1`.

## 7. Rows from the decoder

Start the writer first (it creates and initialises the shm file), then:
```
./sdr_plane_out --shm /data/local/tmp/odji/rows.shm --seconds 30 --log-pop
./sdr_plane_out --shm /data/local/tmp/odji/rows.shm --front --seconds 10      # T7 with real rows
```
Expect `shm: ... magic 31574f52 version 1 h 240`, `row age at push p50/p95` in the pop lines (push time minus the
newest row's `row_t_ns` in that frame), `rows_applied` growing at ~15.7 k/s for NTSC.

## Recovery

- Every run ends by itself: soft watchdog at `--seconds`, hard `alarm(seconds+5)` that runs the cleanup and exits 3,
  and the cleanup itself is bounded by `alarm(5)`.
- GUI not back: `rm -f /data/local/tmp/fb_gui_hide` (the overlay restores the GUI when the lock file is gone or
  unlocked). Plane still held: make sure no `sdr_plane_out` is alive (`pidof sdr_plane_out`), its exit closes the
  display handles.
- Last resort: reboot the goggles. Nothing here persists. Never kill or signal `dji_glasses` or any DJI service.
- Cleanup of files: `rm -f /data/local/tmp/odji/sdr_plane_out /data/local/tmp/odji/laneC_* /data/local/tmp/odji/plane_*.log`.
