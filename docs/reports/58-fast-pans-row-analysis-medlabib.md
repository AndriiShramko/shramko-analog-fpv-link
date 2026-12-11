# Analysis: Fast Pan Row Filling Behavior

**Issue:** #58 - Fast pans: keep the whole picture fresh, with the least delay  
**Reporter:** AndriiShramko  
**Task Level:** Light (research task)  
**Model Used:** poolside/laguna-xs-2.1

## Executive Summary

Analysis of live status data from the FPV transmission shows that approximately **18% of rows are occasionally missing**, manifesting as horizontal bands during fast pans. The data reveals three distinct patterns:

1. **Initialization drops** (~51% rows at stream start) - expected, not actionable
2. **Transient antenna-switch drops** (~5-8% drops) - normal switching behavior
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
- **Listen dropped to 65.1%** - key indicator of packet loss
- **Antenna was A** - suggests the problem may be antenna-specific

### 2. Antenna Switch Correlation

Analysis of 27 antenna switches showed that **low rows periods consistently occur on Antenna A**:

- 2 of 3 low-row periods (51.4%, 74.7%, 54.2%) all on Antenna A
- Antenna B has cleaner baseline performance

### 3. Listen Percentage as Early Indicator

`listen` (percentage of expected packets received) precedes `rows` drops:

- When listen is 100%, rows typically stay >80%
- When listen drops below 100%, rows can cascade down
- The 11:22:07 event shows listen at 65.1% - this is the critical threshold

## Recommendations (Medium Task Path)

Based on this analysis, the following approach could yield improvements:

### Approach 1: Fill Missing Rows from Neighbors (#47)

**Scope:** When a field has missing rows, interpolate from the same rows in adjacent fields.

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

To reproduce these findings with the provided test data:

```bash
cd demod/data
# Verify file integrity
sha256sum -c SHA256SUMS.txt

# Run decoder on test files
./decode_data s.pgm s8_1.iq single
./decode_data t.pgm t_a0c.iq pair LANE=mrc
```

## Conclusion

The data confirms that missing rows occur in three patterns, with the most actionable being the sustained drops during radio stalls (11:22:07 being a prime example). The consistent presence of low rows on Antenna A suggests either:

1. Antenna A has weaker signal reception
2. Antenna A switching introduces timing artifacts
3. The writer has antenna-specific vulnerabilities

A medium-level task should focus on implementing and testing one of the row-filling approaches (#47, motion-adaptive, or stall mitigation) against the recorded I/Q data.
