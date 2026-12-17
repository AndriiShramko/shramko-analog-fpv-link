#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""real_table.py — markdown table of iq_stats.py JSON files (real recordings or synthetic files)."""
import json
import sys

COLS = [("rms_z", "%.0f"), ("peak", "%d"), ("rail_pm", "%.1f"), ("rho_raw", "%.3f"), ("irr_db", "%.1f"),
        ("phase_imb_deg", "%.1f"), ("clicks_pm", "%.1f"), ("decoder_lines", "%d"), ("tip", "%.3f"),
        ("blank", "%.3f"), ("sync_h", "%.3f"), ("white_lp", "%.3f"), ("white_lp_ire", "%.0f"), ("porch_noise", "%.3f")]


def main():
    print("| file | fs MS/s | lane | " + " | ".join(c for c, _ in COLS) + " |")
    print("|" + "---|" * (len(COLS) + 3))
    for p in sys.argv[1:]:
        r = json.load(open(p))
        name = r["file"].rsplit("/", 1)[-1]
        for li, m in enumerate(r["lanes"]):
            cells = [(f % m[c]) if c in m and m[c] is not None else "–" for c, f in COLS]
            print(f"| {name} | {r['fs'] / 1e6:.2f} | {li} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
