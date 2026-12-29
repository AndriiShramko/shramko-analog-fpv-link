# -*- coding: utf-8 -*-
"""Tests for tools/report/run_report.py using compact dry-run style folders."""

import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parent.parent
RUN_REPORT_PY = REPO / "tools" / "report" / "run_report.py"

spec = importlib.util.spec_from_file_location("run_report", RUN_REPORT_PY)
run_report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_report)


GOOD_SUMMARY = """\
== Shramko Analog FPV Link v0.3.1-alpha start -> /tmp/dry_sample [DRY]
SELinux: permissive already
firmware: Sparrow2 radio images match 01.00.1400 (8 files)
goggles: dji_glasses 977, crash dumps 5, /data: /dev/block/mmcblk0p22 499656 267464 232192 54% /data
path: ring C (hook r13 3e8b6c1b + CLI b13 79c23d38) | daemon r13gw flags=336281737 fmask=0 hlp=1 vlp=1 dec7=64 ant=0xc | writer --fsync
arm check b1: BAD (records 7960, covered 50.861 %, trk_rejects 7164)
arm BAD on bring-up 1 of max 6 (1 s so far): the capture is in its bad state at random (the arm lottery); one more bring-up, about 45 s
arm check b2: GOOD (records 14193, covered 93.862 %, trk_rejects 0)
radio ready: mute-lock ON, arm GOOD after 2 bring-up(s) in 1 s
scan 1: 68 channels; strongest: R1 5658 MHz -38 dBm; H1 5653 MHz -40 dBm
  tune R1 5658 MHz: 18802 video lines in 3 s
RX gain: index 0 (r25 0) set, read-back CH0 0 CH1 0 OK | set idx 0 r25 0x0: templates full 83 (patched 74)
== LIVE on R1 5658 MHz, RX gain 0, ring c, writer fsync: the picture is in the RIGHT eyepiece (display VOP 0). Ctrl-C stops and restores.
  live span 1: one daemon + writer run of 1800 s, no restart inside it; a stats line every 120 live s
  piece 1: 5 live s, std NTSC, lines/s mean 13447 min 12034, rows mean 93.5 %, listen min 100.0 %, coverage mean 100.0 % (M7 99.90 %), foreign max 0.0 %, daemon rc=0
  writer: mode shm+fsync | panel: vop 0 active mode 100.079187 Hz | gui-hide: no acknowledgement in 1 s
restore: words STOCK | plane 4 off | RX gain stock (DJI mode: LUT stock) | dji_glasses 977 (same) | crash dumps 5 (none new)
RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off
end: 2026-12-12 06:07:43, exit rc=130 at: RX gain check
"""

GOOD_TIMELINE = """\
06:07:42 adb up, DJI Goggles 3 (e3t_zv902), dji_glasses running
06:07:42 bring-up 1 (b1, mute-lock, s2_ap_hook_g3_r13.bin, CLI s2_usb3_ctl_b13) rc=0
06:07:43 bring-up 2 (b2, mute-lock, s2_ap_hook_g3_r13.bin, CLI s2_usb3_ctl_b13) rc=0
06:08:15 bring-up 3 (exit, plain, s2_ap_hook_g3_r9.bin, CLI s2_usb3_ctl_b9) rc=0
06:08:17 plane 4: blending -> off
"""

GOOD_STATUS = """\
06:07:45 live R1 5658 MHz | std NTSC | lines/s 12034 | rows 83.7 % | listen 100.0 % | coverage 99.8 % | foreign 0.0 % | antenna A
06:07:46 live R1 5658 MHz | std NTSC | lines/s 13370 | rows 92.9 % | listen 100.0 % | coverage 100.0 % | foreign 0.0 % | antenna A
06:07:47 live R1 5658 MHz | std NTSC | lines/s 13520 | rows 94.0 % | listen 100.0 % | coverage 100.0 % | foreign 0.0 % | antenna A
06:07:48 live R1 5658 MHz | std NTSC | lines/s 13984 | rows 97.2 % | listen 100.0 % | coverage 100.1 % | foreign 0.0 % | antenna A
06:07:49 live R1 5658 MHz | std NTSC | lines/s 14348 | rows 99.7 % | listen 100.0 % | coverage 100.2 % | foreign 0.0 % | antenna A
"""


def _write_run(folder: Path, files: dict[str, str]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")
    return folder


def test_good_run(tmp_path: Path):
    run_dir = _write_run(
        tmp_path / "good_run",
        {
            "summary.txt": GOOD_SUMMARY,
            "timeline.txt": GOOD_TIMELINE,
            "status.txt": GOOD_STATUS,
        },
    )

    report = run_report.generate_report(run_dir)

    assert "| Version | v0.3.1-alpha |" in report
    assert "01.00.1400" in report
    assert "| Bring-ups | 2 (" in report
    assert "| Channel | R1 5658 MHz |" in report
    assert "index 0 (r25 0) set, read-back CH0 0 CH1 0 OK" in report
    assert "35 s wall (06:07:42 -> 06:08:17), 5 live s (5 status lines)" in report
    assert "| lines/s | min 12034, median 13520, max 14348 |" in report
    assert "| coverage | min 99.8 %, median 100.0 %, max 100.2 % (M7 99.90 %) |" in report
    assert "| foreign | min 0.0 %, median 0.0 %, max 0.0 % (all 5 lines 0.0 %) |" in report
    assert "| RESTORED | Yes — RESTORED:" in report
    assert "\nNone\n" in report


def test_refused_run(tmp_path: Path):
    refused_summary = """\
== Shramko Analog FPV Link v0.3.1-alpha start -> /tmp/refused [DRY]
firmware: Sparrow2 radio images match 01.00.1400 (8 files)
REFUSED: ring C: the bring-up log has no 's2_ap_hook_g3.bin: 24380 B' line (not the r13 hook?)
restore: words STOCK | plane 4 off | RX gain not touched
RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off
"""
    refused_timeline = """\
06:09:30 adb up, DJI Goggles 3 (e3t_zv902), dji_glasses running
06:09:30 bring-up 1 (b1, mute-lock, s2_ap_hook_g3_r13.bin, CLI s2_usb3_ctl_b13) rc=0
06:09:31 bring-up 2 (exit, plain, s2_ap_hook_g3_r9.bin, CLI s2_usb3_ctl_b9) rc=0
"""
    run_dir = _write_run(
        tmp_path / "refused_run",
        {"summary.txt": refused_summary, "timeline.txt": refused_timeline},
    )

    report = run_report.generate_report(run_dir)

    assert "| Version | v0.3.1-alpha |" in report
    assert "| Bring-ups | 1 (stopped by REFUSED) |" in report
    assert "| Channel | not found |" in report
    assert "| RX gain | not found |" in report
    assert "| lines/s | not found |" in report
    assert "| coverage | not found |" in report
    assert "| foreign | not found |" in report
    assert "| RESTORED | Yes — RESTORED:" in report
    assert "REFUSED: ring C:" in report
    assert "- `status.txt`: not found" in report


def test_stop_foreign_and_no_alerts(tmp_path: Path):
    alert_summary = """\
== Shramko Analog FPV Link v0.3.1-alpha start -> /tmp/alert [DRY]
firmware: Sparrow2 radio images match 01.00.1400 (8 files)
radio ready: mute-lock ON, arm GOOD after 3 bring-up(s) in 45 s
  tune R1 5658 MHz: 18802 video lines in 3 s
RX gain: stock (--gain stock: nothing written)
!!! ring C reads foreign records (foreign=30.4): the old ring is read
STOP: test stopped due to foreign wave
NO PONG after live span 1
restore: words STOCK | plane 4 NOT OFF | RX gain stock
!!! NOT FULLY RESTORED: power the goggles off and on
"""
    alert_timeline = """\
06:10:00 adb up, DJI Goggles 3 (e3t_zv902), dji_glasses running
06:10:10 NO PONG after live span 1
"""
    alert_status = """\
06:10:05 live R1 5658 MHz | std NTSC | lines/s 9300 | rows 0.0 % | listen 100.0 % | coverage 92.5 % | foreign 30.4 % | antenna B
06:10:06 live R1 5658 MHz | std NTSC | lines/s 9500 | rows 0.0 % | listen 100.0 % | coverage 93.1 % | foreign 32.2 % | antenna B
"""
    run_dir = _write_run(
        tmp_path / "alert_run",
        {
            "summary.txt": alert_summary,
            "timeline.txt": alert_timeline,
            "status.txt": alert_status,
        },
    )

    report = run_report.generate_report(run_dir)

    assert "!!! ring C reads foreign records" in report
    assert "STOP: test stopped due to foreign wave" in report
    assert "- `summary.txt`: NO PONG after live span 1" in report
    assert "- `timeline.txt`: 06:10:10 NO PONG after live span 1" in report
    assert "!!! NOT FULLY RESTORED" in report
    assert "| RESTORED | No — !!! NOT FULLY RESTORED:" in report
    assert "non-zero in 2/2 lines" in report


def test_cut_run_and_empty_folder(tmp_path: Path):
    cut_dir = _write_run(
        tmp_path / "cut_run",
        {
            "summary.txt": (
                "== Shramko Analog FPV Link v0.3.1-alpha start -> /tmp/cut_run\n"
                "firmware: Sparrow2 radio images match 01.00.1400 (8 files)\n"
                "arm check b1: BAD (records 7960)\n"
            ),
            # Cut status line mid-write
            "status.txt": "06:11:00 live R1 5658 MHz | std NTSC | lines/s ",
        },
    )

    cut_report = run_report.generate_report(cut_dir)
    assert "| Version | v0.3.1-alpha |" in cut_report
    assert "| Bring-ups | 1 (b1=BAD; incomplete) |" in cut_report
    assert "| Channel | R1 5658 MHz |" in cut_report
    assert "| RX gain | not found |" in cut_report
    assert "| lines/s | not found |" in cut_report
    assert "| coverage | not found |" in cut_report
    assert "| foreign | not found |" in cut_report
    assert "| RESTORED | No (not found:" in cut_report
    assert "- `timeline.txt`: not found" in cut_report

    empty_dir = tmp_path / "empty_run"
    empty_dir.mkdir()
    empty_report = run_report.generate_report(empty_dir)
    assert empty_report.count("not found") >= 10


def test_redacts_serials_and_home_paths(tmp_path: Path):
    secret_dir = tmp_path / "alice_secret_folder"
    _write_run(
        secret_dir,
        {
            "summary.txt": (
                "== Shramko Analog FPV Link v0.3.1-alpha start -> C:\\Users\\AliceTester\\shramko-analog-runs\\2026-12-12\n"
                "firmware: Sparrow2 radio images match 01.00.1400 (8 files)\n"
                "note: copied from /home/bob_fpv/runs/test1 and /Users/carol/Desktop/log and ~dave/fpv/out\n"
                "note: msys /c/Users/AliceTester/shramko-analog-runs/out\n"
                "REFUSED: adb -s 1581F5FJX23456 failed; device serial 1581F5FJX99999; S/N: ZXCVB1234567; ro.serialno=ABCD98765432; XXXXXXXXXXXX\n"
            ),
            "timeline.txt": (
                "06:12:00 adb up, DJI Goggles 3 (e3t_zv902), serial=1234567890AB\n"
                "06:12:01 NO PONG on DJI Goggles 3 (e3t_zv902) serial=9988776655AA\n"
                "1581F5FJX23456\tdevice\n"
            ),
            "status.txt": GOOD_STATUS,
        },
    )

    report = run_report.generate_report(secret_dir)
    sanitized_line = run_report.sanitize_text(
        "06:12:00 adb up, DJI Goggles 3 (e3t_zv902), serial=1234567890AB, flags=336281737, hook 3e8b6c1b, reg 0x00000000",
        secret_dir,
    )
    assert "e3t_zv902" in sanitized_line
    assert "flags=336281737" in sanitized_line
    assert "3e8b6c1b" in sanitized_line
    assert "0x00000000" in sanitized_line
    assert "1234567890AB" not in sanitized_line

    for leaked in (
        "AliceTester",
        "bob_fpv",
        "carol",
        "~dave",
        "alice_secret_folder",
        "1581F5FJX23456",
        "1581F5FJX99999",
        "ZXCVB1234567",
        "ABCD98765432",
        "1234567890AB",
        "9988776655AA",
        "XXXXXXXXXXXX",
    ):
        assert leaked not in report

    # Legitimate identifiers must stay intact
    assert "01.00.1400" in report
    assert "e3t_zv902" in report
    assert "R1 5658 MHz" in report


@pytest.mark.parametrize(
    "line, expected",
    [
        (r"cannot write C:\Users\John Smith\Desktop\log\status.txt", "cannot write <redacted-path>"),
        (r"C:\Users\John Smith\My Runs\status.txt: Permission denied", "<redacted-path>: Permission denied"),
        ("cannot write C:/Users/John Smith/Desktop/log", "cannot write <redacted-path>"),
        ("cannot write /mnt/c/Users/John Smith/Desktop/log", "cannot write <redacted-path>"),
        ("cannot write /c/Users/John Smith/Desktop/log", "cannot write <redacted-path>"),
        ("cannot write /Users/john smith/Desktop/log", "cannot write <redacted-path>"),
        (r"cannot write /Users/john\ smith/Desktop/log", "cannot write <redacted-path>"),
        ("cannot write /home/john smith", "cannot write <redacted-path>"),
        (r'"C:\Users\John Smith\log" is missing', '"<redacted-path>" is missing'),
        ("'/Users/john smith/log' is missing", "'<redacted-path>' is missing"),
        (r"cannot write C:\Users\Jan van der Berg\log", "cannot write <redacted-path>"),
        (r"cannot write C:\Users\John O'Brien\log", "cannot write <redacted-path>"),
        (r"cannot write C:\Users\John Smith (Work)\log", "cannot write <redacted-path>"),
        (r"cannot write C:\Users\Іван Петренко\Стіл\log", "cannot write <redacted-path>"),
        (r"cannot write C:\Users\山田 太郎\log", "cannot write <redacted-path>"),
        (r"C:\Users\John Smith\a, D:\fpv\b", "<redacted-path>, <redacted-path>"),
        (r"copy C:\Users\John Smith\a D:\fpv\b", "copy <redacted-path><redacted-path>"),
    ],
)
def test_redacts_whole_path_when_user_name_has_a_space(line: str, expected: str):
    assert run_report.sanitize_text(line) == expected


@pytest.mark.parametrize(
    "line, expected",
    [
        (r"cannot write C:\Users\John\log because the disk is full", "cannot write <redacted-path> because the disk is full"),
        ("from /home/bob/runs/t1 and /Users/carol/log to the PC", "from <redacted-path> and <redacted-path> to the PC"),
        (r"C:\Users\John\log, see docs/STATUS.md", "<redacted-path>, see docs/STATUS.md"),
        ("06:12:00 live R1 5658 MHz lines/s 15600", "06:12:00 live R1 5658 MHz lines/s 15600"),
    ],
)
def test_words_after_a_path_without_spaces_stay(line: str, expected: str):
    assert run_report.sanitize_text(line) == expected


@pytest.mark.parametrize(
    "line, expected",
    [
        (r"open C:\Users\John Smith\log serial: ABC123", "open <redacted-path>: <redacted-serial>"),
        (r"C:\Users\John Smith\log serial number = 'ABC123'", "<redacted-path>"),
        (r'C:\Users\John Smith\log adb -s "AB12CD" shell', "<redacted-path>"),
        (r"C:\Users\John\tools\adb -s AB12CD shell", "<redacted-path> -s <redacted-serial> shell"),
        (r"serial: AB12CD:C:\Users\John Smith\log", "serial: <redacted-serial><redacted-path>"),
        (r"serial: AB12CD:C:\Users\John\log", "serial: <redacted-serial><redacted-path>"),
        (r"usb serial driver:C:\Users\John\drv\usb.inf", "usb serial <redacted-serial><redacted-path>"),
        (r"device serial AB12CDC:\Users\John\log", "device serial <redacted-serial><redacted-path>"),
        ("/home/bob and /Users/carol/log:1ABCDEF2345678", "<redacted-path>"),
        ("/home/john smith/run1:/home/eve long/b", "<redacted-path>:<redacted-path>"),
    ],
)
def test_serial_after_a_user_path_stays_hidden(line: str, expected: str):
    assert run_report.sanitize_text(line) == expected


def test_cli_invocation_and_missing_folder(tmp_path: Path):
    run_dir = _write_run(
        tmp_path / "cli_run",
        {
            "summary.txt": GOOD_SUMMARY,
            "timeline.txt": GOOD_TIMELINE,
            "status.txt": GOOD_STATUS,
        },
    )

    res = subprocess.run(
        [sys.executable, "-X", "utf8", str(RUN_REPORT_PY), str(run_dir)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "# Analog FPV Run Report" in res.stdout
    assert "min 12034, median 13520, max 14348" in res.stdout

    missing = subprocess.run(
        [sys.executable, "-X", "utf8", str(RUN_REPORT_PY), str(tmp_path / "does_not_exist")],
        capture_output=True,
        text=True,
    )
    assert missing.returncode != 0
    assert "not found" in missing.stderr
    assert "Traceback" not in missing.stderr
