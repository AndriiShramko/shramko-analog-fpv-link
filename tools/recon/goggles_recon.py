#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
goggles_recon.py — Phase 1, READ-ONLY diagnostic for DJI Goggles 3.

Purpose (see ../../docs/ROADMAP.md): answer, with evidence from a real device, the make-or-break
question for a software-only analog path — does Goggles 3 expose an authorized way to get the radio's
raw I/Q samples to the CPU? It does this by reading information only.

READ-ONLY, BY DESIGN:
  * It runs ONLY the fixed, read-only commands in READ_ONLY_PLAN below. Nothing else.
  * It never writes to the device: no partition writes, no remount, no firmware change, no /system,
    no bootloader, no modem write. There is deliberately no code path that could.
  * It does not modify, flash, or disassemble firmware. For the modem firmware directory it records a
    listing and file hashes only (to catalogue builds), never the contents.
  * Root is provided externally by Shramko Goggles Link (temporary, in-memory). This tool assumes a
    device that is already in that state and simply reads from it.

Usage:
  python -X utf8 -I tools/recon/goggles_recon.py --dry-run           # print the plan, run nothing
  python -X utf8 -I tools/recon/goggles_recon.py --serial e3t_zv902 --out /u/DJI-analog/recon-out
  python -X utf8 -I tools/recon/goggles_recon.py --serial <S> --adb /c/dev/_tools/platform-tools/adb.exe

The tool refuses to run against a device whose model is not Goggles 3 (e3t_zv902) unless you pass
--force-model (for researching another unit you own). Output is written locally for you to review
before sharing; strip any serials before attaching it to an issue.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

# Fixed, read-only plan. (key, human description, device shell command).
# Every command here only reads. Do not add a command that changes device state.
READ_ONLY_PLAN = [
    ("model",        "device model / firmware / build",         "getprop | grep -E 'ro.product|ro.build|ro.boot|verity' || getprop"),
    ("cpuinfo",      "CPU / SoC info",                           "cat /proc/cpuinfo"),
    ("iomem",        "physical memory map (RF/DSP regions)",     "cat /proc/iomem"),
    ("modules",      "loaded kernel modules",                    "cat /proc/modules"),
    ("dmesg",        "kernel log (radio/modem/dma mentions)",    "dmesg"),
    ("dev_nodes",    "device nodes (look for an I/Q / sdr node)","ls -la /dev"),
    ("sys_class",    "driver classes",                           "ls -la /sys/class"),
    ("modem_ls",     "modem firmware directory listing",         "ls -la /vendor/modem_firmware/sparrow2 2>/dev/null || ls -la /vendor/modem_firmware 2>/dev/null || echo 'not present'"),
    ("modem_hashes", "modem firmware file hashes (catalogue)",   "sha256sum /vendor/modem_firmware/sparrow2/* 2>/dev/null || echo 'none'"),
    ("usb_ifaces",   "USB interfaces exposed by the goggles",    "ls -la /sys/bus/usb/devices 2>/dev/null || echo 'none'"),
]

# Read-only verbs the plan is allowed to start a command with. A guard, not the source of truth.
ALLOWED_FIRST_TOKENS = {"getprop", "cat", "dmesg", "ls", "sha256sum", "echo"}

# How a line begins when adb itself failed: "error:" or its own file name (adb, adb.exe, adb-35.exe).
ADB_FAILURE = re.compile(r"error:|(?i:adb(?:[-_.][^\s:]*)?):")


def _guard(cmd: str) -> None:
    first = cmd.strip().split()[0]
    if first not in ALLOWED_FIRST_TOKENS:
        raise SystemExit(f"refusing non-read-only command: {cmd!r}")


def run_adb(adb: str, serial: str, shell_cmd: str, timeout: int = 60) -> str:
    _guard(shell_cmd)
    argv = [adb, "-s", serial, "shell", shell_cmd]
    try:
        res = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit("adb gave no answer in time; no report was written.")
    except OSError:
        # adb could not be started at all (not found, or not executable). The path is
        # often a personal folder (e.g. the person's name), so do not print it.
        raise SystemExit("adb could not be started; no report was written.")

    # adb's own failure lines (e.g. "error: device offline", "adb: error: device
    # unauthorized", on Windows "adb.exe: device offline") are fatal: the device did not
    # answer, so stop instead of writing a report that looks like a real result. A command
    # the device itself refuses (e.g. "dmesg: klogctl: Permission denied") does not begin
    # with these prefixes and is normal, so the run keeps going. adb writes these lines to
    # stderr, so stdout is not looked at: a kernel log may hold any words.
    for line in (res.stderr or "").splitlines():
        stripped = line.strip()
        if ADB_FAILURE.match(stripped):
            # adb may name the device by its serial number; people post this line.
            reason = stripped.replace(serial, "<serial>")
            raise SystemExit(f"{reason}; no report was written.")

    return (res.stdout or "") + (("\n[stderr]\n" + res.stderr) if res.stderr.strip() else "")


def detect_model(adb: str, serial: str) -> str:
    out = run_adb(adb, serial, "getprop ro.product.device")
    return out.strip().splitlines()[0] if out.strip() else ""


def _has_hint(blob: str, hint: str) -> bool:
    """True when hint occurs as a token, not embedded in a longer letter word.

    A hint may touch underscores, slashes or digits (so /dev/sdr_iq0 and /dev/ion
    count), but not adjacent letters (so 'unique' does not match 'iq' and
    'version' / 'action' do not match 'ion')."""
    return re.search(r"(?<![a-z])" + re.escape(hint) + r"(?![a-z])", blob) is not None


def summarize(collected: dict) -> dict:
    """Describe, read-only, whether anything that looks like a raw-I/Q capture path is visible.
    This is a heuristic hint for a human, not a conclusion."""
    blob = "\n".join(v for v in collected.values()).lower()
    iq_hints = [h for h in ("iq", "i/q", "sdr", "rawrf", "raw_rf", "cfile", "complexsample")
                if _has_hint(blob, h)]
    dma_hints = [h for h in ("ion", "dma", "sprd_dma", "cpdma") if _has_hint(blob, h)]
    found = iq_hints + dma_hints
    if found:
        note = ("Possible hint strings were seen in read-only output: " + ", ".join(found) +
                ". Check them by hand; a string match is a hint, not proof of an I/Q capture path. "
                "Firmware modification is allowed by the project rule, but only with an offline copy "
                "of the original, its SHA-256 and a written restore command taken first.")
    else:
        note = ("No I/Q hint strings were seen in read-only output. Per docs/FEASIBILITY.md this is the "
                "expected result; it does not by itself prove absence. Firmware modification is allowed by the project rule, but only with an offline copy of the original, its SHA-256 and a written restore command taken first.")
    return {
        "possible_iq_node_hints": iq_hints,
        "dma_mentions": dma_hints,
        "note": note,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only Goggles 3 recon (Phase 1).")
    ap.add_argument("--serial", help="adb serial of the (already temp-rooted) Goggles 3.")
    ap.add_argument("--adb", default="adb", help="path to adb (default: adb on PATH).")
    ap.add_argument("--out", default="recon-out", help="output directory (kept out of git).")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and exit; touch no device.")
    ap.add_argument("--force-model", action="store_true", help="run even if model is not e3t_zv902 (your own unit).")
    args = ap.parse_args()

    print("Read-only recon plan (no writes to the device):")
    for key, desc, cmd in READ_ONLY_PLAN:
        _guard(cmd)
        print(f"  - {key:12s} {desc}\n        $ adb shell {cmd}")

    if args.dry_run:
        print("\n--dry-run: plan validated as read-only, nothing was run.")
        return 0

    if not args.serial:
        raise SystemExit("a real run needs --serial (get it from `adb devices` after Shramko Goggles Link enabled root).")
    adb = shutil.which(args.adb) or args.adb

    # This run may stop half way. An older result in the same folder must not pass for its own.
    report_path = os.path.join(args.out, "recon-report.json")
    if os.path.exists(report_path):
        os.replace(report_path, os.path.join(args.out, "recon-report-old.json"))
        print("\nThe folder held an older report. It is now recon-report-old.json.")

    model = detect_model(adb, args.serial)
    if model != "e3t_zv902" and not args.force_model:
        raise SystemExit(f"device model is {model!r}, not Goggles 3 (e3t_zv902). Refusing. Use --force-model for your own unit.")

    os.makedirs(args.out, exist_ok=True)
    collected = {}
    for key, desc, cmd in READ_ONLY_PLAN:
        print(f"[read] {key} ...")
        out = run_adb(adb, args.serial, cmd)
        collected[key] = out
        with open(os.path.join(args.out, f"{key}.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"# {desc}\n# $ adb shell {cmd}\n\n{out}")

    report = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": model,
        "decision_point_1": summarize(collected),
    }
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"\nWrote read-only recon to {args.out}. Review and strip serials before sharing.")
    print(json.dumps(report["decision_point_1"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
