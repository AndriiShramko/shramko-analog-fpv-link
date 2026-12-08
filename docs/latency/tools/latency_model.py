# SPDX-License-Identifier: AGPL-3.0-or-later
"""Monte-Carlo model of added latency, RF at the goggles antenna -> photon, for the radical options.
All inputs are ESTIMATES unless marked measured. Prints min / mean / p95 / max in ms per scenario.
Each component: ('name', kind, a, b): kind 'c' = constant a, 'u' = uniform(a, b)."""
import numpy as np

N = 200_000
rng = np.random.default_rng(1)
LINE = 0.06356          # NTSC line, ms
FIELD = 16.683          # NTSC field, ms
F100 = 10.0             # vop0 frame at 100 Hz, ms
SCAN100 = 1080 / 1112 * F100   # active scan time at 100 Hz (panel vtotal 1112, DT seeya_049_re)

S = {
 'S0 today: snapshot + file + 50 ms poll + GUI push @100Hz': [
    ('age inside 10.97 ms valid run (measured run length)', 'u', 0, 10.97),
    ('rest of 16 ms capture window', 'u', 0, 5.0),
    ('USB 2 MB snapshot (measured ~90)', 'c', 90, 0),
    ('cvbs_snap decode (measured 17-21)', 'u', 17, 21),
    ('render canvas + 921 KB atomic write (est)', 'u', 1, 3),
    ('mod_sdr_view poll usleep 50000/60000 (binary)', 'u', 0, 50),
    ('mod read 921 KB + draw (est)', 'u', 1, 3),
    ('wait vsync @100 Hz', 'u', 0, F100),
    ('compositor/latch queue 0-1 frame (est)', 'u', 0, F100),
    ('scan to row', 'u', 0, SCAN100)],
 'S1 stream int8 64 KiB chunks @15.36 MB/s, file+poll kept': [
    ('64 KiB chunk fill (4.27 ms)', 'u', 0, 65536 / 15.36e3),
    ('USB 64 KiB @25 MB/s (measured rate)', 'c', 65536 / 25e3, 0),
    ('E3T streaming decode per chunk (est)', 'u', 0.2, 0.6),
    ('file write + poll 50 ms + read', 'u', 2, 56),
    ('wait vsync @100 Hz', 'u', 0, F100),
    ('compositor/latch queue 0-1 frame (est)', 'u', 0, F100),
    ('scan to row', 'u', 0, SCAN100)],
 'S2 stream 8 KiB, shm, own plane, push per field @100Hz': [
    ('8 KiB chunk fill @15.36 MB/s', 'u', 0, 8192 / 15.36e3),
    ('AP+USB+reap per chunk (est)', 'u', 0.2, 0.5),
    ('E3T decode chunk (NEON est)', 'u', 0.03, 0.1),
    ('rest of field until push (bob, line pos)', 'u', 0, FIELD),
    ('latch: wait vsync @100 Hz', 'u', 0, F100),
    ('scan to row', 'u', 0, SCAN100)],
 'S3 stream 8 KiB, beam racing in scanned buffer, free 100 Hz': [
    ('8 KiB chunk fill @15.36 MB/s', 'u', 0, 8192 / 15.36e3),
    ('AP+USB+reap per chunk (est)', 'u', 0.2, 0.5),
    ('E3T decode chunk (NEON est)', 'u', 0.03, 0.1),
    ('until scan-out reaches the row (free-run)', 'u', 0, F100),
    ('Iris PT + VOP line buffers (est)', 'u', 0.05, 0.2)],
 'S4 genlock 59.94 (60 Hz vic + vsync phase reset) + beam racing, 4 KiB': [
    ('4 KiB chunk fill @15.36 MB/s', 'u', 0, 4096 / 15.36e3),
    ('AP+USB+reap per chunk (est)', 'u', 0.15, 0.4),
    ('E3T decode chunk (NEON est)', 'u', 0.02, 0.06),
    ('safety lead (covers jitter) (design)', 'c', 0.5, 0),
    ('row shear top->bottom @1112 vtotal (calc)', 'u', 0, 240 * (4.5 * FIELD / 1112 - LINE)),
    ('Iris PT + VOP line buffers (est)', 'u', 0.05, 0.2)],
 'S5 floor: 1-line chunks, tuned vtotal, 0.3 ms lead': [
    ('1 line', 'u', 0, LINE),
    ('AP+USB+reap (est, best)', 'u', 0.1, 0.25),
    ('E3T decode line', 'c', 0.01, 0),
    ('safety lead', 'c', 0.3, 0),
    ('Iris PT + VOP line buffers (est)', 'u', 0.05, 0.2)],
}

def draw(kind, a, b):
    return np.full(N, a) if kind == 'c' else rng.uniform(a, b, N)

print('%-66s %7s %7s %7s %7s' % ('scenario (added RF->photon, ms)', 'min', 'mean', 'p95', 'max'))
for name, comps in S.items():
    tot = sum(draw(k, a, b) for _, k, a, b in comps)
    print('%-66s %7.2f %7.2f %7.2f %7.2f' % (name, tot.min(), tot.mean(), np.percentile(tot, 95), tot.max()))
print('row shear at 60 Hz, vtotal 1112, 240 lines x4.5: %.3f ms' % (240 * (4.5 * FIELD / 1112 - LINE)))
print('vtotal for zero shear at 59.94 Hz (4.5 rows per analog line): %.0f' % (FIELD / (LINE / 4.5)))
print('NTSC 59.94 vs 60.00 Hz drift: %.1f us per field, %.2f ms per second' % (FIELD * 1e3 * (1 - 59.94 / 60.0), 1e3 * (1 / 59.94 - 1 / 60.0) * 59.94))
print('chunk time @15.36 MB/s int8: 4K %.2f  8K %.2f  64K %.2f ms; @7.68 MB/s 64K %.2f ms; raw pair ring 64K %.2f ms' % (
    4096 / 15.36e3, 8192 / 15.36e3, 65536 / 15.36e3, 65536 / 7.68e3, 65536 / 122.88e3))
print('AP S8 demod speed-up needed: 15.36 MS/s %.2fx, 7.68 MS/s %.2fx (measured 4.1 MB/s)' % (15.36 / 4.1, 7.68 / 4.1))
print('cvbs_snap real-time factor: %.2f (one ant), %.2f (MRC) [decode ms / signal ms]' % (17 / 10.97, 21 / 10.97))
