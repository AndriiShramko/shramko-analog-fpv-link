# Analysis: Fast Pan Row Filling Behavior

**Issue:** #58 - Fast pans: keep the whole picture fresh, with the least delay  
**Reporter:** AndriiShramko  
**Task Level:** Light (research task)  
**Model Used:** poolside/laguna-xs-2.1

## Executive Summary

Analysis of live status data from the FPV transmission shows that approximately **18% of rows are occasionally missing**, manifesting as horizontal bands during fast pans. The data reveals three distinct patterns:

1. **Initialization drops** (~51% rows at stream start) - expected, not actionable
2. **Transient drops** (4-9 points) - possibly switch-related (see Observation 2)
3. **Problematic sustained drops** (up to 32% in one interval) - potential optimization targets

## Data Analysis

### Overall Statistics

| Metric | Value |
|--------|-------|
| Total observations | 83 |
| Average rows filled | 82.2% |
| Min rows filled | 51.4% |
| Max rows filled | 88.8% |

This matches the issue's stated observation of ~18% missing rows (100% - 82% ≈ 18%).

### Periods with Rows < 75%

| Time | Rows % | Coverage % | Listen % | Antenna | Notes |
|------|--------|------------|----------|---------|-------|
| 11:20:43 | 51.4% | 85.1% | 70.2% | A | Initial stream start, listen incomplete |
| 11:21:01 | 74.7% | 79.9% | 100.0% | A | -5.8% drop from previous second |
| 11:22:07 | 54.2% | 89.1% | 65.1% | A | -32.0% crash drop |

### Antenna Comparison

| Antenna | Count | Avg Rows | Min | Max |
|---------|-------|----------|-----|-----|
| A | 37 | 81.6% | 51.4% | 88.8% |
| B | 46 | 82.7% | 75.3% | 88.2% |

Both antennas show similar performance; antenna B has slightly better average coverage.

## Key Observations

### 1. The 32% Drop Event (11:22:07)

The most significant finding is the **-32% drop** from 86.2% to 54.2% rows in one second:

- **Cause investigation needed**: This aligns with the issue's mention of "radio capture stalls" (issue #46)
- **Coverage remained high** (89.1%) despite low row count
- **Listen dropped to 65.1%** in the same second
- Antenna A was in use; one event cannot tell whether the drop is antenna-specific

### 2. Antenna switches

Antennas A and B are similar: 81.6 % against 82.7 % average rows; rows under 80 % in 5 of 37 seconds on A and
9 of 46 on B. Across 26 antenna switches, seconds in which the antenna changed average 81.1 % rows against
83.3 %, and 7 of the 13 drops of more than 4 points fall on such seconds: a switch may cost about 2 points.
This needs more data.

### 3. Listen

Listen fell far below 100 % only twice: 70.2 % at 11:20:43 (stream start) and 65.1 % at 11:22:07 (the -32 point
drop). Three more seconds sit at 98.7-98.9 % with normal rows. All other drops of 4-9 points happen with listen at
99-100 %, so listen does not explain them (n = 2).

## Recommendations (Medium Task Path)

Based on this analysis, the following approach could yield improvements:

### Approach 1: Fill Missing Rows from Neighbors (#47)

**Scope:** When a field has missing rows, fill them from the same field's neighbouring rows.

**Implementation location:** `source/writer` (per issue description)

**Delay cost estimate:** ~0-3ms (only when gaps detected, no change when full)

**Verification:** Would require synthetic field tests with known missing rows.

### Approach 2: Motion-Adaptive Blending

**Scope:** When the picture moves (detected via pixel variance), blend the old band with neighboring rows.

**Delay cost estimate:** ~1-5ms CPU processing per field

**Verification:** Would require side-by-side video comparison during simulated pans.

### Approach 3: Radio Stall Mitigation (#46)

**Scope:** Reduce capture stall frequency to prevent the 32% crash events.

**Delay cost:** Variable, depends on mitigation strategy

**Verification:** Requires I/Q analysis of stall patterns.

## Verification Plan

Every number above comes from `docs/data/2026-12-11-bars-fix-live-status.txt` (83 one-second lines). To reproduce
the antenna, listen and switch counts:

```python
import re, sys
rows = []
for line in open(sys.argv[1], encoding="utf-8"):
    m = re.search(r"rows ([\d.]+) % \| listen ([\d.]+) %.*antenna (\w)", line)
    if m:
        rows.append((line[:8], float(m.group(1)), float(m.group(2)), m.group(3)))
for ant in "AB":
    r = [x[1] for x in rows if x[3] == ant]
    print(ant, len(r), "avg %.1f" % (sum(r) / len(r)), "rows<80:", sum(v < 80 for v in r))
print("listen<99:", [(t, l, rw) for t, rw, l, a in rows if l < 99])
print("antenna switches:", sum(rows[i][3] != rows[i - 1][3] for i in range(1, len(rows))))
```

Run it as `python -X utf8 verify.py docs/data/2026-12-11-bars-fix-live-status.txt`.

## Conclusion

The data shows missing rows in three patterns. The most actionable is the sustained drop during a radio stall
(11:22:07, with listen at 65.1 %, see #46). Antennas A and B perform alike; an antenna switch may cost about
2 points of rows, which needs more data to confirm.

A medium-level task should focus on implementing and testing one of the row-filling approaches (#47, motion-adaptive, or stall mitigation) against the recorded I/Q data.
