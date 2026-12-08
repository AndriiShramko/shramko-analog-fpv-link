# Hardware findings, 2026-12-08 evening (lead, Goggles 3 on the laptop, no drone, no radio hook)

Binaries: C:/dev/ggl-hw-run/r1 (round-1 fixed builds, sha256 prefixes in the lead's log).
All runs volatile; every file removed afterwards; dji_glasses pid 20504 unchanged through all runs.

## 1. Rows shm on tmpfs (lane D / I) - PASS
laneI_s2_sdr_daemon --replay syn.ph --realtime --rt --prio 50 --cpus 0xc --clock cntvct --shm /tmp/laneI_rows.shm
- 30.4 s: shm_tmpfs=1 (magic 0x01021994), 414749 lines, age p50 760 / p95 1010 / p99 1040 / max 1118 us, 0 lines over 20 ms, rec_lat max 445 us.
- 60.8 s: 829513 lines, max 1111 us, 0 over 20 ms, rec_lat max 515 us.
- Same binary with the shm on /data (ext4) earlier: max 35895 us, 452 lines over 20 ms. tmpfs is the fix.
- st_write_max_us 20931, st_flip_wait_max_us 32093 (status thread, off the RT thread).

## 2. VIDEO0 plane writer sdr_plane_out (lane C) - plane works, four defects
- laneC_hello PASS; dry run exit 0.
- T5 pattern 20 s: every HAL call -> 0, plane 4 acquired (mode 6), blending +240+0, 908 frames pushed, 907 popped, 0 push errors, plane released. Plane dump (dumpframe plane=4) shows the ramp and the bar: our frames are in VIDEO0.
- DEFECT C1 (crash on exit): SIGSEGV right after `display_release_plane -> 0`, on every exit path (normal, SIGTERM). Core analysis: pc in libduml_hal.so `duss_hal_display_close` +4: `ldr x8,[x0,#0x68]; ldr x2,[x8,#8]` with x8 = 0, i.e. the display object's ops pointer is NULL after releasing its last plane. natartos uses the same order (release_plane then display_close). Fix: do not call display_close after a successful release_plane of the last plane (or skip all HAL teardown after release and _exit); the kernel closes the handles. kill -9 proved the kernel path frees plane 4 cleanly.
- DEFECT C2 (core dumps to /blackbox): core_pattern is /blackbox/system/coredump/flight%n.core... (DJI flight-log partition, 91 % full, ulimit -c unlimited). Each crash wrote ~1 MB there. The lead deleted our 5 cores. Fix: setrlimit(RLIMIT_CORE, 0) at program start (and `ulimit -c 0` in every runbook line), for every binary we run on the goggles.
- DEFECT C3 (50 Hz instead of 100 Hz): pops settle at p50 20.0 ms in the real run and also in --dry-run. Margin sweep 3000/5000/7000/9000 us: the first 2 s at 9000 us reach p50 10.05 ms, then all settle at 20 ms. Cause: the period EMA in the main loop accepts a 20 ms interval (5000 < iv < 25000), next_push = lp + period - margin then misses the next latch, and the loop locks itself at 50 Hz. Fix: the panel period is known (100.08 Hz, 9.992 ms); fold measured intervals to the nearest multiple of the base period, or use the minimum interval; push for the next latch, never two periods ahead. Prove 100 Hz pops (p50 ~10 ms) on hardware.
- DEFECT C4 (tearing): the plane dump shows the bar's bottom part shifted, and the composed-screen dump (below) shows the bar in three horizontal pieces. Our renderer writes into a buffer that is still being scanned out: the "pop = previous frame returned when the next one is shown" assumption is not safe. Measure when a popped buffer is really free (e.g. render a frame-id stripe per buffer and dump), use 4 buffers, or render only into a buffer popped at least one full period ago.

## 3. Making our plane visible: blending order 2 works
- The GUI plane gfx0 (plane 5, order 2, per-pixel alpha) is opaque on 99.5 % of pixels (dump of plane 5). VIDEO0 at order 0 is hidden; the natartos fb_gui_hide overlay is not on these goggles (`gui-hide: no acknowledgement in 1 s`).
- blending order 3 -> `plane_blending_set -> -1001` (rejected; plane left with alpha 0).
- blending order 2 (same as gfx0) -> 0; /proc/display/plane shows `pos: 240-0, order: 2, alpha: 255`, and the composed screen shows OUR pattern full-screen above the GUI.
- SIDE EFFECT C5: release_plane resets pos and alpha but NOT order. After the order-2 run plane 4 kept `order: 2`; DJI's own live view would then cover its OSD. The lead restored it by one run of the order-0 binary (`order: 0, alpha: 0`, the original state). Fix: before release_plane, set blending back to the original (order 0, alpha 0), and verify after exit in the runbook.
- Proposal for the product: `--order 2` while streaming analog (full-screen picture above the GUI), exit restores order 0. DJI OSD/menus are hidden while it runs; our own OSD can be drawn in the frame.

## 4. Seeing the screen without a camera: the writeback plane
`echo dumpframe,vop=0,plane=7,num=1,path=<file> > /proc/display/testcmd` dumps plane 7 (wrb): the composed vop output, 1920x1080, 4 bytes per pixel, byte order B,G,R,x. It showed the GUI exactly, and our order-2 pattern on top. Caveat: wrb runs only while DJI keeps writeback active; when /proc/display/plane says `wrb ... actually disabled ... no free buffer or write done` the dump is a stale black buffer, not the screen.

## 5. GoPro HERO13 on the stand
On USB (VID_2672 PID_0059, HERO13 Black + UsbNcm, 172.25.117.51:8080). `/gopro/camera/info`, `/gopro/version`, `/gopro/media/list`, `/gopro/webcam/status` answer 200; `/gopro/camera/state`, `keep_alive`, `control/wired_usb?p=0|1` answer 500, state body all zeros (battery 0, internal battery 0; on 03.12 it was 86 %, usb_power true). Looks powered off / asleep while exposing the card. Note: `Get-PnpDevice -PresentOnly | Where InstanceId -match VID_2672` returned nothing at first; plain `Get-PnpDevice` showed it with Status OK.
