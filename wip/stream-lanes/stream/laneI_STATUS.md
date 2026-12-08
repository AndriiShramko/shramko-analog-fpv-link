# Lane I status (integration: daemon + real decoder on the goggles), 2026-12-08

Scripts: `bash stream/laneI_run.sh build|data|ref|cmp`; comparison tool `stream/laneI_cmp.c` (+ `laneI_cmp.exe`).
Data, host references and pulled results: `stream/laneI_data/` (`*_dev.log`, `speed_*.log`, `rt_*.log`).

- [x] build s2_sdr_daemon with stream/cvbs_stream.c (no stub) -> stream/laneI_s2_sdr_daemon, 219896 B, no warnings;
      status on the goggles says decoder=cvbs_stream
- [x] .ph files: s8_1, s8_6, t_a0c lane A (iq2ph, 11 records each), syn (gen_ntsc_fm seed 21, 130 fields, vdel 1/3
      = 45 fields, 2000 clicks/s, noise 0.08, 3 gaps of 23/46/33 ms); host truth check: 29611 of 29611 right, 129/129 fields
- [x] goggles --replay per .ph, shm pulled; laneI_cmp: shm == host decode (luma, row_sync_index, lines_total) and
      == test_cvbs_stream field PGMs for s8_6 (114 rows), t_a0c_a (103), syn (240 rows after 29611 lines);
      s8_1 places 0 lines on both (no V inside the run). Host callback hash == test_cvbs_stream hash on all four.
      Negative control: lane D stub daemon on the same syn -> MISMATCH (240 of 240 rows differ).
- [x] vs cvbs_snap: s8_6 37.18 dB on 114 common rows (worst 32.22); s8_1 and t_a0c_a: no common rows
- [x] goggles speed (--rt prio 50, cpus 0xc, rc 0/0/0): decode 27.48 / 28.22 ns/sample, whole replay 29.63 / 30.27,
      2.19x / 2.15x real time (2 runs, 5 passes of syn each, 42 C)
- [x] --realtime age (30.4 s, 414749 lines): shm on /data p50 760 / p95 1010 / p99 1040 / max 35895 us, 452 lines
      over 20 ms; --shm none p50 750 / p95 1000 / p99 1030 / max 1142 us, 0 over 20 ms
- [x] goggles: laneI_/laneA_/laneD_ files deleted (count 0); s2_sdr_daemon_snap untouched (same pid)
- [ ] open: rows shm on tmpfs (/tmp) not tested (lane rules keep files in /data/local/tmp/odji); the lead runs it

## Cost notes
- 2026-12-08 lane I: few turns; the most went to reading the daemon's replay/status code to learn how rows land in
  the shm (all fields into one rows[] array, last write wins). One line in daemon_STATUS.md ("shm rows = last
  callback per row, any field or flag") would have saved that read.
