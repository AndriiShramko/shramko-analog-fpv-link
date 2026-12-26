#!/usr/bin/env python3
"""
s2_ap_bringup.py — Volatile Sparrow2 AP SDR Hook Bringup on DJI Goggles N3 (fw 01.00.0900).

Uses battle-tested sparrow2_lk_dump helpers to:
1. Boot Sparrow2 into LK (2ca3:101e) and sync UART console ']'.
2. Patch volatile LK tbb[ap] byte (0x6110bcc9 = 0x57) so flash:modem-sparrow-ap
   decrypts ap.img to 0x00000400 and returns OKAY without jumping yet.
3. Stage ALL stock N3 images (pub_key, scp, info, amt, pwr, cpnvram, rfnvram,
   ipc, dsp, l1c, cp, ap).
4. Load s2_ap_hook.bin (1.4 KB) into free AP ITCM 0x00051000 and patch 1 word in
   AP's do_system_init table (0x00000890: omc_init -> 0x00051001).
5. Jump to AP via LK console (`chain 0x400`), re-enable sdrs_agent_service so stock
   USB 3.0 2ca3:1020 + 5.8 GHz RFIC + RXDFE0..3 come online cleanly.
6. Verify USB 3.0 SuperSpeed bulk10 SDR channel via `/data/local/tmp/odji/s2_usb3_ctl ping`!
Optional, G3 only: ODJI_MUTELOCK=read prints the 5 L1C2 mute-lock words before step 5; ODJI_MUTELOCK=1 also
writes them on a 5/5 stock match and reads them back (see l1c2_mutelock). Unset = the steps above, unchanged.

100% volatile RAM only — power-cycle restores 100% stock firmware.
"""
from __future__ import annotations

import os
import posixpath
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import sparrow2_lk_dump as s2  # noqa: E402

PROFILES = {
    "e3t_zv300": {
        "label": "Goggles N3 (e3t_zv300, fw 01.00.0900)",
        "hook_bin": ROOT / "s2_ap_hook.bin",
        "omc_check_addr": 0x88C,
        "omc_slot": 0x890,
        "expected_omc": "00028781",
        "l1c_band4_check": 0x71047E3C,
        "l1c_band4_patches": [
            (0x71047E30, 0x00000000),  # disable uncal entry[3]
            (0x71047E3C, 0x0ADF08EC),  # entry[4]: nf 2284..2783
            (0x71047E40, 0x00537924),  # base_khz = 5470500 (exact match @2539)
            (0x71047E48, 0x00000000),  # disable uncal entry[5]
            (0x7104B054, 0x00000888),  # band[3].start = 0
            (0x7104B058, 0x000008EC),  # band[4].start = 2284, band[5].start = 0
            (0x7104B064, 0x00000064),  # band[3].count = 0
            (0x7104B068, 0x000001F4),  # band[4].count = 500, band[5].count = 0
        ],
    },
    "e3t_zv902": {
        "label": "Goggles 3 (e3t_zv902, fw 01.00.1400)",
        "hook_bin": ROOT / "s2_ap_hook_g3.bin",
        "omc_check_addr": 0x894,
        "omc_slot": 0x898,
        "expected_omc": "0000a625",
        "l1c_band4_check": 0x71047084,
        "l1c_band4_patches": [
            (0x71047078, 0x00000000),  # disable uncal entry[3]
            (0x71047084, 0x0ADF08EC),  # entry[4]: nf 2284..2783
            (0x71047088, 0x00537924),  # base_khz = 5470500 (exact match @2539)
            (0x71047090, 0x00000000),  # disable uncal entry[5]
            (0x710493F4, 0x00000888),  # band[2].start=0x888, band[3].start = 0
            (0x710493F8, 0x000008EC),  # band[4].start = 2284, band[5].start = 0
            (0x71049408, 0x01F40000),  # band[3].count = 0, band[4].count = 500
            (0x7104940C, 0x02270000),  # band[5].count = 0, preserve band[6].count = 0x227
        ],
        # (addr, stock, patched): see L1C2 mute-lock below. Only this product has a word list.
        "l1c2_mutelock": [
            (0x7302A710, 0x1A12EA4F, 0x0A02F04F),  # mov.w sl, r2, lsr #4 -> mov.w sl, #2
            (0x7302A798, 0xEA4F1012, 0xF04F1012),  # } mov.w sl, r0, lsr #4 -> mov.w sl, #2
            (0x7302A79C, 0x98261A10, 0x98260A02),  # } (one Thumb-2 instruction across two words)
            (0x7302A860, 0xFAF1FBB2, 0x0A02F04F),  # udiv sl, r2, r1 -> mov.w sl, #2
            (0x7302A890, 0xD10FB00E, 0xD10FA00E),  # one halfword before a BNE: b00e -> a00e
        ],
    },
}
USB3_CTL = ROOT / "s2_usb3_ctl"

# L1C2 "mute-lock" (env ODJI_MUTELOCK=read|1; unset, "" , "0" or "off" = off, today's bring-up unchanged).
# Idea and the 5 words: AnalG3N (yi5, sdr/s2_rf_switch.sh, MIT), as carried by free-visor (mojavemesa-lgtm/fuck-visor,
# sim/patches/04-ap-bringup-l1c2-mutelock.patch, GPL-3.0-or-later). This code is ours; only the address/value facts
# are theirs. The words sit in the L1C2 idle-scan code in SHARERAM (LK/AP view). Patched, the radio stays in the
# listening state (rx_state 2) instead of the stock ~0.5 s idle-scan cycle. Volatile: the next plain bring-up
# re-stages l1c.img and brings the stock words back. While patched, treat the DJI digital link as dead
# (RESTORE_DIGITAL does not undo a code patch). AnalG3N labels the words TARGET_G3_1400, free-visor "fw1600 stock".
_DW_LINE = re.compile(r"0x([0-9a-fA-F]{8}):((?:[ \t]+[0-9a-fA-F]{8}(?![0-9a-fA-F]))+)")


def dw_word(out: str, addr: int) -> int | None:
    """Word at addr from LK `dw` or CLI `r32` output (`0x<addr>: w0 w1 ...` lines); None if it is not there."""
    for m in _DW_LINE.finditer(out):
        idx, rem = divmod(addr - int(m.group(1), 16), 4)
        words = m.group(2).split()
        if rem == 0 and 0 <= idx < len(words):
            return int(words[idx], 16)
    return None


def mutelock_state(vals: list[int | None], words: list[tuple[int, int, int]]) -> str:
    if all(v == stock for v, (_, stock, _) in zip(vals, words)):
        return "STOCK"
    if all(v == patched for v, (_, _, patched) in zip(vals, words)):
        return "PATCHED"
    return "MIXED"


def mutelock_fmt(vals: list[int | None]) -> str:
    return " ".join("--------" if v is None else f"{v:08x}" for v in vals)


def l1c2_mutelock(lk_cmd, words: list[tuple[int, int, int]], mode: str) -> None:
    """mode "read": print the 5 words and their state, write nothing.
    mode "1": write only on a 5/5 STOCK match, then read all 5 back (any mismatch stops the bring-up before
    the AP boot trigger, so nothing runs half-patched code; a plain bring-up restores)."""
    vals = [dw_word(lk_cmd(f"dw 0x{a:x} 4"), a) for a, _, _ in words]
    state = mutelock_state(vals, words)
    print(f"[*] MUTELOCK words: {mutelock_fmt(vals)} state={state}", flush=True)
    if mode != "1":
        return
    if state != "STOCK":
        print(f"[!] MUTELOCK skipped (state={state}; writes need 5/5 STOCK)", flush=True)
        return
    for a, _, patched in words:
        lk_cmd(f"mw 0x{a:x} 0x{patched:08x}", wait=0.05)
    back = [dw_word(lk_cmd(f"dw 0x{a:x} 4"), a) for a, _, _ in words]
    bad = [f"0x{a:x}={mutelock_fmt([v])} (want {p:08x})" for (a, _, p), v in zip(words, back) if v != p]
    if bad:
        print(f"[!] MUTELOCK read-back mismatch {5 - len(bad)}/5: " + ", ".join(bad), flush=True)
        raise RuntimeError("MUTELOCK read-back mismatch: AP boot not triggered, run a plain bring-up")
    print(f"[+] MUTELOCK applied 5/5: {mutelock_fmt(back)}", flush=True)


def mutelock_words_cli(text: str) -> int:
    """Host only (no adb): classify the 5 words in saved `s2_usb3_ctl r32` (or LK dw) output."""
    words = PROFILES["e3t_zv902"]["l1c2_mutelock"]
    vals = [dw_word(text, a) for a, _, _ in words]
    print(f"MUTELOCK words: {mutelock_fmt(vals)} state={mutelock_state(vals, words)}")
    return 0 if None not in vals else 1

STAGES = [
    ("modem-pub_key",         "/vendor/modem_firmware/sparrow2/bootarea.img"),
    ("modem-sparrow-scp",     "/vendor/modem_firmware/sparrow2/scp.img"),
    ("modem-sparrow-info",    "/cali/sdr/nvram/share_info.bin"),
    ("modem-sparrow-amt",     "/cali/sdr/nvram/amt.bin"),
    ("modem-sparrow-pwr",     "/vendor/modem_firmware/sparrow2/pwr.bin"),
    ("modem-sparrow-cpnvram", "/cali/sdr/nvram/cp_nvram.bin"),
    ("modem-sparrow-rfnvram", "/cali/sdr/nvram/rf_nvram.bin"),
    ("modem-sparrow-ipc",     "/vendor/modem_firmware/sparrow2/ipc.bin"),
    ("modem-sparrow-dsp",     "/vendor/modem_firmware/sparrow2/dsp.img"),
    ("modem-sparrow-l1c",     "/vendor/modem_firmware/sparrow2/l1c.img"),
    ("modem-sparrow-cp",      "/vendor/modem_firmware/sparrow2/cp.img"),
    ("modem-sparrow-ap",      "/vendor/modem_firmware/sparrow2/ap.img"),
]


def wait_usb_pid(transport: str, pid: str, timeout: float = 12.0) -> str | None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        out = s2.run_adb(
            transport,
            f"grep -l {pid} /sys/bus/usb/devices/*/idProduct 2>/dev/null || true",
            timeout=5.0,
        )
        if out.strip():
            return out.strip().splitlines()[0]
        time.sleep(0.25)
    return None


def main() -> int:
    mutelock = (os.environ.get("ODJI_MUTELOCK") or "").strip().lower()
    if mutelock in ("0", "off"):
        mutelock = ""
    if mutelock not in ("", "read", "1"):
        print(f"ERROR: ODJI_MUTELOCK={mutelock!r}: use read or 1 (unset = off)", file=sys.stderr)
        return 2
    transport, product = s2.detect_goggles_transport(
        os.environ.get("ODJI_PRODUCT") or None
    )
    if product not in PROFILES:
        print(f"ERROR: Unsupported goggles product {product!r}", file=sys.stderr)
        return 1
    prof = PROFILES[product]
    hook_bin: Path = prof["hook_bin"]

    if not hook_bin.exists() or not USB3_CTL.exists():
        print("ERROR: Run sdr/build.sh first!", file=sys.stderr)
        return 1

    die_probe = "/data/local/tmp/odji/die_probe"
    print(f"[*] Target {prof['label']} detected at adb transport {transport}", flush=True)
    # 181-n3 deny-list: a model (N3/Goggles 2) may write only inside /data/local/tmp/odji; keep every push there.
    s2.run_adb(transport, "ulimit -c 0; mkdir -p /data/local/tmp/odji", timeout=5.0)

    subprocess.check_call(["adb", "-t", transport, "push", str(hook_bin), "/data/local/tmp/odji/s2_ap_hook.bin"])
    subprocess.check_call(["adb", "-t", transport, "push", str(USB3_CTL), "/data/local/tmp/odji/s2_usb3_ctl"])
    s2.run_adb(transport, "chmod 755 /data/local/tmp/odji/s2_usb3_ctl", timeout=5.0)

    hook_sz = hook_bin.stat().st_size
    copy_sz = (hook_sz + 0xfff) & ~0xfff
    print(f"[*] {hook_bin.name}: {hook_sz} B -> 0x00051000 (copy 0x{copy_sz:x} B)", flush=True)

    console: s2.LkConsole | None = None
    try:
        lk_node = s2.boot_sparrow2_to_lk(
            transport, die_probe, "/vendor/modem_firmware/sparrow2/bootarea.img"
        )
        console = s2.LkConsole(transport)
        time.sleep(0.3)
        console.drain(0.3)
        console.sync_prompt()
        print("[+] LK console ']' synced", flush=True)

        def lk_cmd(cmd: str, wait: float = 0.2) -> str:
            console.send_cmd(cmd)
            time.sleep(wait)
            return console.drain(0.2).decode("latin1", errors="replace").strip()

        # Prevent flash:modem-sparrow-ap from auto-jumping before we install the hook
        lk_cmd("mb 0x6110bcc9 0x57")

        for part, path in STAGES:
            out = s2.run_adb(
                transport,
                f"DIE_PROBE_ALLOW_SEND=1 {die_probe} {lk_node} fbflash {part} {path}",
                timeout=30.0,
            )
            if "OKAY" not in out:
                raise RuntimeError(f"fbflash {part} failed: {out}")
            console.drain(0.15)
        print("[+] All 12 stock Sparrow2 images staged (ap.img decrypted @ 0x400)", flush=True)
        console.sync_prompt()

        # Verify AP do_system_init[omc_init] matches stock target expectation
        omc_check_addr = prof["omc_check_addr"]
        omc_slot = prof["omc_slot"]
        expected_omc = prof["expected_omc"]
        pre = lk_cmd(f"dw 0x{omc_check_addr:x} 8")
        print(f"[*] Pre-patch 0x{omc_check_addr:x}: {pre}", flush=True)
        if expected_omc not in pre.lower():
            raise RuntimeError(
                f"Unexpected word at 0x{omc_slot:x} (expected {expected_omc}): {pre}"
            )

        # Download s2_ap_hook.bin into LK fastboot buffer (0x61128000) -> AP ITCM 0x51000
        out = s2.run_adb(
            transport,
            f"DIE_PROBE_ALLOW_SEND=1 {die_probe} {lk_node} fbdownload /data/local/tmp/odji/s2_ap_hook.bin",
            timeout=15.0,
        )
        if "OKAY" not in out:
            raise RuntimeError(f"fbdownload s2_ap_hook.bin failed: {out}")
        console.drain(0.15)
        console.sync_prompt()

        lk_cmd(f"mc 0x61128000 0x51000 0x{copy_sz:x}")
        post_hook = lk_cmd("dw 0x51000 16")
        print(f"[*] Hook @ 0x51000: {post_hook}", flush=True)

        # Patch 1 word in AP do_system_init: omc_init -> odji_omc_hook (0x00051001)
        lk_cmd(f"mw 0x{omc_slot:x} 0x00051001")

        # Expand L1C calibrated Band 4 (5.8 GHz) in volatile L1C ITCM from 5725.5..5874.5 MHz
        # to full continuous 5470.5..5969.5 MHz (NF 0x08ec..0x0adf, 500 MHz -> all 48 analog
        # FPV channels incl. Raceband R1-R8 5658..5917 MHz & Boscam E4-E8 5645..5945 MHz).
        l1c_check = prof["l1c_band4_check"]
        pre_l1c = lk_cmd(f"dw 0x{l1c_check:x} 4")
        if "0a8009eb" in pre_l1c.lower():
            for paddr, pval in prof["l1c_band4_patches"]:
                lk_cmd(f"mw 0x{paddr:x} 0x{pval:08x}", wait=0.05)
            print("[+] L1C Band 4 expanded to full 5470.5..5969.5 MHz (NF 0x08ec..0x0adf)", flush=True)
        else:
            print(f"[!] L1C 0x{l1c_check:x} mismatch (skipping band expansion): {pre_l1c}", flush=True)

        # L1C2 mute-lock (opt-in, see l1c2_mutelock): read or write the 5 idle-scan words before the AP boot.
        if mutelock:
            if prof.get("l1c2_mutelock"):
                l1c2_mutelock(lk_cmd, prof["l1c2_mutelock"], mutelock)
            else:
                print(f"[!] MUTELOCK skipped (no L1C2 word list for {product})", flush=True)

        # Redirect data-partition tbb entries (r5 in {2,3,4,5,6,8,9}) to 0x06 (stock AP boot path
        # at 0x6110bcd4: fastboot_okay + "ghs" + lk_init_level USB teardown + arch_chain_load(0x400))!
        for addr in (0x6110bcca, 0x6110bccb, 0x6110bccc, 0x6110bccd, 0x6110bcce, 0x6110bcd0, 0x6110bcd1):
            lk_cmd(f"mb 0x{addr:08x} 0x06", wait=0.05)

        print("[*] Triggering LK stock AP boot (0x6110bcd4) via fbflash modem-sparrow-dsp...", flush=True)
        out = s2.run_adb(
            transport,
            f"DIE_PROBE_ALLOW_SEND=1 {die_probe} {lk_node} fbflash modem-sparrow-dsp /vendor/modem_firmware/sparrow2/dsp.img",
            timeout=15.0,
        )
        print(f"[*] Trigger fbflash result: {out.strip()}", flush=True)

        # Drain AP boot banner for ~2.5s while USB 3.0 enumerates
        boot_lines = console.drain(2.5).decode("latin1", errors="replace")
        console.close()
        console = None

        print("[*] AP UART boot excerpt:")
        for ln in boot_lines.splitlines():
            if any(k in ln for k in ("ODJI", "usb", "bulk", "omc", "cp", "l1c", "ERR", "FAIL", "init", "boot")):
                print("   ", ln)

        # Check USB 3.0 2ca3:1020 enumeration BEFORE starting sdrs_agent_service
        dev_hit = wait_usb_pid(transport, "1020", 8.0)
        if not dev_hit:
            print("[!] Full AP UART log:\n" + boot_lines)
            raise RuntimeError("Sparrow2 hooked AP did not enumerate 2ca3:1020!")

        dev_dir = posixpath.dirname(dev_hit)
        spd = s2.run_adb(transport, f"cat {dev_dir}/speed 2>/dev/null || true", timeout=5.0).strip()
        print(f"[+] Hooked AP enumerated 2ca3:1020 at {dev_dir} (speed={spd} Mbps)!", flush=True)

        # First ping BEFORE sdrs_agent_service (to prove hook works standalone too!)
        time.sleep(0.5)
        p0 = subprocess.run(["adb", "-t", transport, "shell", "/data/local/tmp/odji/s2_usb3_ctl ping"],
                            text=True, capture_output=True)
        print(f"[*] Pre-sdrs_agent ping (rc={p0.returncode}): {(p0.stdout + p0.stderr).strip()}", flush=True)

        # Now start sdrs_agent_service so stock CP/L1C/RFIC/RXDFE handshake runs!
        print("[*] Starting dji.sdrs_agent_service=1 (stock 5.8 GHz RFIC/RXDFE bringup)...", flush=True)
        s2.run_adb(transport, "setprop dji.sdrs_agent_service 1", timeout=5.0)
        time.sleep(3.5)

        # Verify 2ca3:1020 is STILL our hooked AP (if sdrs_agent didn't reset Sparrow2)
        for attempt in range(5):
            p = subprocess.run(["adb", "-t", transport, "shell", "/data/local/tmp/odji/s2_usb3_ctl ping"],
                               text=True, capture_output=True)
            if p.returncode == 0:
                print(f"[+++] POST-SDRS_AGENT USB 3.0 PING OK: {p.stdout.strip()}", flush=True)
                return 0
            print(f"    retry {attempt+1}: {(p.stdout + p.stderr).strip()}", flush=True)
            time.sleep(0.6)
        return 1
    except Exception as e:
        print(f"[!] ERROR: {e}", file=sys.stderr)
        if console is not None:
            console.close()
        s2.run_adb(transport, "setprop dji.sdrs_agent_service 1", timeout=5.0)
        return 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--mutelock-words"]:  # host only: python s2_ap_bringup.py --mutelock-words r32.txt
        raise SystemExit(mutelock_words_cli(
            Path(sys.argv[2]).read_text(errors="replace") if len(sys.argv) > 2 else sys.stdin.read()))
    raise SystemExit(main())
