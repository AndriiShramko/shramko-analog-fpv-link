# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np

MiB = 1048576.0
RING_RATE = 122.88e6          # B/s, 8 B per step at 15.36 MS/s
FS = 15.36e6

print("== MPU RASR 0x1308002b decode")
r = 0x1308002b
print(" XN", (r >> 28) & 1, "AP", (r >> 24) & 7, "TEX", (r >> 19) & 7, "S", (r >> 18) & 1,
      "C", (r >> 17) & 1, "B", (r >> 16) & 1, "SIZE", (r >> 1) & 31, "->", 2 ** (((r >> 1) & 31) + 1) / MiB, "MiB EN", r & 1)

print("== lap policy lags (ms)")
for name, rl in (("I8/S8", 0x1e0000), ("RAW", 0x180000)):
    print(f" {name}: ring {rl/RING_RATE*1e3:.2f} ms, jump-to lag {rl/4/RING_RATE*1e3:.2f} ms, trigger {rl*3/4/RING_RATE*1e3:.2f} ms")
# overshoot past trigger: one chunk of gain
raw_req = 65536 / (25.52 * MiB)
print(f" RAW per 64KiB request {raw_req*1e3:.3f} ms; ring time per 64KiB {65536/RING_RATE*1e3:.3f} ms; gain per chunk {(raw_req-65536/RING_RATE)*1e3:.2f} ms -> max lag {9.6+(raw_req-65536/RING_RATE)*1e3:.2f} ms")
s8_rate = 4.1 * MiB           # samples/s (1 B per sample)
s8_chunk_wall = 65536 / s8_rate
print(f" S8 chunk 65536 samples: wall {s8_chunk_wall*1e3:.2f} ms, signal {65536/FS*1e3:.2f} ms, max lag before check {4.0 + s8_chunk_wall*1e3 - 65536/FS*1e3:.2f} ms (ring 16 ms)")

print("== uncached-load inference from I8 '8.2 MB/s' (s2_ap_hook.c:522)")
for unit, rate in (("MB", 8.2e6), ("MiB", 8.2 * MiB)):
    t64 = 65536 / rate
    comp = t64 - raw_req
    per_pair = comp / 32768
    print(f" {unit}: 64KiB out {t64*1e3:.2f} ms, minus USB {raw_req*1e3:.2f} -> {comp*1e3:.2f} ms; {per_pair*1e9:.0f} ns/pair = {per_pair/2*1e9:.0f} ns per load+share of ~12 instr")
s8_per = 1 / s8_rate
print(f" S8: {s8_per*1e9:.0f} ns/sample total, {(s8_per - raw_req/65536)*1e9:.0f} ns without USB share; real time needs {1/FS*1e9:.1f} ns/sample; RT fraction {s8_rate/FS*100:.1f}%")

print("== new_mrc_d2 with plain LDR (4 per output, m7_kernels.s:193-200)")
out_rate = FS / 2
for lat in (50e-9, 60e-9, 80e-9, 120e-9):
    for mhz in (400, 600):
        t = 4 * lat + 47 / (mhz * 1e6)
        print(f" load {lat*1e9:.0f} ns, {mhz} MHz CPI1: {t*1e9:.0f} ns/output vs budget {1/out_rate*1e9:.0f} ns -> {t*out_rate*100:.0f}% of real time")
print(f" words/s needed MRC: {2*FS/1e6:.2f} M -> budget {1/(2*FS)*1e9:.1f} ns per word load")

print("== DEV_WRITE per-request models for small packets")
for pk in (2048, 4096, 16384):
    print(f" {pk} B: H1 (1 request per 1 ms tick) -> {pk/1e-3/1e6:.2f} MB/s max; at 37.4 ns/B copy -> {pk*37.4e-9*1e3:.3f} ms per request")
print(f" S2 7.68 MB/s at 37.4 ns/B copy-bound (if DEV_WRITE copies on the AP CPU): {7.68e6*37.4e-9*100:.1f}% of AP time")
print(f" S1 needs {RING_RATE/MiB:.1f} MiB/s = {RING_RATE/(25.52*MiB):.2f}x the best measured 25.52 MiB/s")

print("== snapshot interval wait")
for P in (101, 142):
    print(f" loop {P} ms, valid run 10.97 ms -> max wait to next valid run {P-10.97:.1f} ms; worst event->E3T ~ {P - 10.97 + 10.97 + 73.5:.0f} ms")

print("== E3T decode real-time factor (measured 17/21 ms per 10.97 ms)")
for d in (17, 21):
    print(f" {d} ms / 10.97 ms = {d/10.97:.2f}x real time")

print("== foreign producer collision model (steady ring writer 61.44 MB/s on [0x28000,0xA0000))")
def collide(ring_len, L, seconds=2.0, gran=256, seed=1):
    rng = np.random.default_rng(seed)
    win0, win1 = 0x28000, 0xA0000
    wlen = win1 - win0
    Tf = wlen / 61.44e6
    phi = rng.uniform(0, Tf)
    laps = int(seconds * RING_RATE / ring_len)
    g = np.arange(win0, win1, gran, dtype=np.float64)
    bad = 0
    tot = 0
    for k in range(laps):
        tw = (k * ring_len + g) / RING_RATE          # our write time
        tr = tw + L / RING_RATE                       # our read time
        # foreign writes granule at phi + (g-win0)/61.44e6 + n*Tf ; is there n with tw < t < tr ?
        base = phi + (g - win0) / 61.44e6
        n = np.ceil((tw - base) / Tf)
        tf = base + n * Tf
        bad += np.count_nonzero(tf < tr)
        tot += g.size
    return bad * gran, laps

for ring_len, nm in ((0x1e0000, "ring 0x1e0000"), (0x180000, "ring 0x180000")):
    for L in (8192, 16384, 491520, 1474560):
        b, laps = collide(ring_len, L)
        print(f" {nm} lag {L/RING_RATE*1e3:6.3f} ms: corrupted {b/laps/1024:8.1f} KiB per lap = {b/laps/RING_RATE*1e3:6.3f} ms of signal per {ring_len/RING_RATE*1e3:.1f} ms lap")
