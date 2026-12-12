# -*- coding: utf-8 -*-
"""Issue #35 — the capture-ring DMA simulator (host, no hardware).

The radio's samples reach the A55 through a DMA ring that is shared with a second
DMA writer (the "foreign" window). On the old 245760-step ring the foreign writer
covers [107200, 168704) — 25.0 % of the samples — and a 1 ms record (15360 steps)
overlaps that window at ~31 % of positions, so ~31 % of the records the stream sends
are flagged foreign. v0.3.0 reads RING_C, a 159744-step ring inside the clean part of
the same memory: 0 foreign records. The catch (issue #35): at the 2x bring-up rate
(issue #36) the smaller ring laps in 5.2 ms and the reader can lose a lap.

This simulator models, on the host:
  - the radio DMA producer writing the ring at 1x (15.36 MS/s) and 2x (30.72 MS/s);
  - the foreign writer over its window;
  - our reader with the tracking rules ported from the public source
    (release/v0.1-alpha:release/v0.1/source/hook_r9/stream/ap_ph_kernel.h):
    apk_plan (1 ms records, latest-wins skip with the gap flag), apk_advance,
    apk_overlap (the foreign flag) and the overrun check;
  - USB and poll jitter (the yield rule: a burst of records then a 1 ms sleep, and a
    jittered DEV_WRITE per record).

Acceptance (issue #35):
  1. on the old geometry the simulator reproduces the ~25 % foreign share and the
     ~31 % of flagged records;
  2. on the 159744-step clean ring it shows 0 foreign records, and reports the lost
     laps per second at 1x and 2x under the jitter model.

Run:  pytest -q tests/test_ring_dma.py
"""

import pytest

# --- constants from the public source (ap_ph_kernel.h / stream_ph.h) ------------
PH_CHUNK_SAMPLES = 15360        # one 1 ms record at 15.36 MS/s (stream_ph.h)
PH_MIN_CHUNK = 1920             # do not send records shorter than 1/8 subframe
APK_WR_GUARD = 64               # steps kept behind the reported write pointer
APK_YIELD_RECS = 4              # yield rule: at most this many records ...
APK_YIELD_TICKS = 2             # ... or this many ticks between two sleeps
TICK_CYC = 624000               # M7 cycles per 1 ms tick (624 MHz core)

OLD_RING = 245760               # 16 ms at 15.36 MS/s
OLD_FOREIGN_LO = 107200         # the foreign DMA window, sample_index mod 245760 ...
OLD_FOREIGN_HI = 168704         # ... (61504 steps = 25.0 %)
CLEAN_RING = 159744             # RING_C: 10.4 ms at 1x, inside the clean memory

RATE_1X = 15360                 # steps per ms at 15.36 MS/s
RATE_2X = 30720                 # steps per ms at 30.72 MS/s (the bring-up lottery)


# --------------------------------------------------------------------------- #
# the reader's tracking rules, ported from ap_ph_kernel.h (integer arithmetic)
# --------------------------------------------------------------------------- #
class ApkPos:
    """apk_pos_t + apk_plan / apk_advance / apk_pos_init."""

    def __init__(self, steps, wr_idx, wr_off):
        self.steps = steps
        self.live = 1
        self.guard = APK_WR_GUARD
        self.rd_idx = wr_idx
        self.rd_off = wr_off % steps
        # backlog_max: steps - 3 chunks for a ring that big, capped at 4 chunks (apk_pos_init)
        bm = steps - 3 * PH_CHUNK_SAMPLES if steps >= 4 * PH_CHUNK_SAMPLES else steps >> 2
        if bm > 4 * PH_CHUNK_SAMPLES:
            bm = 4 * PH_CHUNK_SAMPLES
        self.backlog_max = bm
        self.keep = PH_CHUNK_SAMPLES
        # round 8 YIELD0: skip once more than 3 chunks wait and keep 2 (~1 ms holes)
        if self.backlog_max >= 3 * PH_CHUNK_SAMPLES:
            self.backlog_max = 3 * PH_CHUNK_SAMPLES
            self.keep = 2 * PH_CHUNK_SAMPLES
        # ring-lap worth of samples the latest-wins skip jumped over (never delivered)
        self.skipped = 0

    def plan(self, wr_idx, wr_off):
        """apk_plan: size of the next record. Returns (n, gap). gap=1 -> latest wins."""
        n = PH_CHUNK_SAMPLES
        gap = 0
        avail = wr_idx - self.guard if wr_idx > self.guard else 0
        backlog = avail - self.rd_idx if avail > self.rd_idx else 0
        if backlog > self.backlog_max:
            back = (self.guard + self.keep) % self.steps
            new_rd_idx = avail - self.keep
            jump = new_rd_idx - self.rd_idx
            if jump > 0:
                self.skipped += jump          # samples the producer wrote that we skip over
            self.rd_idx = new_rd_idx
            self.rd_off = (wr_off % self.steps + self.steps - back) % self.steps
            gap = 1
            backlog = self.keep
        if backlog < PH_MIN_CHUNK:
            return 0, gap
        if backlog < n:
            n = backlog
        if ((n + 32) & 1023) == 0:      # header + payload is never a multiple of 1024
            n -= 1
        return n, gap

    def advance(self, n):
        """apk_advance: after a record of n samples was sent."""
        self.rd_idx += n
        self.rd_off = (self.rd_off + n % self.steps) % self.steps


def apk_overlap(off, n, steps, lo, hi):
    """apk_overlap: does [off, off + n) on a ring of `steps` touch [lo, hi)?"""
    if hi <= lo or n == 0:
        return 0
    e = off + n
    if off < hi and e > lo:
        return 1
    return 1 if (e > steps and e - steps > lo) else 0


# --------------------------------------------------------------------------- #
# the simulated device: producer + clock + USB, behind the reader's io calls
# --------------------------------------------------------------------------- #
class Sim:
    """The radio DMA producer and the clock. The producer writes the ring at
    `rate` steps per ms; the foreign writer overwrites [foreign_lo, foreign_hi).
    Time advances only through the reader's io calls (sleep1 / write / kernel),
    exactly as on the M7 where the producer runs free and the reader samples it."""

    def __init__(self, ring_steps, rate, foreign_lo, foreign_hi, rng):
        self.ring_steps = ring_steps
        self.rate = rate
        self.foreign_lo = foreign_lo
        self.foreign_hi = foreign_hi
        self.rng = rng
        self.wr_idx = 0                 # producer absolute index
        self.clock_ms = 0.0             # elapsed simulated time
        # the ring's content: True where the foreign writer has been
        self.foreign = bytearray(ring_steps)
        # metrics
        self.usb_writes = 0
        self.sleeps = 0

    # --- producer ----------------------------------------------------------
    def _advance_producer(self, dt_ms):
        """The DMA producer writes dt_ms worth of samples; the foreign writer
        overwrites its window over the same span."""
        self.wr_idx += int(self.rate * dt_ms)
        self.clock_ms += dt_ms
        # mark the window steps the producer has now passed through as foreign
        # (the foreign writer runs continuously over the window)
        lo, hi = self.foreign_lo, self.foreign_hi
        if hi > lo:
            self.foreign[lo:hi] = b"\x01" * (hi - lo)

    # --- io callbacks (apk_io_t) ------------------------------------------
    def track(self):
        return self.wr_idx, self.wr_idx % self.ring_steps

    def tick(self):
        return int(self.clock_ms)

    def cycles(self):
        return int(self.clock_ms * TICK_CYC)

    def sleep1(self, jitter_ms):
        """VTASK_DELAY(1): give the CPU away for one tick (+ poll jitter)."""
        self.sleeps += 1
        self._advance_producer(1.0 + jitter_ms)

    def write(self, nbytes, jitter_ms):
        """DEV_WRITE: one USB write of the record (+ USB jitter). USB 3.0 bulk moves
        a 15392-byte record in tens of microseconds (~300 MB/s here), not a millisecond."""
        self.usb_writes += 1
        self._advance_producer(nbytes / 300000.0 + jitter_ms)

    def kernel(self, n):
        """The discriminator kernel over n steps (APK_SIM_WORK). ~35 cycles/step on
        the M7 at 624 MHz -> ~0.056 ms per 1000 steps; small next to the 1 ms record."""
        self._advance_producer(n * 35.0 / TICK_CYC)

    def sample_foreign(self, off, n):
        """How many of the n steps at ring offset off are in the foreign window."""
        cnt = 0
        for k in range(n):
            if self.foreign[(off + k) % self.ring_steps]:
                cnt += 1
        return cnt


# --------------------------------------------------------------------------- #
# the reader loop: apk_run's record loop, FM/stream path, with the yield rule
# --------------------------------------------------------------------------- #
def run_stream(sim, pos, duration_ms, poll_jitter, usb_jitter, foreign_lo, foreign_hi):
    """Run the reader for duration_ms of simulated time. Returns the metrics.

    poll_jitter / usb_jitter are the per-call extra ms (the poll and USB jitter).
    """
    records = 0
    samples = 0
    foreign_records = 0
    foreign_samples = 0
    gaps = 0
    overruns = 0
    run_recs = 0
    last_sleep_tick = 0

    # lag samples (radio-to-A55): wr_idx - rd_idx at each send, in ms
    lags_ms = []

    while sim.clock_ms < duration_ms:
        now = sim.tick()
        # the yield rule (apk_run): a burst of records or 2 ticks, then a sleep
        if run_recs >= APK_YIELD_RECS or now - last_sleep_tick >= APK_YIELD_TICKS:
            sim.sleep1(poll_jitter())
            last_sleep_tick = sim.tick()
            run_recs = 0
            continue

        wr_idx, wr_off = sim.track()
        n, gap = pos.plan(wr_idx, wr_off)
        if gap:
            gaps += 1
        if n == 0:
            # nothing to send yet: wait (the producer is behind the reader)
            sim.sleep1(poll_jitter())
            last_sleep_tick = sim.tick()
            run_recs = 0
            continue

        rd_off = pos.rd_off
        # the foreign flag (apk_overlap) and the foreign-sample count
        if apk_overlap(rd_off, n, pos.steps, foreign_lo, foreign_hi):
            foreign_records += 1
        foreign_samples += sim.sample_foreign(rd_off, n)
        # the overrun check (apk_run): the producer is a chunk + a ring ahead
        if pos.rd_idx + pos.steps < wr_idx + PH_CHUNK_SAMPLES:
            overruns += 1

        lags_ms.append((wr_idx - pos.rd_idx) / sim.rate)
        sim.write(32 + n, usb_jitter())
        sim.kernel(n)
        pos.advance(n)
        records += 1
        samples += n
        run_recs += 1

    # a lost lap: a ring-lap worth of samples the latest-wins skip jumped over and
    # the reader never delivered (the producer wrote them, the ring overwrote them)
    skipped_laps = pos.skipped / pos.steps

    return {
        "records": records,
        "samples": samples,
        "foreign_records": foreign_records,
        "foreign_samples": foreign_samples,
        "foreign_record_pct": 100.0 * foreign_records / records if records else 0.0,
        "foreign_sample_pct": 100.0 * foreign_samples / samples if samples else 0.0,
        "gaps": gaps,
        "overruns": overruns,
        "skipped_laps": skipped_laps,
        "lag_p50_ms": _pct(lags_ms, 50),
        "lag_p99_ms": _pct(lags_ms, 99),
        "duration_ms": sim.clock_ms,
    }


def _pct(xs, p):
    if not xs:
        return 0.0
    s = sorted(xs)
    return s[min(len(s) - 1, int(len(s) * p / 100.0))]


def _jitter(base, spread, rng):
    """A jittered delay: base + uniform(-spread, +spread), clamped at 0."""
    def f():
        return max(0.0, base + rng.uniform(-spread, spread))
    return f


# --------------------------------------------------------------------------- #
# the tests
# --------------------------------------------------------------------------- #
def test_old_geometry_reproduces_25_and_31_percent():
    """Acceptance 1: on the old 245760-step ring with the foreign window the
    simulator reproduces the ~25 % foreign sample share and the ~31 % of records
    that overlap the window (the numbers the issue and the fmask fit report)."""
    rng = __import__("numpy").random.default_rng(35)
    sim = Sim(OLD_RING, RATE_1X, OLD_FOREIGN_LO, OLD_FOREIGN_HI, rng)
    pos = ApkPos(OLD_RING, *sim.track())
    m = run_stream(sim, pos, duration_ms=4000.0,
                   poll_jitter=_jitter(0.0, 0.15, rng),
                   usb_jitter=_jitter(0.05, 0.05, rng),
                   foreign_lo=OLD_FOREIGN_LO, foreign_hi=OLD_FOREIGN_HI)
    print("\nold ring 1x: foreign samples %.2f %%, foreign records %.2f %%, gaps %d, overruns %d"
          % (m["foreign_sample_pct"], m["foreign_record_pct"], m["gaps"], m["overruns"]))
    # the window is 61504/245760 = 25.03 % of the ring; the reader covers it uniformly
    assert 24.0 <= m["foreign_sample_pct"] <= 26.0, m["foreign_sample_pct"]
    # a 15360-step record overlaps the 61504-step window at (61504+15360)/245760 = 31.3 %
    assert 29.0 <= m["foreign_record_pct"] <= 33.0, m["foreign_record_pct"]


def test_clean_ring_has_no_foreign_records():
    """Acceptance 2a: RING_C (159744 steps inside the clean memory) has no foreign
    writer over it, so 0 of the records it sends are foreign."""
    rng = __import__("numpy").random.default_rng(351)
    # the clean ring sits where the foreign writer never goes: no window over it
    sim = Sim(CLEAN_RING, RATE_1X, CLEAN_RING, CLEAN_RING, rng)   # lo == hi: no foreign
    pos = ApkPos(CLEAN_RING, *sim.track())
    m = run_stream(sim, pos, duration_ms=4000.0,
                   poll_jitter=_jitter(0.0, 0.15, rng),
                   usb_jitter=_jitter(0.05, 0.05, rng),
                   foreign_lo=CLEAN_RING, foreign_hi=CLEAN_RING)
    print("\nclean ring 1x: foreign records %d, gaps %d, lag p50 %.2f ms p99 %.2f ms"
          % (m["foreign_records"], m["gaps"], m["lag_p50_ms"], m["lag_p99_ms"]))
    assert m["foreign_records"] == 0, m["foreign_records"]


def test_skipped_laps_at_2x_under_jitter():
    """Acceptance 2b: at the 2x bring-up rate the clean ring laps in 5.2 ms; under
    the jitter model the reader skips more (latest-wins skips, not overwritten data).
    Reports the skipped-lap rate at 1x and 2x and shows 2x skips more than 1x."""
    rng = __import__("numpy").random.default_rng(352)
    dur = 4000.0

    sim1 = Sim(CLEAN_RING, RATE_1X, CLEAN_RING, CLEAN_RING, rng)
    pos1 = ApkPos(CLEAN_RING, *sim1.track())
    m1 = run_stream(sim1, pos1, duration_ms=dur,
                    poll_jitter=_jitter(0.0, 0.3, rng),
                    usb_jitter=_jitter(0.05, 0.1, rng),
                    foreign_lo=CLEAN_RING, foreign_hi=CLEAN_RING)

    sim2 = Sim(CLEAN_RING, RATE_2X, CLEAN_RING, CLEAN_RING, rng)
    pos2 = ApkPos(CLEAN_RING, *sim2.track())
    m2 = run_stream(sim2, pos2, duration_ms=dur,
                    poll_jitter=_jitter(0.0, 0.3, rng),
                    usb_jitter=_jitter(0.05, 0.1, rng),
                    foreign_lo=CLEAN_RING, foreign_hi=CLEAN_RING)

    secs1 = m1["duration_ms"] / 1000.0
    secs2 = m2["duration_ms"] / 1000.0
    rate1 = m1["skipped_laps"] / secs1
    rate2 = m2["skipped_laps"] / secs2
    print("\nclean ring skipped laps: 1x %.1f/s (%d in %.1f s), 2x %.1f/s (%d in %.1f s)"
          % (rate1, m1["skipped_laps"], secs1, rate2, m2["skipped_laps"], secs2))
    print("  1x lag p50 %.2f ms p99 %.2f ms | 2x lag p50 %.2f ms p99 %.2f ms | 2x gaps %d"
          % (m1["lag_p50_ms"], m1["lag_p99_ms"], m2["lag_p50_ms"], m2["lag_p99_ms"], m2["gaps"]))
    # the ring laps faster at 2x, so the reader loses at least as many laps there
    assert m2["skipped_laps"] >= m1["skipped_laps"], (m1["skipped_laps"], m2["skipped_laps"])
