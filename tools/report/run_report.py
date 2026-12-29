#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_report.py — read a tester's v0.3.1 analog log folder and print one Markdown page.

Standard library only. Never touches any device, never crashes on missing or cut
log files, and strips serial numbers and user/home folder paths before printing.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import re
import statistics
import sys
from typing import Optional

NOT_FOUND = "not found"

ALERT_RE = re.compile(
    r"(?:!!!|\bREFUSED\b|\bSTOP\b|\bNO\b|\bNOSTART\b|\bNOT\s+(?:OFF|STOCK|FULLY\s+RESTORED)\b)"
)

_STATUS_LINE_RE = re.compile(
    r"^\s*(?P<time>\d{2}:\d{2}:\d{2})\s+live\s+(?P<channel>[A-Z]\d+\s+\d+\s+MHz)\b"
)
_STATUS_LINES_S_RE = re.compile(r"\blines/s\s+([0-9]+(?:\.[0-9]+)?)")
_STATUS_COV_RE = re.compile(r"\bcoverage\s+([0-9]+(?:\.[0-9]+)?)\s*%")
_STATUS_FOREIGN_RE = re.compile(r"\bforeign\s+([0-9]+(?:\.[0-9]+)?)\s*%")

_VERSION_RE = re.compile(r"==\s*Shramko Analog FPV Link\s+(v?\S+)\s+start\b")
_CHANNEL_LIVE_RE = re.compile(r"==\s*LIVE on\s+([A-Z]\d+\s+\d+\s+MHz)\b")
_CHANNEL_TUNE_RE = re.compile(r"^\s*tune\s+([A-Z]\d+\s+\d+\s+MHz)\b")
_GAIN_LIVE_RE = re.compile(r"==\s*LIVE on\s+[^,]+,\s*RX gain\s+([^,]+),")
_PIECE_LIVE_RE = re.compile(r"^\s*piece\s+\d+:\s+(\d+)\s+live\s+s\b")
_PIECE_M7_RE = re.compile(r"\(M7\s+([0-9]+(?:\.[0-9]+)?)\s*%\)")
_END_RE = re.compile(r"^end:\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})")
_TIMELINE_TIME_RE = re.compile(r"^(\d{2}:\d{2}:\d{2})\b")
_TIMELINE_BU_RE = re.compile(r"\bbring-up\s+(\d+)\s+\(([^)]+)\)")
_ARM_CHECK_RE = re.compile(r"^arm check\s+(b\d+|after_scan):\s+(\w+)")
_ARM_LOTTERY_RE = re.compile(r"^arm\s+\w+\s+on bring-up\s+(\d+)\s+of max\s+(\d+)")
_RADIO_READY_RE = re.compile(r"^radio ready:\s*(.+)$")
_STOP_BU_RE = re.compile(r"^STOP:\s*(.+)$")

# Path and serial redaction patterns.
_HEADER_PATH_RE = re.compile(r"(start\s*->\s*)(.+?)(\s+\[DRY\])?$")
# A user folder with a space in its name: nothing marks where such a path ends, so hide the phrase up to its
# last separator, and then up to the next quote, bracket, comma, colon or drive letter. What a colon joins to it
# without a space goes too, as in the rules below, but not a second user folder: that one is a match of its own.
_NO_DRIVE = r"(?![A-Za-z]:[\\/])"
_USER_DIR = r"(?:[A-Za-z]:[\\/]+|/(?:mnt/)?[A-Za-z]/|[\\/])(?:Users|home)[\\/]+"
_IN_PATH = rf"(?:{_NO_DRIVE}[^\\/\t\r\n\"'`|:]|(?<=\w)'(?=\w))"
_SPACED_USER_PATH_RE = re.compile(
    rf"{_USER_DIR}(?={_IN_PATH}*\\? )(?:{_IN_PATH}*[\\/]+)*(?:(?![;,()]){_IN_PATH})*"
    rf"(?::(?:(?!{_USER_DIR})[^\s\"'`|;,()])+)?",
    re.IGNORECASE,
)
_WIN_DRIVE_PATH_RE = re.compile(r"[A-Za-z]:[\\/]+[^\s\"'`|;,()]+")
_MSYS_USER_PATH_RE = re.compile(
    r"/(?:mnt/)?[A-Za-z]/Users/[^/\s\"'`|;,()]+(?:/[^\s\"'`|;,()]*)*",
    re.IGNORECASE,
)
_UNIX_HOME_PATH_RE = re.compile(
    r"/(?:home|Users)/[^/\s\"'`|;,()]+(?:/[^\s\"'`|;,()]*)*"
)
_TILDE_PATH_RE = re.compile(r"~[^/\s\"'`|;,()]*(?:/[^\s\"'`|;,()]*)+")

# A number ends where a path begins: AB12CD:C:\Users\...
_ADB_S_RE = re.compile(rf"(\badb\s+-s\s+)((?:{_NO_DRIVE}(?!{_USER_DIR})\S)+)", re.IGNORECASE)
_ADB_DEVICES_RE = re.compile(r"^([A-Za-z0-9._:-]{6,})(\s+device\b)")
_SERIAL_KV_RE = re.compile(
    r"\b(ro\.(?:boot\.)?serialno|serial(?:[_\s-]*(?:no|num|number|id))?|s/n)"
    rf"(\s*[:=]\s*)([\"']?)(?:{_NO_DRIVE}[A-Za-z0-9._:-]){{4,}}\3",
    re.IGNORECASE,
)
_SERIAL_PHRASE_RE = re.compile(
    rf"\b((?:device|goggles|usb)\s+serial\s+)((?:{_NO_DRIVE}[A-Za-z0-9._:-]){{6,}})\b",
    re.IGNORECASE,
)
_MASKED_X_SERIAL_RE = re.compile(r"\bX{8,}\b")
_ALNUM_SERIAL_RE = re.compile(
    r"(?<![0-9A-Za-z_./:-])(?<!0x)(?<!0X)"
    r"(?=[A-Z0-9]{10,24}\b)(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]{10,24}\b"
)
_HEX_SERIAL_RE = re.compile(
    r"(?<![0-9A-Za-z_./:-])(?<!0x)(?<!0X)[0-9A-Fa-f]{12,32}\b"
)
_DIGIT_SERIAL_RE = re.compile(
    r"(?<![0-9A-Za-z_./:-])(?<!flags=)\d{10,24}\b"
)


def sanitize_text(text: str, folder: Optional[Path] = None) -> str:
    """Remove folder paths and serial-number-like tokens from log text."""
    out = _HEADER_PATH_RE.sub(r"\1<redacted-path>\3", text)

    if folder is not None:
        candidates = {
            str(folder),
            folder.as_posix(),
            str(folder).replace("/", "\\"),
        }
        try:
            resolved = folder.resolve()
            candidates.update(
                {
                    str(resolved),
                    resolved.as_posix(),
                    str(resolved).replace("/", "\\"),
                }
            )
        except OSError:
            pass
        for cand in sorted(
            (c for c in candidates if c and c not in (".", "..", "/")),
            key=len,
            reverse=True,
        ):
            out = out.replace(cand, "<redacted-path>")

    # Numbers named by a word go before the paths: a path rule can take the word and leave the number.
    # They run again after the paths, for a number that ends only where a hidden path begins.
    out = _ADB_S_RE.sub(r"\1<redacted-serial>", out)
    out = _SERIAL_KV_RE.sub(r"\1\2<redacted-serial>", out)
    out = _SERIAL_PHRASE_RE.sub(r"\1<redacted-serial>", out)

    out = _SPACED_USER_PATH_RE.sub("<redacted-path>", out)
    out = _WIN_DRIVE_PATH_RE.sub("<redacted-path>", out)
    out = _MSYS_USER_PATH_RE.sub("<redacted-path>", out)
    out = _UNIX_HOME_PATH_RE.sub("<redacted-path>", out)
    out = _TILDE_PATH_RE.sub("<redacted-path>", out)

    out = _ADB_S_RE.sub(r"\1<redacted-serial>", out)
    out = _ADB_DEVICES_RE.sub(r"<redacted-serial>\2", out)
    out = _SERIAL_KV_RE.sub(r"\1\2<redacted-serial>", out)
    out = _SERIAL_PHRASE_RE.sub(r"\1<redacted-serial>", out)
    out = _MASKED_X_SERIAL_RE.sub("<redacted-serial>", out)
    out = _ALNUM_SERIAL_RE.sub("<redacted-serial>", out)
    out = _HEX_SERIAL_RE.sub("<redacted-serial>", out)
    out = _DIGIT_SERIAL_RE.sub("<redacted-serial>", out)
    return out


def _read_lines(path: Path) -> tuple[bool, list[str]]:
    if not path.is_file():
        return False, []
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False, []
    return True, content.splitlines()


def _fmt_num(val: float, decimals: int = 1, keep_decimals: bool = False) -> str:
    if decimals == 0 or (not keep_decimals and float(val).is_integer()):
        return str(int(round(val)))
    return f"{val:.{decimals}f}"


def _fmt_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} s"
    mins, rem = divmod(seconds, 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours}h {mins}m {rem}s ({seconds} s)"
    return f"{mins}m {rem}s ({seconds} s)"


def _parse_hms(hms: str) -> Optional[int]:
    try:
        dt = datetime.strptime(hms, "%H:%M:%S")
    except ValueError:
        return None
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def _sample_lines(lines: list[str], limit: int) -> list[str]:
    if limit <= 0 or not lines:
        return []
    if len(lines) <= limit:
        return list(lines)
    if limit == 1:
        return [lines[0]]
    indices = sorted(
        {round(i * (len(lines) - 1) / (limit - 1)) for i in range(limit)}
    )
    return [lines[i] for i in indices]


def _table_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\r", "").replace("\n", " ")


def _extract_version(summary_lines: list[str]) -> str:
    for line in summary_lines:
        m = _VERSION_RE.search(line)
        if m:
            return m.group(1)
    return NOT_FOUND


def _extract_firmware(summary_lines: list[str]) -> str:
    for line in summary_lines:
        if line.startswith("firmware:"):
            return line.split(":", 1)[1].strip() or NOT_FOUND
    for line in summary_lines:
        if line.startswith("REFUSED:") and (
            "firmware" in line.lower() or "01.00.1400" in line
        ):
            return line.strip()
    for line in summary_lines:
        if line.startswith("Goggles Link:") and "firmware" in line.lower():
            return line.strip()
    return NOT_FOUND


def _extract_bringups(summary_lines: list[str], timeline_lines: list[str]) -> str:
    for line in summary_lines:
        m = _RADIO_READY_RE.match(line.strip())
        if m:
            detail = m.group(1).strip()
            count_m = re.search(r"after\s+(\d+)\s+bring-up", detail)
            count = count_m.group(1) if count_m else "?"
            return f"{count} ({detail})"

    for line in summary_lines:
        m = _STOP_BU_RE.match(line.strip())
        if m and ("bring-up" in line or "arm " in line):
            detail = m.group(1).strip()
            count_m = re.search(r"(?:after all|in)\s+(\d+)\s+(?:bring-up|tries)", detail)
            count = count_m.group(1) if count_m else "?"
            return f"{count} (STOP: {detail})"

    arm_checks = []
    max_bu = None
    has_refused = False
    for line in summary_lines:
        stripped = line.strip()
        if stripped.startswith("REFUSED:"):
            has_refused = True
        m_chk = _ARM_CHECK_RE.match(stripped)
        if m_chk and m_chk.group(1).startswith("b"):
            arm_checks.append(f"{m_chk.group(1)}={m_chk.group(2)}")
        m_lot = _ARM_LOTTERY_RE.match(stripped)
        if m_lot:
            max_bu = max(max_bu or 0, int(m_lot.group(1)))

    tl_start_bu = 0
    for line in timeline_lines:
        m_tl = _TIMELINE_BU_RE.search(line)
        if m_tl and not m_tl.group(2).startswith("exit"):
            tl_start_bu += 1

    count = max(len(arm_checks), max_bu or 0, tl_start_bu)
    if count > 0:
        reason = "stopped by REFUSED" if has_refused else "incomplete"
        if arm_checks:
            return f"{count} ({', '.join(arm_checks)}; {reason})"
        return f"{count} ({reason})"
    return NOT_FOUND


def _extract_channel(summary_lines: list[str], status_lines: list[str]) -> str:
    for line in summary_lines:
        m = _CHANNEL_LIVE_RE.search(line)
        if m:
            return m.group(1)
    for line in summary_lines:
        m = _CHANNEL_TUNE_RE.search(line)
        if m:
            return m.group(1)
    for line in status_lines:
        m = _STATUS_LINE_RE.match(line)
        if m:
            return m.group("channel")
    return NOT_FOUND


def _extract_gain(summary_lines: list[str]) -> str:
    for line in summary_lines:
        stripped = line.strip()
        if stripped.startswith("RX gain:"):
            val = stripped.split(":", 1)[1].strip()
            if " | set idx " in val:
                val = val.split(" | set idx ", 1)[0].strip()
            return val or NOT_FOUND
    for line in summary_lines:
        stripped = line.strip()
        if stripped.startswith("REFUSED:") and "RX gain" in stripped:
            return stripped
    for line in summary_lines:
        m = _GAIN_LIVE_RE.search(line)
        if m:
            return m.group(1).strip()
    return NOT_FOUND


def _extract_runtime(
    summary_lines: list[str],
    timeline_lines: list[str],
    parsed_status_count: int,
) -> str:
    parts: list[str] = []

    tl_times: list[str] = []
    for line in timeline_lines:
        m = _TIMELINE_TIME_RE.match(line.strip())
        if m:
            tl_times.append(m.group(1))

    if len(tl_times) >= 2:
        t0 = _parse_hms(tl_times[0])
        t1 = _parse_hms(tl_times[-1])
        if t0 is not None and t1 is not None:
            wall_s = t1 - t0
            if wall_s < 0:
                wall_s += 86400
            parts.append(f"{_fmt_duration(wall_s)} wall ({tl_times[0]} -> {tl_times[-1]})")
    elif len(tl_times) == 1:
        parts.append(f"started at {tl_times[0]} (wall duration {NOT_FOUND})")

    piece_live_s = 0
    has_piece_live = False
    for line in summary_lines:
        m = _PIECE_LIVE_RE.match(line)
        if m:
            has_piece_live = True
            piece_live_s += int(m.group(1))

    if parsed_status_count > 0:
        parts.append(f"{parsed_status_count} live s ({parsed_status_count} status lines)")
    elif has_piece_live:
        parts.append(f"{piece_live_s} live s (from summary pieces)")

    if not parts:
        for line in summary_lines:
            m = _END_RE.match(line.strip())
            if m:
                parts.append(f"ended {m.group(1)} (duration {NOT_FOUND})")
                break

    return ", ".join(parts) if parts else NOT_FOUND


def _extract_restored(summary_exists: bool, summary_lines: list[str]) -> str:
    if not summary_exists or not summary_lines:
        return NOT_FOUND
    for line in summary_lines:
        stripped = line.strip()
        if stripped.startswith("RESTORED:"):
            return f"Yes — {stripped}"
    for line in summary_lines:
        stripped = line.strip()
        if "NOT FULLY RESTORED" in stripped:
            return f"No — {stripped}"
    return f"No ({NOT_FOUND}: log ended or was cut before RESTORED)"


def generate_report(folder: Path, status_sample_limit: int = 10) -> str:
    """Parse log files in ``folder`` and return one sanitized Markdown page."""
    sum_ok, sum_raw = _read_lines(folder / "summary.txt")
    tl_ok, tl_raw = _read_lines(folder / "timeline.txt")
    st_ok, st_raw = _read_lines(folder / "status.txt")

    sum_lines = [sanitize_text(line, folder) for line in sum_raw]
    tl_lines = [sanitize_text(line, folder) for line in tl_raw]
    st_lines = [sanitize_text(line, folder) for line in st_raw]

    live_status_lines: list[str] = []
    lines_s_vals: list[float] = []
    cov_vals: list[float] = []
    foreign_vals: list[float] = []

    for line in st_lines:
        if " live " not in f" {line} ":
            continue
        m_ls = _STATUS_LINES_S_RE.search(line)
        m_cv = _STATUS_COV_RE.search(line)
        m_fg = _STATUS_FOREIGN_RE.search(line)
        if m_ls or m_cv or m_fg:
            live_status_lines.append(line)
        if m_ls:
            lines_s_vals.append(float(m_ls.group(1)))
        if m_cv:
            cov_vals.append(float(m_cv.group(1)))
        if m_fg:
            foreign_vals.append(float(m_fg.group(1)))

    version = _extract_version(sum_lines)
    firmware = _extract_firmware(sum_lines)
    bringups = _extract_bringups(sum_lines, tl_lines)
    channel = _extract_channel(sum_lines, st_lines)
    gain = _extract_gain(sum_lines)
    runtime = _extract_runtime(sum_lines, tl_lines, len(live_status_lines))
    restored = _extract_restored(sum_ok, sum_lines)

    if lines_s_vals:
        lines_s_str = (
            f"min {_fmt_num(min(lines_s_vals), 0)}, "
            f"median {_fmt_num(statistics.median(lines_s_vals), 0)}, "
            f"max {_fmt_num(max(lines_s_vals), 0)}"
        )
    else:
        lines_s_str = NOT_FOUND

    m7_vals = []
    for line in sum_lines:
        m_m7 = _PIECE_M7_RE.search(line)
        if m_m7:
            m7_vals.append(m_m7.group(1) + " %")

    if cov_vals:
        cov_str = (
            f"min {_fmt_num(min(cov_vals), 1, keep_decimals=True)} %, "
            f"median {_fmt_num(statistics.median(cov_vals), 1, keep_decimals=True)} %, "
            f"max {_fmt_num(max(cov_vals), 1, keep_decimals=True)} %"
        )
        if m7_vals:
            cov_str += f" (M7 {', '.join(m7_vals)})"
    else:
        cov_str = NOT_FOUND

    if foreign_vals:
        nz = sum(1 for v in foreign_vals if v > 0.0)
        if max(foreign_vals) == 0.0:
            foreign_str = (
                f"min 0.0 %, median 0.0 %, max 0.0 % (all {len(foreign_vals)} lines 0.0 %)"
            )
        else:
            foreign_str = (
                f"min {_fmt_num(min(foreign_vals), 1, keep_decimals=True)} %, "
                f"median {_fmt_num(statistics.median(foreign_vals), 1, keep_decimals=True)} %, "
                f"max {_fmt_num(max(foreign_vals), 1, keep_decimals=True)} % "
                f"(non-zero in {nz}/{len(foreign_vals)} lines)"
            )
    else:
        foreign_str = NOT_FOUND

    alerts: list[str] = []
    seen_alerts: set[tuple[str, str]] = set()
    for fname, file_lines in (
        ("summary.txt", sum_lines),
        ("timeline.txt", tl_lines),
        ("status.txt", st_lines),
    ):
        for line in file_lines:
            stripped = line.strip()
            if not stripped:
                continue
            if ALERT_RE.search(stripped):
                key = (fname, stripped)
                if key not in seen_alerts:
                    seen_alerts.add(key)
                    alerts.append(f"- `{fname}`: {stripped}")

    any_file_present = any(
        [sum_ok and bool(sum_lines), tl_ok and bool(tl_lines), st_ok and bool(st_lines)]
    )

    def _file_state(ok: bool, raw: list[str]) -> str:
        if not ok:
            return NOT_FOUND
        if not raw:
            return f"{NOT_FOUND} (empty file)"
        return f"found ({len(raw)} lines)"

    md: list[str] = [
        "# Analog FPV Run Report",
        "",
        "| Field | Result |",
        "|---|---|",
        f"| Version | {_table_cell(version)} |",
        f"| Firmware check | {_table_cell(firmware)} |",
        f"| Bring-ups | {_table_cell(bringups)} |",
        f"| Channel | {_table_cell(channel)} |",
        f"| RX gain | {_table_cell(gain)} |",
        f"| Run time | {_table_cell(runtime)} |",
        f"| lines/s | {_table_cell(lines_s_str)} |",
        f"| coverage | {_table_cell(cov_str)} |",
        f"| foreign | {_table_cell(foreign_str)} |",
        f"| RESTORED | {_table_cell(restored)} |",
        "",
        "## Alerts (`!!!`, `REFUSED`, `STOP`, `NO`)",
        "",
    ]

    if not any_file_present:
        md.append(NOT_FOUND)
    elif alerts:
        md.extend(alerts)
    else:
        md.append("None")

    md.extend(
        [
            "",
            "## Files",
            "",
            f"- `summary.txt`: {_file_state(sum_ok, sum_raw)}",
            f"- `timeline.txt`: {_file_state(tl_ok, tl_raw)}",
            f"- `status.txt`: {_file_state(st_ok, st_raw)}",
        ]
    )

    if status_sample_limit > 0:
        md.extend(["", "## Status lines (sample)", ""])
        sampled = _sample_lines(live_status_lines, status_sample_limit)
        if sampled:
            md.append("```text")
            md.extend(sampled)
            md.append("```")
        else:
            md.append(NOT_FOUND)

    md.append("")
    return sanitize_text("\n".join(md), folder)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read a tester's v0.3.1 analog log folder and print one Markdown report page."
    )
    parser.add_argument("folder", help="Path to the tester's log folder.")
    parser.add_argument(
        "--status-lines",
        type=int,
        default=10,
        help="Maximum number of sample status.txt lines to include (default: 10, 0 omits).",
    )
    args = parser.parse_args(argv)

    folder = Path(args.folder)
    if not folder.exists() or not folder.is_dir():
        print(f"error: folder {NOT_FOUND}", file=sys.stderr)
        return 2

    print(generate_report(folder, status_sample_limit=max(0, args.status_lines)), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
