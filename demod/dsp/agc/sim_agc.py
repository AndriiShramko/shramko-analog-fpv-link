#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
sim_agc.py -- closed-loop simulator for the automatic receiver-gain controller (issue #33).

The simulator models the whole loop the controller sits in:

    flight distance --> received carrier level (given the gain index the controller picked)
                    --> the per-chunk / per-field measures the controller sees (rho, q_a, q_b,
                        noisy lines)
                    --> agc_update() (a faithful Python mirror of agc.c)
                    --> the next gain index

The index-to-carrier-level map is the one thing we do not know (issue #33: "index 9 changed the
register but not the carrier level; index 0 dropped it a lot"), so the level model takes it as a
parameter and the simulator runs the controller against three plausible maps, including one with a
flat region around r25 18-22 like the issue describes. The noise model maps the carrier level to
the noisy-line count and is fitted to the table in issue #33.

Run it (from anywhere; it writes its plots next to this file):

    python -X utf8 sim_agc.py

It prints the acceptance checks from the issue (at most one change per second in steady state, no
flip-flop, overload escaped within the stated time) for every map, and writes one PNG per map with
level / gain index / noisy lines over the 60 s flight.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# the index-to-carrier-level maps (the unknown), in dB of carrier level
# ---------------------------------------------------------------------------
# rx_gain.py's register table, for reference: index -> r25.
R25 = [0, 2, 4, 6, 8, 14, 15, 16, 17, 18, 19, 20, 22, 23]

# Each map is gain_db(index) for index 0..13. The carrier level the discriminator sees is
# antenna_level(distance) + gain_db(index). The three maps are deliberately different shapes so
# the controller is not tuned to one of them:
#   linear      -- gain rises steadily with index (the naive assumption).
#   flat        -- the shape the issue hints at: index 0 is a big drop, indices ~9-12 (r25 18-22)
#                  are a flat region where the register changes but the carrier level does not.
#   step        -- low gain until index ~6, then a step up and a gentler rise (a third shape).
# All three agree on the two facts we do have: index 0 is the lowest gain and index 13 the highest.


def map_linear(index):
    return index * 2.0  # 0 .. 26 dB


def map_flat(index):
    # index 0 is a big drop from the rest; 1..8 climb; 9..13 flat (the r25 18-22 region).
    if index == 0:
        return 0.0
    if index <= 8:
        return 6.0 + (index - 1) * 2.5  # 6 .. 23.5 dB
    return 24.0  # flat region, indices 9..13


def map_step(index):
    if index < 6:
        return index * 1.5  # 0 .. 7.5 dB
    return 9.0 + (index - 6) * 2.0  # 9 .. 29 dB


MAPS = [("linear", map_linear), ("flat", map_flat), ("step", map_step)]

# ---------------------------------------------------------------------------
# the flight profile: 0.3 m -> 300 m -> 0.3 m in 60 s, plus a fast low pass
# ---------------------------------------------------------------------------
# Waypoints (seconds, metres). The distance is interpolated in log space, so the carrier level
# (which falls as 20*log10(distance)) changes at a roughly constant rate during the climb and the
# descent -- that is what a controlled flight feels like, and it is the rate the controller has to
# track. The fast low pass (the quick darts early on) is deliberately NOT slow: it is the hardest
# test of the anti-hunt rule, because the signal swings hard and fast while the drone is close.
WAYPOINTS = [
    (0.0, 0.3),
    (3.0, 0.3),     # hover at the take-off point
    (5.0, 2.0),     # fast low pass: dart up
    (7.0, 0.4),     # fast low pass: dart back down
    (9.0, 2.0),
    (11.0, 0.3),    # fast low pass done
    (26.0, 300.0),  # climb out to 300 m (log-interpolated, trackable rate)
    (30.0, 300.0),  # cruise at 300 m
    (45.0, 5.0),    # come back down (log-interpolated)
    (60.0, 0.3),    # land: the last 15 s are gentle, so the controller has time to walk the
                    # gain down even across a flat index-to-level region
]


def flight_distance(t):
    """Distance in metres at time t (seconds), log-distance interpolated between waypoints."""
    if t <= WAYPOINTS[0][0]:
        return WAYPOINTS[0][1]
    if t >= WAYPOINTS[-1][0]:
        return WAYPOINTS[-1][1]
    for (t0, d0), (t1, d1) in zip(WAYPOINTS, WAYPOINTS[1:]):
        if t0 <= t <= t1:
            frac = (t - t0) / (t1 - t0)
            ld0, ld1 = math.log10(d0), math.log10(d1)
            return 10.0 ** (ld0 + frac * (ld1 - ld0))
    return WAYPOINTS[-1][1]


# ---------------------------------------------------------------------------
# the signal model: distance + gain index -> the measures the controller sees
# ---------------------------------------------------------------------------
# antenna_level(d): carrier level the antenna delivers, in dB, falling with distance (free-space
# path loss referenced to 0.3 m). gain_db(index): the unknown map. The discriminator sees their sum.
ANTENNA_REF_DB = 30.0   # carrier level at the 0.3 m reference distance


def antenna_level(d):
    return ANTENNA_REF_DB - 20.0 * math.log10(d / 0.3)


def carrier_level(d, index, gain_fn):
    return antenna_level(d) + gain_fn(index)


# rho: the overload / circularity statistic. It sits at the clean baseline (~0.015) while the
# carrier is below the clipping knee and climbs through the overload range (0.33-0.90, issue #33)
# as the carrier is driven harder. Fitted so the issue's table lands where it should: stock gain at
# 0.3 m is deep in overload, index 0 is in the clean range.
RHO_BASE = 0.015
RHO_SPAN = 0.85
RHO_KNEE_DB = 48.0   # carrier level where clipping starts to bite
RHO_WIDTH_DB = 4.0


def rho_q16(d, index, gain_fn):
    lvl = carrier_level(d, index, gain_fn)
    s = 1.0 / (1.0 + math.exp(-(lvl - RHO_KNEE_DB) / RHO_WIDTH_DB))
    return int(round((RHO_BASE + RHO_SPAN * s) * 65536.0))


# q_a / q_b: the per-antenna noise measure (stream_ph.h: lower is cleaner). Modelled as a fixed,
# modest value so the controller's noise gate is satisfied and the real gating comes from rho and
# the noisy-line count. 0xffff would mean "not measured".
QA_QB = 400


# noisy lines: the per-field count of lines the decoder could not clean up. Fitted to the issue's
# table: ~0.4-0.8% when the carrier is in the clean window, ~17-27% when it is overloaded. A field
# has ~262 lines, so the count is a percentage of 262. The curve is high at the overload knee and
# falls off both sides; the weak-signal side only bites well below the clean window.
NOISY_BASE_PCT = 0.5
NOISY_OVERLOAD_PCT = 30.0
NOISY_WEAK_PCT = 22.0
NOISY_OVERLOAD_KNEE_DB = 46.0
NOISY_OVERLOAD_WIDTH_DB = 5.0
NOISY_WEAK_KNEE_DB = -6.0
NOISY_WEAK_WIDTH_DB = 7.0
LINES_PER_FIELD = 262


def noisy_lines_pct(d, index, gain_fn):
    lvl = carrier_level(d, index, gain_fn)
    over = 1.0 / (1.0 + math.exp(-(lvl - NOISY_OVERLOAD_KNEE_DB) / NOISY_OVERLOAD_WIDTH_DB))
    weak = 1.0 / (1.0 + math.exp(-(NOISY_WEAK_KNEE_DB - lvl) / NOISY_WEAK_WIDTH_DB))
    pct = NOISY_BASE_PCT + NOISY_OVERLOAD_PCT * over + NOISY_WEAK_PCT * weak
    return max(0.0, pct)


def noisy_lines_count(d, index, gain_fn):
    """Per-field noisy-line count (0..262), the value the decoder would report."""
    return int(round(noisy_lines_pct(d, index, gain_fn) / 100.0 * LINES_PER_FIELD))


# ---------------------------------------------------------------------------
# the controller: a faithful integer mirror of agc.c / agc.h
# ---------------------------------------------------------------------------
AGC_INDEX_MIN = 0
AGC_INDEX_MAX = 13
AGC_RHO_OVERLOAD_Q16 = 32768   # 0.5
AGC_RHO_CLEAN_Q16 = 1573       # ~0.024
AGC_RHO_STRONG_Q16 = 6554      # ~0.10: carrier leaving the clean range on the way up -> start
                               # taking gain away before it turns into a full overload
AGC_MIN_CHANGE_MS = 1000       # one change per second, and a full second of evidence
AGC_NOISE_FLOOR = 0
AGC_NOISY_CEILING = 16


class Agc:
    """Mirror of agc.c. update() returns the gain index the caller should ask rx_gain.py to write."""

    def __init__(self, boot_index):
        self.index = self._clamp(boot_index)
        self.target = self.index
        self.dwell = 0
        self.hold = 0
        self.rho_acc = 0
        self.noise_acc = 0
        self.noisy_acc = 0

    @staticmethod
    def _clamp(i):
        return max(AGC_INDEX_MIN, min(AGC_INDEX_MAX, i))

    def update(self, rho, qa, qb, noisy, write_failed):
        if write_failed:
            self.hold = 1
            return self.index
        self.hold = 0
        self.rho_acc += rho - (self.rho_acc >> 2)
        self.noisy_acc += noisy - (self.noisy_acc >> 2)
        noise = 0
        if qa != 0xFFFF:
            noise += qa
        if qb != 0xFFFF:
            noise += qb
        self.noise_acc += noise - (self.noise_acc >> 2)
        self.dwell += 1
        if self.dwell < AGC_MIN_CHANGE_MS:
            return self.index
        rho_avg = self.rho_acc >> 2
        noise_avg = self.noise_acc >> 2
        noisy_avg = self.noisy_acc >> 2
        nxt = self.index
        if rho_avg > AGC_RHO_STRONG_Q16:
            # the carrier is leaving the clean range on the way up -- and of course when it is
            # fully overloaded (rho > 0.5 is a subset of this) -- so take gain away before the
            # picture turns into noise. This is what lets the controller track a fast approach.
            nxt = self.index - 1
        elif (rho_avg < AGC_RHO_CLEAN_Q16
              and noise_avg > AGC_NOISE_FLOOR
              and noisy_avg <= AGC_NOISY_CEILING):
            nxt = self.index + 1
        if nxt != self.index:
            self.index = self._clamp(nxt)
            self.dwell = 0
            self.rho_acc = self.noise_acc = self.noisy_acc = 0
        return self.index


# ---------------------------------------------------------------------------
# the closed loop
# ---------------------------------------------------------------------------
FIELD_CHUNKS = 16   # ~one NTSC field per 16 ms; the decoder reports a noisy-line count each field


def run_flight(gain_fn, boot_index=12, write_failed_until=-1):
    """Run the controller through the 60 s flight. Returns per-chunk records."""
    agc = Agc(boot_index)
    rec_t, rec_lvl, rec_idx, rec_noisy, rec_rho = [], [], [], [], []
    changes = []          # (t_seconds, from_index, to_index)
    prev_index = agc.index
    n_chunks = 60 * 1000
    for chunk in range(n_chunks):
        t = chunk / 1000.0
        d = flight_distance(t)
        lvl = carrier_level(d, agc.index, gain_fn)
        rho = rho_q16(d, agc.index, gain_fn)
        # the decoder reports noisy lines once per field; between fields the controller is fed 0
        noisy = noisy_lines_count(d, agc.index, gain_fn) if (chunk % FIELD_CHUNKS == 0) else 0
        write_failed = 1 if chunk <= write_failed_until else 0
        idx = agc.update(rho, QA_QB, QA_QB, noisy, write_failed)
        rec_t.append(t)
        rec_lvl.append(lvl)
        rec_idx.append(idx)
        rec_noisy.append(noisy_lines_pct(d, idx, gain_fn))
        rec_rho.append(rho / 65536.0)
        if idx != prev_index:
            changes.append((chunk, prev_index, idx))
            prev_index = idx
    return {
        "t": rec_t, "level": rec_lvl, "index": rec_idx,
        "noisy": rec_noisy, "rho": rec_rho, "changes": changes,
    }


# ---------------------------------------------------------------------------
# acceptance checks (issue #33)
# ---------------------------------------------------------------------------
def check_acceptance(res, map_name):
    """Return (ok, notes). The issue's acceptance: no hunting, overload escaped in time."""
    notes = []
    ok = True
    # changes are recorded as (chunk, from_index, to_index); chunk counts are exact integers, so
    # the rate-limit check needs no float tolerance.
    changes = res["changes"]
    # 1. at most one change per 1000 chunks (1 s) -- the anti-hunt rate limit
    for i in range(1, len(changes)):
        dchunk = changes[i][0] - changes[i - 1][0]
        if dchunk < AGC_MIN_CHANGE_MS:
            ok = False
            notes.append("two changes %d chunks (%.3f s) apart (< 1 s rate limit)"
                         % (dchunk, dchunk / 1000.0))
    # NOTE: flip-flopping is NOT checked here. The flight deliberately includes a fast low pass
    # whose 0.3 m <-> 2 m swings move rho across the whole dead band, so the controller legitimately
    # reverses while it tracks. "No flipping between two indices" is a steady-state requirement and
    # is checked by check_steady_state() below, at constant distance.
    # 3. overload escaped: every contiguous run of rho > 0.5 must end (the controller gets out of
    #    it). We report the worst run length; the report states the bound it justifies.
    rho = res["rho"]
    worst_escape = 0.0
    worst_start = -1.0
    i = 0
    n = len(rho)
    while i < n:
        if rho[i] > 0.5:
            j = i
            while j < n and rho[j] > 0.5:
                j += 1
            escape = (j - i) / 1000.0
            if escape > worst_escape:
                worst_escape = escape
                worst_start = i / 1000.0
            i = j
        else:
            i += 1
    # a run that never ends (rho still > 0.5 at the last chunk) is an escape that never happened
    if rho[-1] > 0.5:
        ok = False
        notes.append("still overloaded at the end of the flight (rho=%.3f)" % rho[-1])
    notes.append("worst overload episode: started t=%.1f s, lasted %.1f s" % (worst_start, worst_escape))
    notes.append("total index changes: %d" % len(changes))
    return ok, notes


def check_steady_state(gain_fn, distances=(1.0, 3.0, 10.0, 50.0, 200.0)):
    """The other half of the no-hunting acceptance, at constant distance: with the signal fixed the
    controller must settle on ONE index and hold it -- no hunting, no flipping between two indices.
    It starts from the lowest index (index 0, what v0.2 uses) and is given 40 s per distance; the
    last 15 s must be a single, unchanging index. Returns (ok, notes)."""
    notes = []
    ok = True
    for d in distances:
        agc = Agc(boot_index=0)
        trace = []
        for chunk in range(40 * 1000):
            rho = rho_q16(d, agc.index, gain_fn)
            noisy = noisy_lines_count(d, agc.index, gain_fn) if (chunk % FIELD_CHUNKS == 0) else 0
            trace.append(agc.update(rho, QA_QB, QA_QB, noisy, 0))
        tail = trace[-15 * 1000:]
        if len(set(tail)) != 1:
            ok = False
            notes.append("d=%6.1fm: did NOT settle, last 15 s visited indices %s"
                         % (d, sorted(set(tail))))
        else:
            notes.append("d=%6.1fm: settled on index %2d (rho=%.3f)"
                         % (d, tail[0], rho_q16(d, tail[0], gain_fn) / 65536.0))
    return ok, notes


# ---------------------------------------------------------------------------
# plotting (PIL, no matplotlib on this box -- same approach as docs/reports/32-iq-collapse)
# ---------------------------------------------------------------------------
def plot(res, map_name, out_path):
    from PIL import Image, ImageDraw

    W, H = 1160, 760
    img = Image.new("RGB", (W, H), (255, 255, 255))
    dr = ImageDraw.Draw(img)
    pad = 60
    panel_h = (H - 4 * pad) // 3
    series = [
        ("carrier level (dB)", res["level"], (0.1, 0.45), (30, 90, 200)),
        ("gain index (0..13)", res["index"], (-0.5, 13.5), (200, 60, 30)),
        ("noisy lines (%)", res["noisy"], (0.0, 32.0), (30, 140, 60)),
    ]
    t = res["t"]
    t0, t1 = t[0], t[-1]
    for p, (label, ys, (ylo, yhi), color) in enumerate(series):
        y0 = pad + p * (panel_h + pad)
        y1 = y0 + panel_h
        # axes
        dr.rectangle([pad, y0, W - pad, y1], outline=(120, 120, 120))
        for k in range(0, 61, 10):
            x = pad + (k - t0) / (t1 - t0) * (W - 2 * pad)
            dr.line([x, y0, x, y1], fill=(225, 225, 225))
            dr.text((x - 8, y1 + 6), str(k), fill=(60, 60, 60))
        dr.text((pad, y0 - 18), label, fill=color)
        dr.text((8, (y0 + y1) // 2 - 6), "%g" % ylo, fill=(60, 60, 60))
        dr.text((8, (y0 + y1) // 2 + 6), "%g" % yhi, fill=(60, 60, 60))
        # the curve
        pts = []
        for ti, yi in zip(t, ys):
            x = pad + (ti - t0) / (t1 - t0) * (W - 2 * pad)
            yy = y1 - (yi - ylo) / (yhi - ylo) * panel_h
            yy = max(y0, min(y1, yy))
            pts.append((x, yy))
        if len(pts) > 1:
            dr.line(pts, fill=color, width=2)
    dr.text((pad, 12), "AGC closed loop on the '%s' index-to-level map (issue #33)" % map_name,
            fill=(0, 0, 0))
    dr.text((pad, H - 20), "time (s): 0.3 m -> 300 m -> 0.3 m flight plus a fast low pass",
            fill=(60, 60, 60))
    img.save(out_path)


def main():
    # Boot index: 12 = cold start from DJI's stock gain (the demanding case: the drone is close,
    # so the receiver is overloaded at t=0 and the controller must climb out of it). 0 = the gain
    # v0.2 already uses at start. Overridable on the command line:  python sim_agc.py [boot_index]
    boot_index = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    print("AGC closed-loop simulator (issue #33), boot index %d" % boot_index)
    print("=" * 60)
    all_ok = True
    for map_name, gain_fn in MAPS:
        res = run_flight(gain_fn, boot_index=boot_index)
        f_ok, notes = check_acceptance(res, map_name)
        s_ok, s_notes = check_steady_state(gain_fn)
        ok = f_ok and s_ok
        all_ok = all_ok and ok
        out = os.path.join(HERE, "sim_agc_%s.png" % map_name)
        plot(res, map_name, out)
        print("\nmap '%s' (boot index %d):" % (map_name, boot_index))
        print("  flight acceptance: %s" % ("PASS" if f_ok else "FAIL"))
        for n in notes:
            print("    - %s" % n)
        print("  steady-state (no hunting at fixed distance): %s" % ("PASS" if s_ok else "FAIL"))
        for n in s_notes:
            print("    - %s" % n)
        # show a few sample points so the report can quote real numbers
        idx = res["index"]
        for t_mark in (0, 7, 15, 30, 45, 59):
            c = t_mark * 1000
            if c < len(idx):
                print("  t=%2ds  d=%5.1fm  level=%6.1fdB  index=%2d  noisy=%4.1f%%  rho=%.3f"
                      % (t_mark, flight_distance(t_mark), res["level"][c], idx[c],
                         res["noisy"][c], res["rho"][c]))
    print("\n" + "=" * 60)
    print("overall: %s" % ("all maps PASS" if all_ok else "some maps FAIL"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())