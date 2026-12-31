#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_sparrow2.py — copy Sparrow2 modem firmware images off DJI Goggles 3 for offline analysis.

Why this exists: the RX/tune logic we are looking for lives inside the Sparrow2 firmware, and the only way
to learn the command contract without guessing is to analyse those images offline. On Goggles 3 the whole
/vendor/modem_firmware/sparrow2 tree is mode -rw-r--r-- root root (world-readable), so a copy needs no
root and changes nothing on the device.

DEVICE-SIDE EFFECT: none. This tool issues `adb pull` and read-only `shell` verbs only. It never writes
to, remounts, flashes or reboots the device, and there is deliberately no code path that could. Local
writes go to --out.

Usage:
  python -X utf8 -I tools/fetch_sparrow2/fetch_sparrow2.py --dry-run
  python -X utf8 -I tools/fetch_sparrow2/fetch_sparrow2.py --serial <ADB_SERIAL> --out ../sparrow2-out
  python -X utf8 -I tools/fetch_sparrow2/fetch_sparrow2.py --serial <S> --targets cp.img,l1c.img
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

DEVICE_DIR = "/vendor/modem_firmware/sparrow2"

# What we want for the analog-reachability question, in priority order.
DEFAULT_TARGETS = ["cp.img", "l1c.img", "dsp.img", "ipc.bin", "bootarea.img", "ap.img", "rf_nvram.bin"]

# Device-side verbs this tool may run. All read; none change device state.
ALLOWED_FIRST_TOKENS = {"getprop", "ls", "sha256sum", "cat", "stat"}

# A target must be ONE plain file name: ASCII letters, digits, '.', '_' and '-',
# at least one character, never starting with '.' (issue #356). fullmatch, so a
# trailing newline, a path separator or any shell metacharacter is rejected.
TARGET_NAME_RE = re.compile(r"[A-Za-z0-9._-]+")

# The one redirection this tool appends itself (hash_cmd); _guard allows exactly
# this trailing suffix and nothing else containing '>' or any metacharacter.
_OWN_REDIRECT = " 2>/dev/null"

# Shell metacharacters that could smuggle a second command or a redirection into
# the line the goggles run (issue #356): ';', '&', '|', '<', '>', '$', a backtick
# or a line break ('\n' or '\r').
_GUARD_FORBIDDEN = ";&|<>$`\n\r"


def _is_target_name(name: str) -> bool:
    return bool(TARGET_NAME_RE.fullmatch(name)) and not name.startswith(".")


def _guard(shell_cmd: str) -> None:
    cmd = shell_cmd
    if cmd.endswith(_OWN_REDIRECT):
        cmd = cmd[: -len(_OWN_REDIRECT)]
    for ch in _GUARD_FORBIDDEN:
        if ch in cmd:
            raise SystemExit(f"refusing device command containing {ch!r}: {shell_cmd!r}")
    words = cmd.split()
    if not words or words[0] not in ALLOWED_FIRST_TOKENS:
        raise SystemExit(f"refusing non-read-only device command: {shell_cmd!r}")


def run_adb(adb: str, serial: str, argv_tail: list, timeout: int = 180) -> subprocess.CompletedProcess:
    argv = [adb, "-s", serial] + argv_tail
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit(f"adb timed out: {' '.join(argv)}")
    except FileNotFoundError:
        raise SystemExit(f"adb not found: {adb}")


def shell(adb: str, serial: str, cmd: str, timeout: int = 120) -> str:
    _guard(cmd)
    res = run_adb(adb, serial, ["shell", cmd], timeout=timeout)
    return (res.stdout or "") + (("\n[stderr]\n" + res.stderr) if res.stderr.strip() else "")


def device_model(adb: str, serial: str) -> str:
    """The model the goggles report. When getprop fails or answers nothing, say in
    one line that the goggles did not answer (issue #356) instead of passing the
    shell() '[stderr]' marker on as if it were a model name."""
    cmd = "getprop ro.product.device"
    _guard(cmd)
    res = run_adb(adb, serial, ["shell", cmd], timeout=120)
    out = (res.stdout or "").strip()
    if res.returncode != 0 or not out:
        why = (res.stderr or "").strip().splitlines()
        why = why[0][:200] if why else "no output"
        raise SystemExit(f"the goggles did not answer {cmd!r} (adb exited {res.returncode}: {why})")
    return out.splitlines()[0]


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hash_cmd(names: list) -> str:
    return "sha256sum " + " ".join(f"{DEVICE_DIR}/{n}" for n in names) + " 2>/dev/null"


def device_hashes(adb: str, serial: str, names: list) -> dict:
    out = {}
    for line in shell(adb, serial, hash_cmd(names)).splitlines():
        line = line.strip()
        if not line or ("sha256sum" in line.lower() and ":" not in line):
            continue
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            out[os.path.basename(parts[-1])] = parts[0]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Copy Sparrow2 firmware off Goggles 3 (no device writes).")
    ap.add_argument("--serial", help="adb serial of the Goggles 3.")
    ap.add_argument("--adb", default="adb", help="path to adb (default: adb on PATH).")
    ap.add_argument("--out", default="sparrow2-out", help="local output directory.")
    ap.add_argument("--targets", help=f"comma-separated file names (default: {','.join(DEFAULT_TARGETS)}).")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, touch nothing.")
    ap.add_argument("--force-model", action="store_true", help="run even if model is not e3t_zv902 (your own unit).")
    args = ap.parse_args()

    targets = [t.strip() for t in args.targets.split(",")] if args.targets else list(DEFAULT_TARGETS)
    for name in targets:
        # Before anything reaches the goggles (issue #356): one plain file name only,
        # so no target can escape --out or add a second command to the device line.
        if not _is_target_name(name):
            ap.error(
                f"--targets: {name!r} is not one file name "
                "(allowed: ASCII letters, digits, '.', '_', '-', not starting with '.')"
            )

    print(f"Copy plan from {DEVICE_DIR} (device-side reads only, no writes to the goggles):")
    for name in targets:
        print(f"  $ adb -s <serial> pull {DEVICE_DIR}/{name} <out>/{name}")
    print(f"  $ adb -s <serial> shell sha256sum {' '.join(f'{DEVICE_DIR}/{n}' for n in targets)}")
    if args.dry_run:
        print("\n--dry-run: plan validated, nothing was run.")
        return 0
    if not args.serial:
        raise SystemExit("a real run needs --serial (see `adb devices`).")

    adb = shutil.which(args.adb) or args.adb
    model = device_model(adb, args.serial)
    if model != "e3t_zv902" and not args.force_model:
        raise SystemExit(f"device model is {model!r}, not Goggles 3 (e3t_zv902). Refusing. Use --force-model for your own unit.")

    os.makedirs(args.out, exist_ok=True)
    dev_sha = device_hashes(adb, args.serial, targets)

    entries = []
    for name in targets:
        dest = os.path.join(args.out, name)
        res = run_adb(adb, args.serial, ["pull", f"{DEVICE_DIR}/{name}", dest])
        ok = res.returncode == 0 and os.path.isfile(dest)
        local = sha256_file(dest) if ok else ""
        entries.append({
            "name": name,
            "device_path": f"{DEVICE_DIR}/{name}",
            "size": os.path.getsize(dest) if ok else 0,
            "device_sha256": dev_sha.get(name, ""),
            "local_sha256": local,
            "match": bool(local) and local == dev_sha.get(name),
            "pull_ok": ok,
            "pull_stderr": (res.stderr or "").strip()[:300] if not ok else "",
        })
        status = "OK " if entries[-1]["match"] else ("PULLED" if ok else "FAILED")
        print(f"[{status}] {name} {entries[-1]['size']} bytes sha256={local[:16]}...")

    txt = os.path.join(args.out, "sha256sums.txt")
    with open(txt, "w", encoding="utf-8") as fh:
        for e in entries:
            if e["pull_ok"]:  # a file that was not copied gets no line (issue #356)
                fh.write(f"{e['local_sha256']}  {e['name']}\n")
    manifest = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": model,
        "device_dir": DEVICE_DIR,
        "files": entries,
    }
    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)

    print(f"\nsha256sum (local copies) written to {txt}")
    for e in entries:
        if e["pull_ok"]:  # same rule as the file above: only copied files are listed
            print(f"{e['local_sha256']}  {e['name']}")
    missing = [e["name"] for e in entries if not e["match"]]
    if missing:
        print(f"\nNOT verified against the device: {', '.join(missing)}")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
