#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""real_table.py — markdown table of iq_stats.py JSON files (real recordings or synthetic files)."""
import json
import sys

COLS = [("rms_z", "%.0f"), ("peak", "%d"), ("rail_pm", "%.1f"), ("rho_raw", "%.3f"), ("irr_db", "%.1f"),
        ("phase_imb_deg", "%.1f"), ("clicks_pm", "%.1f"), ("decoder_lines", "%d"), ("tip", "%.3f"),
        ("blank", "%.3f"), ("sync_h", "%.3f"), ("white_lp", "%.3f"), ("white_lp_ire", "%.0f"), ("porch_noise", "%.3f")]


def main():
    if len(sys.argv) == 1:
        sys.exit("Usage: real_table.py FILE.json [FILE.json ...]")
    records = []

    for p in sys.argv[1:]:
        try:
            with open(p, "rb") as f:
                r = json.loads(f.read())
        except OSError:
            sys.exit(f"Error: cannot read {p}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            sys.exit(f"Error: invalid JSON in {p}")
        if not (
            isinstance(r, dict)
            and isinstance(r.get("file"), str)
            and isinstance(r.get("fs"), (int, float))
            and isinstance(r.get("lanes"), list)
            and all(isinstance(lane, dict) for lane in r["lanes"])
        ):
            sys.exit(f"Error: invalid iq_stats data in {p}")
        for lane in r["lanes"]:
            for key, _ in COLS:
                value = lane.get(key)
                if value is not None and type(value) not in (int, float):
                    sys.exit(f"Error: invalid iq_stats data in {p}")

        records.append(r)


    print("| file | fs MS/s | lane | " + " | ".join(c for c, _ in COLS) + " |")
    print("|" + "---|" * (len(COLS) + 3))

    for r in records:
        name = r["file"].replace("\\", "/").rsplit("/", 1)[-1]
        for li, m in enumerate(r["lanes"]):
            cells = [(f % m[c]) if c in m and m[c] is not None else "–" for c, f in COLS]
            print(f"| {name} | {r['fs'] / 1e6:.2f} | {li} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
