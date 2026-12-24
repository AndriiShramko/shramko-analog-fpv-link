#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
n3_inventory.py: issue #73, medium level. READ-ONLY inventory for DJI Goggles N3.

What it answers (issue #73, medium level):
  * Part A, host side: what the PC already sees of the goggles on USB (VID:PID, product strings,
    interface classes, whether an adb transport is listed), with SERIALS MASKED. It runs NO command
    on the goggles: on Linux it reads /sys/bus/usb/devices, on Windows it asks PowerShell's PnP
    module, on macOS it asks system_profiler, and on any OS it may list `adb devices -l`.
  * Part B, on-device inventory (model, firmware, the Sparrow2 radio chip's images and their SHA-256):
    the N3 has a known read-only shell path (adb root + adb shell; see docs/recon/opendji-internal-sdr.md
    and release/next/bringup/sparrow2_lk_dump.py). This tool is READ-ONLY and opens no shell itself:
    Part B is NEVER run here. It only PARSES RECORDED OUTPUTS (--fixture) and prints the plan, so the
    whole thing is testable without goggles. The live on-device run on a real N3 is the operator's
    explicit choice and is deferred to a tester who owns an N3 (noted in the PR for #73).
  * Part C: --dry-run and --fixture let everything be tested without goggles (tests/).

READ-ONLY, BY DESIGN:
  * The only external commands are the fixed host-side ones in HOST_COMMANDS plus `adb devices -l`;
    _host_guard() refuses anything else. There is no code path that runs `adb shell`, pushes a file,
    reboots, or writes to a device. Output goes only to the local --out folder.
  * Only devices with DJI's USB vendor ID (2ca3) are read; other USB devices are skipped unread.
  * Identity gate: the USB name `e3t` is a host platform shared by several DJI goggles, not a model.
    The N3's verified model code is ZV300 (OpenDJI README, self-reported; this repo's bring-up reads
    the unit as `e3t_zv300`, release/next/bringup/sparrow2_lk_dump.py SUPPORTED_PRODUCTS), and a stock
    N3 reports its USB product as `e3t_zv300`, which carries the code - so, unlike the Integra, the N3
    CAN be positively identified from its USB strings. The tool still refuses a device whose strings
    name another model (Goggles 2 / 3 / Integra), refuses a BootROM-mode device, and never picks the
    first of several DJI devices: with more than one it needs --select <location>.

Usage:
  python -X utf8 -I tools/recon/n3_inventory.py --dry-run
  python -X utf8 -I tools/recon/n3_inventory.py --fixture tests/fixtures/n3_inventory/synthetic --out recon-out/n3-dry
  python -X utf8 -I tools/recon/n3_inventory.py --menu-model "DJI Goggles N3" --menu-firmware "01.00.0900"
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

TOOL_VERSION = "0.1.0"
ISSUE = "https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73"

DJI_VID = "2ca3"
DJI_PIDS = {
    "0020": "normal mode; this PID is shared by several DJI goggles and does not name the model",
    "0040": "BootROM / recovery mode (OpenDJI naming)",
}
# Verified N3 model code. ZV300 per the OpenDJI README (self-reported) and this repo's own bring-up:
# release/next/bringup/sparrow2_lk_dump.py SUPPORTED_PRODUCTS = ("e3t_zv300", "e3t_zv902") and
# s2_ap_bringup.py labels e3t_zv300 as "Goggles N3 (e3t_zv300, fw 01.00.0900)". A stock N3 reports its
# USB product as `e3t_zv300`, which carries the code, so this code matches when a string carries it.
N3_CODES: dict[str, str] = {"zv300": "DJI Goggles N3"}
# Model codes that are NOT an N3 (OpenDJI README, self-reported; see docs/recon/opendji-internal-sdr.md).
NON_N3_CODES = {"zv900": "DJI Goggles 2", "zv902": "DJI Goggles 3", "zv901": "DJI Goggles Integra"}
# Host platform names shared across models: seeing one proves nothing about the model.
SHARED_PLATFORM_NAMES = ("e3t",)

# The N3 does have a read-only shell path (adb root + adb shell, OpenDJI), but this tool is read-only
# and opens no shell; Part B only parses recorded outputs. Kept as NO_SHELL_MESSAGE so the shape of the
# tool matches integra_recon.py; the wording records the N3-specific fact.
NO_SHELL_MESSAGE = (
    "Part B (on-device inventory) not run by this tool: the N3 has a known read-only shell path "
    "(adb root + adb shell, see docs/recon/opendji-internal-sdr.md), but this tool opens no shell and "
    "attempts no exploit; Part B only parses recorded outputs (--fixture). The live on-device run on a "
    "real N3 is deferred to a tester who owns one (see the PR for #73)."
)

LINUX_SYSFS_ROOT = "/sys/bus/usb/devices"

# Read-only PowerShell: lists present PnP entries with a DJI vendor ID and a few of their properties.
WINDOWS_PS = (
    "$ErrorActionPreference='SilentlyContinue';"
    "$k='DEVPKEY_Device_LocationInfo','DEVPKEY_Device_BusReportedDeviceDesc','DEVPKEY_Device_CompatibleIds',"
    "'DEVPKEY_Device_ContainerId','DEVPKEY_Device_Service';"
    "$r=@(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\\VID_2CA3*' } | ForEach-Object {"
    " $p=@{}; Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName $k | ForEach-Object { $p[$_.KeyName]=$_.Data };"
    " [pscustomobject]@{InstanceId=$_.InstanceId;FriendlyName=$_.FriendlyName;Class=$_.Class;"
    "Manufacturer=$_.Manufacturer;Status=[string]$_.Status;LocationInfo=$p['DEVPKEY_Device_LocationInfo'];"
    "BusReportedDeviceDesc=$p['DEVPKEY_Device_BusReportedDeviceDesc'];CompatibleIds=@($p['DEVPKEY_Device_CompatibleIds']);"
    "ContainerId=[string]$p['DEVPKEY_Device_ContainerId'];Service=$p['DEVPKEY_Device_Service']} });"
    "ConvertTo-Json -InputObject $r -Depth 3"
)

# The fixed host-side commands (program basename -> exact argument list). Nothing else is ever run.
HOST_COMMANDS = {
    "windows": ("powershell", ["-NoProfile", "-NonInteractive", "-Command", WINDOWS_PS]),
    "macos": ("system_profiler", ["SPUSBDataType", "-json"]),
    "adb": ("adb", ["devices", "-l"]),
}

# Part B plan: what WOULD be read on the goggles if a read-only shell were opened. Never executed here;
# it is shown to the operator and parsed only from recorded outputs (--fixture). The N3 radio is the
# Sparrow2 SDR, whose stock images live in /vendor/modem_firmware/sparrow2 (release/next/bringup/
# sparrow2_lk_dump.py --bootarea default). NOTE: the radio_sha256 entry uses shell globbing (`*`) only
# to show the operator which files it means. A real Part B must stay no-shell (on_device_guard forbids
# shell metacharacters) and expand those paths itself, e.g. list the directory first and hash each file,
# rather than relying on a shell to expand the glob.
ON_DEVICE_PLAN = [
    ("props", "model / firmware / build properties", "getprop"),
    ("dt_model", "device-tree model and compatible strings", "cat /proc/device-tree/model /proc/device-tree/compatible"),
    ("cpuinfo", "CPU / SoC", "cat /proc/cpuinfo"),
    ("radio_ls", "Sparrow2 radio firmware directory listing", "ls -laR /vendor/modem_firmware/sparrow2"),
    ("radio_sha256", "Sparrow2 radio firmware file hashes (catalogue only; paths shown with a glob, see note above)",
     "sha256sum /vendor/modem_firmware/sparrow2/*"),
]
ON_DEVICE_ALLOWED = {"getprop", "cat", "ls", "sha256sum"}
SHELL_METACHARS = set(";|&<>`$\\\n")

# USB interface (class, subclass, protocol) -> kind. None matches anything.
IFACE_SIGNATURES = [
    (("ff", "42", "01"), "adb"),
    (("ff", "42", "03"), "fastboot"),
    (("e0", "01", "03"), "rndis"),
    (("ef", "04", "01"), "rndis"),
    (("02", "02", None), "cdc-acm (virtual serial)"),
    (("0a", None, None), "cdc-data"),
    (("08", None, None), "mass-storage"),
    (("0e", None, None), "video (uvc)"),
    (("01", None, None), "audio"),
    (("03", None, None), "hid"),
    (("ff", None, None), "vendor-specific"),
]

# A run of 10+ letters/digits inside a name string: possibly a unit id (see Masker.add_embedded).
UNIT_ID_RE = re.compile(r"(?<![0-9A-Za-z])[0-9A-Za-z]{10,}(?![0-9A-Za-z])")

# getprop keys whose values identify one unit and must be masked.
SERIAL_PROP_RE = re.compile(r"serial|(^|\.)sn$|uuid|\.mac|_mac|macaddr|bt\.addr|wifi\.addr|imei", re.I)


# --------------------------------------------------------------------------------------------- guards
def on_device_guard(cmd: str) -> None:
    """Part B commands: one read-only verb, no shell metacharacters (no redirect, pipe, chaining)."""
    if any(c in SHELL_METACHARS for c in cmd):
        raise SystemExit(f"refusing on-device command with shell metacharacters: {cmd!r}")
    if cmd.split()[0] not in ON_DEVICE_ALLOWED:
        raise SystemExit(f"refusing non-read-only on-device command: {cmd!r}")


def _host_guard(argv: list[str]) -> None:
    base = re.split(r"[\\/]", argv[0])[-1].lower()
    if base.endswith(".exe"):
        base = base[:-4]
    for prog, args in HOST_COMMANDS.values():
        if base == prog and list(argv[1:]) == args:
            return
    raise SystemExit(f"refusing host command outside the fixed read-only list: {argv!r}")


def run_host(argv: list[str], timeout: int = 60) -> str:
    _host_guard(argv)
    try:
        res = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"[warn] {os.path.basename(argv[0])}: {exc}")
        return ""
    return res.stdout or ""


# --------------------------------------------------------------------------------------------- masking
class Masker:
    """Replaces every registered identifier (USB serial, adb serial, container id) everywhere."""

    def __init__(self) -> None:
        self._map: dict[str, str] = {}

    def add(self, raw: str | None, kind: str = "serial") -> None:
        raw = (raw or "").strip()
        if len(raw) >= 4 and raw not in self._map:
            self._map[raw] = f"<{kind} masked, {len(raw)} chars>"

    def text(self, s: str) -> str:
        for raw in sorted(self._map, key=len, reverse=True):
            s = s.replace(raw, self._map[raw])
        return s

    def add_embedded(self, text: str | None) -> None:
        """Unit ids hidden inside name strings (a real N3 reports its USB product as 'e3t_zv300' or
        'e3t-<unit id>'): any run of 10+ letters/digits that mixes both is treated as an identifier
        and masked. The model code itself (e.g. 'zv300') is shorter than 10 chars, so it survives."""
        for tok in UNIT_ID_RE.findall(text or ""):
            if re.search(r"\d", tok) and re.search(r"[A-Za-z]", tok):
                self.add(tok, "unit-id")

    def obj(self, o):
        if isinstance(o, str):
            return self.text(o)
        if isinstance(o, list):
            return [self.obj(x) for x in o]
        if isinstance(o, dict):
            return {k: self.obj(v) for k, v in o.items()}
        return o


# --------------------------------------------------------------------------------------------- Part A
def iface_kind(cls: str, sub: str, proto: str) -> str:
    got = tuple((x or "").lower().zfill(2)[-2:] for x in (cls, sub, proto))
    for sig, kind in IFACE_SIGNATURES:
        if all(s is None or s == g for s, g in zip(sig, got)):
            return kind
    return "other"


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


class SysfsDir:
    """The live /sys/bus/usb/devices tree."""

    def __init__(self, root: str = LINUX_SYSFS_ROOT) -> None:
        self.root = root

    def names(self) -> list[str]:
        return sorted(os.listdir(self.root))

    def attr(self, name: str, attr: str) -> str:
        return _read(os.path.join(self.root, name, attr))

    def driver(self, name: str) -> str:
        drv = os.path.join(self.root, name, "driver")
        return os.path.basename(os.readlink(drv)) if os.path.islink(drv) else ""


class SysfsRecord:
    """A recorded tree, {entry: {attribute: value}} (fixtures: entry names hold ':', which Windows forbids)."""

    def __init__(self, tree: dict) -> None:
        self.tree = tree

    def names(self) -> list[str]:
        return sorted(self.tree)

    def attr(self, name: str, attr: str) -> str:
        return str(self.tree.get(name, {}).get(attr, "")).strip()

    def driver(self, name: str) -> str:
        return self.attr(name, "driver")


def linux_sysfs_devices(src) -> list[dict]:
    """DJI devices from a sysfs source. For non-DJI devices only idVendor is read."""
    try:
        names = src.names()
    except OSError as exc:
        print(f"[warn] cannot list the USB devices: {exc}")
        return []
    devices = []
    for name in names:
        if ":" in name or src.attr(name, "idVendor").lower() != DJI_VID:
            continue
        dev = {
            "source": "linux-sysfs", "location": name, "vid": DJI_VID,
            "pid": src.attr(name, "idProduct").lower(),
            "manufacturer": src.attr(name, "manufacturer"),
            "product": src.attr(name, "product"),
            "serial": src.attr(name, "serial"),
            "bcd_device": src.attr(name, "bcdDevice"),
            "speed_mbps": src.attr(name, "speed"),
            "interfaces": [],
        }
        for iname in names:
            if not iname.startswith(name + ":"):
                continue
            cls, sub, proto = (src.attr(iname, f) for f in
                               ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol"))
            dev["interfaces"].append({
                "number": src.attr(iname, "bInterfaceNumber"),
                "class": cls, "subclass": sub, "protocol": proto,
                "kind": iface_kind(cls, sub, proto),
                "name": src.attr(iname, "interface"),
                "driver": src.driver(iname),
            })
        devices.append(dev)
    return devices


_WIN_ID = re.compile(r"^USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})(?:&MI_([0-9A-F]{2}))?\\(.+)$", re.I)
_WIN_CLASS = re.compile(r"Class_([0-9A-F]{2})&SubClass_([0-9A-F]{2})&Prot_([0-9A-F]{2})", re.I)


def windows_pnp_devices(json_text: str, masker: Masker) -> list[dict]:
    """DJI devices from the WINDOWS_PS JSON. Interfaces (MI_xx) are grouped under their parent."""
    data = json.loads(json_text) if json_text.strip() else []
    if isinstance(data, dict):
        data = [data]
    parents, ifaces = [], []
    for e in data or []:
        m = _WIN_ID.match(e.get("InstanceId") or "")
        if not m or m.group(1).lower() != DJI_VID:
            continue
        masker.add(e.get("ContainerId"), "container-id")
        (ifaces if m.group(3) else parents).append((m, e))
    devices = []
    for m, e in parents:
        tail = m.group(4)
        serial = "" if "&" in tail else tail          # "&" = id made up by Windows, not a USB serial
        masker.add(serial)
        dev = {
            "source": "windows-pnp", "location": e.get("LocationInfo") or "", "vid": DJI_VID,
            "pid": m.group(2).lower(), "manufacturer": e.get("Manufacturer") or "",
            "product": e.get("BusReportedDeviceDesc") or "", "friendly_name": e.get("FriendlyName") or "",
            "serial": serial, "status": e.get("Status") or "", "interfaces": [],
        }
        for im, ie in ifaces:
            same_box = (ie.get("ContainerId") and ie.get("ContainerId") == e.get("ContainerId")) or (
                not ie.get("ContainerId") and im.group(2) == m.group(2) and len(parents) == 1)
            if not same_box:
                continue
            cm = next((c for c in (_WIN_CLASS.search(x) for x in ie.get("CompatibleIds") or []) if c), None)
            cls, sub, proto = cm.groups() if cm else ("", "", "")
            dev["interfaces"].append({
                "number": im.group(3), "class": cls.lower(), "subclass": sub.lower(), "protocol": proto.lower(),
                "kind": iface_kind(cls, sub, proto) if cm else "unknown",
                "name": ie.get("BusReportedDeviceDesc") or ie.get("FriendlyName") or "",
                "driver": ie.get("Service") or "",
            })
        devices.append(dev)
    return devices


def macos_devices(json_text: str) -> list[dict]:
    """DJI devices from `system_profiler SPUSBDataType -json` (best effort; not tested on a Mac)."""
    data = json.loads(json_text) if json_text.strip() else {}
    out: list[dict] = []

    def walk(items):
        for it in items or []:
            vid = re.search(r"0x([0-9a-f]{4})", str(it.get("vendor_id", "")), re.I)
            pid = re.search(r"0x([0-9a-f]{4})", str(it.get("product_id", "")), re.I)
            if vid and vid.group(1).lower() == DJI_VID:
                out.append({
                    "source": "macos-system_profiler", "location": str(it.get("location_id", "")),
                    "vid": DJI_VID, "pid": pid.group(1).lower() if pid else "",
                    "manufacturer": str(it.get("manufacturer", "")), "product": str(it.get("_name", "")),
                    "serial": str(it.get("serial_num", "")), "bcd_device": str(it.get("bcd_device", "")),
                    "interfaces": [],
                })
            walk(it.get("_items"))

    for bus in data.get("SPUSBDataType", []):
        walk(bus.get("_items"))
    return out


def parse_adb_devices(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("List of devices", "*", "adb ")):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        row = {"serial": parts[0], "state": parts[1]}
        for p in parts[2:]:
            if ":" in p:
                k, v = p.split(":", 1)
                row[k] = v
        rows.append(row)
    return rows


def attach_adb(devices: list[dict], rows: list[dict] | None) -> int:
    """Link each adb row to a DJI device by serial or Linux USB path. Returns how many rows are not DJI."""
    if rows is None:
        for dev in devices:
            dev["adb"] = {"listed": None, "note": "adb not run (not found or --no-adb)"}
        return 0
    used = set()
    for dev in devices:
        dev["adb"] = {"listed": False}
        for n, r in enumerate(rows):
            if (dev["serial"] and r["serial"] == dev["serial"]) or (r.get("usb") and r["usb"] == dev["location"]):
                dev["adb"] = {"listed": True, **{k: v for k, v in r.items() if k != "serial"}}
                used.add(n)
    return len(rows) - len(used)


def identify(dev: dict, menu_model: str | None) -> dict:
    """Positively 'n3' when a string carries the verified code; never from the shared `e3t` platform
    alone; refuses what names another model."""
    adb = dev.get("adb") or {}
    blob = " ".join(str(x) for x in (dev.get("product"), dev.get("manufacturer"), dev.get("friendly_name"),
                                     adb.get("product"), adb.get("model"), adb.get("device")) if x).lower()
    notes = []
    if dev.get("pid") == "0040":
        return {"verdict": "bootrom-mode", "evidence": f"PID 0040: {DJI_PIDS['0040']}",
                "notes": ["Do not use the unit in this mode. Switch it off and on by hand; this tool does not."]}
    for code, name in NON_N3_CODES.items():
        if code in blob:
            return {"verdict": "not-n3", "model_hint": name, "evidence": f"'{code}' in USB/adb strings"}
    for code, name in N3_CODES.items():
        if code in blob:
            return {"verdict": "n3", "evidence": f"verified code '{code}' in USB/adb strings"}
    if any(p in blob for p in SHARED_PLATFORM_NAMES):
        notes.append("'e3t' seen: a host platform name shared by several DJI goggles, not a model.")
    if menu_model:
        if "n3" not in menu_model.lower():
            return {"verdict": "not-n3", "model_hint": menu_model, "evidence": "model read from the goggles' menu"}
        notes.append("Model 'N3' as read by the operator from the goggles' own menu; USB strings do not confirm it.")
        return {"verdict": "n3-per-operator", "notes": notes}
    notes.append("USB strings alone do not prove the model. Read model and firmware from the goggles' own menu "
                 "and pass them as --menu-model / --menu-firmware.")
    return {"verdict": "unverified", "notes": notes}


# --------------------------------------------------------------------------------------------- Part B
_PROP = re.compile(r"^\[([^\]]+)\]:\s*\[(.*)\]\s*$")
_SHA = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")


def parse_on_device(dirpath: str, masker: Masker) -> dict:
    """Parse RECORDED Part B outputs (<key>.txt per ON_DEVICE_PLAN entry). Runs nothing."""
    outs = {key: _read(os.path.join(dirpath, f"{key}.txt")) for key, _, _ in ON_DEVICE_PLAN}
    props = {}
    for line in outs["props"].splitlines():
        m = _PROP.match(line.strip())
        if m:
            props[m.group(1)] = m.group(2)
    for k, v in props.items():
        if SERIAL_PROP_RE.search(k):
            masker.add(v)
    images = [{"path": m.group(2), "sha256": m.group(1).lower()}
              for m in (_SHA.match(x.strip()) for x in outs["radio_sha256"].splitlines()) if m]
    dt = outs["dt_model"].replace("\x00", " ")
    return {
        "status": "parsed-recorded-outputs",
        "model_props": {k: v for k, v in props.items()
                        if k.startswith(("ro.product.", "ro.hardware", "ro.boot.hardware"))},
        "firmware_props": {k: v for k, v in props.items() if k.startswith("ro.build.")},
        "device_tree": "\n".join(x for x in dt.splitlines() if not x.startswith("#")).strip(),
        "radio_images": images,
        "files_present": sorted(k for k, v in outs.items() if v),
    }


# --------------------------------------------------------------------------------------------- report
def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def host_os(choice: str) -> str:
    if choice != "auto":
        return choice
    if sys.platform.startswith("win"):
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


def print_plan(os_name: str) -> None:
    print("Part A - host-side USB enumeration (runs no command on the goggles):")
    print(f"  linux  : read {LINUX_SYSFS_ROOT}/* (DJI vendor id {DJI_VID} only)")
    for key in ("windows", "macos", "adb"):
        prog, args = HOST_COMMANDS[key]
        _host_guard([prog] + args)
        shown = "<fixed read-only Get-PnpDevice query, see WINDOWS_PS>" if key == "windows" else " ".join(args)
        print(f"  {key:7s}: {prog} {shown}")
    print(f"  this host: {os_name}")
    print("Part B - on-device inventory plan (validated read-only, NEVER run by this tool):")
    for key, desc, cmd in ON_DEVICE_PLAN:
        on_device_guard(cmd)
        print(f"  - {key:12s} {desc}\n        $ {cmd}")
    print(f"  {NO_SHELL_MESSAGE}")


def write_outputs(out: str, report: dict) -> list[str]:
    os.makedirs(out, exist_ok=True)
    rp = os.path.join(out, "n3-inventory-report.json")
    with open(rp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    sums = os.path.join(out, "SHA256SUMS.txt")
    me = os.path.abspath(__file__)
    with open(sums, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"{sha256_file(me)}  tools/recon/n3_inventory.py\n")
        fh.write(f"{sha256_file(rp)}  n3-inventory-report.json\n")
    return [rp, sums]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only DJI Goggles N3 inventory (issue #73, medium).")
    ap.add_argument("--dry-run", action="store_true", help="print and validate the plan; read and run nothing.")
    ap.add_argument("--fixture", help="parse a recorded fixture folder of recorded outputs, not this host (see tests/fixtures).")
    ap.add_argument("--host-os", default="auto", choices=["auto", "linux", "windows", "macos"])
    ap.add_argument("--select", help="location of the DJI device to report (needed when several are plugged in).")
    ap.add_argument("--adb", default="adb", help="path to adb, used only for `adb devices -l`.")
    ap.add_argument("--no-adb", action="store_true", help="do not run `adb devices -l`.")
    ap.add_argument("--menu-model", help="model name as shown in the goggles' own menu (issue step 1).")
    ap.add_argument("--menu-firmware", help="firmware version exactly as shown in the goggles' own menu.")
    ap.add_argument("--out", default=os.path.join("recon-out", "n3"), help="output folder (keep out of git).")
    ap.add_argument("--force-model", action="store_true",
                    help="report a device that is not identified as N3 (never overrides the BootROM-mode refusal).")
    args = ap.parse_args(argv)

    os_name = host_os(args.host_os if args.host_os != "auto" or not args.fixture else "linux")
    print_plan(os_name)
    if args.dry_run:
        print("\n--dry-run: plan validated as read-only; nothing was read or run.")
        return 0

    masker = Masker()
    fx = args.fixture
    if os_name == "linux":
        src = SysfsRecord(json.loads(_read(os.path.join(fx, "linux-sysfs.json")) or "{}")) if fx \
            else SysfsDir(LINUX_SYSFS_ROOT)
        devices = linux_sysfs_devices(src)
    elif os_name == "windows":
        raw = _read(os.path.join(fx, "windows-pnp.json")) if fx else run_host(
            [HOST_COMMANDS["windows"][0]] + HOST_COMMANDS["windows"][1])
        devices = windows_pnp_devices(raw, masker)
    else:
        raw = _read(os.path.join(fx, "macos-spusb.json")) if fx else run_host(
            [HOST_COMMANDS["macos"][0]] + HOST_COMMANDS["macos"][1])
        devices = macos_devices(raw)

    rows = None
    if fx:
        p = os.path.join(fx, "adb-devices.txt")
        rows = parse_adb_devices(_read(p)) if os.path.exists(p) else None
    elif not args.no_adb and shutil.which(args.adb):
        rows = parse_adb_devices(run_host([shutil.which(args.adb), "devices", "-l"]))
    for dev in devices:
        masker.add(dev.get("serial"))
        for key in ("product", "manufacturer", "friendly_name"):
            masker.add_embedded(dev.get(key))
        for i in dev.get("interfaces", []):
            masker.add_embedded(i.get("name"))
    for r in rows or []:
        masker.add(r["serial"])
        for key in ("product", "model", "device"):
            masker.add_embedded(r.get(key))
    other_adb = attach_adb(devices, rows)

    print()
    if not devices:
        print(f"No DJI USB device (vendor id {DJI_VID}) seen. Plug the goggles in, switch them on, retry.")
        return 3
    if args.select:
        devices_sel = [d for d in devices if d["location"] == args.select]
        if not devices_sel:
            print(f"No DJI device at location {args.select!r}.")
    else:
        devices_sel = devices if len(devices) == 1 else []
    if len(devices_sel) != 1:
        print("Several DJI devices or none selected; this tool never picks one for you. Seen (serials masked):")
        for d in devices:
            print(f"  --select {d['location']!r}: {d['vid']}:{d['pid']} {masker.text(d.get('product') or '')!r}")
        return 2
    dev = devices_sel[0]

    ident = identify(dev, args.menu_model)
    print(f"Selected {dev['vid']}:{dev['pid']} at {dev['location']!r}: identity {ident['verdict']}")
    if ident["verdict"] == "bootrom-mode":
        # BootROM / recovery mode is always refused: --force-model is for another MODEL you own,
        # never for a device in recovery mode, and does not override this.
        print(f"Refusing: bootrom-mode ({ident.get('evidence', '')}). "
              "Switch the unit off and on by hand to leave this mode; --force-model does not override it.")
        for n in ident.get("notes", []):
            print(f"  {n}")
        return 2
    if ident["verdict"] == "not-n3" and not args.force_model:
        print(f"Refusing: {ident.get('model_hint') or ident['verdict']} ({ident.get('evidence', '')}). "
              "Use --force-model only for another unit you own.")
        for n in ident.get("notes", []):
            print(f"  {n}")
        return 2

    part_b = {"status": "not-run", "reason": NO_SHELL_MESSAGE}
    if fx and os.path.isdir(os.path.join(fx, "on-device")):
        part_b = parse_on_device(os.path.join(fx, "on-device"), masker)
        b_ident = identify({"product": " ".join(part_b["model_props"].values())}, None)
        if b_ident["verdict"] == "unverified":
            b_ident["notes"] = ["Recorded on-device props name no known model code (N3 is zv300); "
                                "compare these properties with the model shown in the goggles' menu."]
        part_b["identity"] = b_ident
        if b_ident["verdict"] == "not-n3" and not args.force_model:
            print(f"Refusing: recorded on-device props name {b_ident['model_hint']}.")
            return 2
    else:
        print(NO_SHELL_MESSAGE)

    report = masker.obj({
        "tool": "tools/recon/n3_inventory.py", "tool_version": TOOL_VERSION, "issue": ISSUE,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "mode": "fixture (recorded outputs, no device)" if fx else "live host-side read (no command run on the goggles)",
        "host_os": os_name,
        "operator_reported": {"menu_model": args.menu_model, "menu_firmware": args.menu_firmware},
        "part_a_usb": {
            "device": {k: v for k, v in dev.items() if k != "serial"},
            "serial": "<masked>" if dev.get("serial") else "(none reported)",
            "pid_meaning": DJI_PIDS.get(dev["pid"], "unknown DJI PID"),
            "identity": ident,
            "other_dji_devices_seen": len(devices) - 1,
            "non_dji_adb_devices_seen": other_adb,
        },
        "part_b_on_device": part_b,
        "read_only": "No command was run on the goggles; nothing was written to any device.",
    })
    for path in write_outputs(args.out, report):
        print(f"wrote {path}")
    print("Review the report before sharing it; serials are masked, check nothing else identifies your unit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())