# -*- coding: utf-8 -*-
"""Regression tests for summarize() and run_adb() in tools/recon/goggles_recon.py
(issues #298 and #327).

Uses short synthetic collected output only; never starts adb or touches a device.
The run_adb() tests replace subprocess.run with made-up answers.
"""

import importlib.util
import os
import subprocess
from types import SimpleNamespace
from unittest import mock

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "goggles_recon", os.path.join(REPO, "tools", "recon", "goggles_recon.py")
)
recon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recon)


def _fake(stdout="", stderr=""):
    return SimpleNamespace(stdout=stdout, stderr=stderr)


def test_words_containing_hint_substrings_do_not_count():
    for word in ("unique", "version", "action"):
        report = recon.summarize({"dmesg": f"kernel: {word}"})
        assert report["possible_iq_node_hints"] == [], word
        assert report["dma_mentions"] == [], word
        assert "No I/Q hint strings" in report["note"], word


def test_real_iq_path_is_counted_and_note_names_it():
    report = recon.summarize({"dev_nodes": "crw------- 1 root root 10, 60 /dev/sdr_iq0"})
    assert "iq" in report["possible_iq_node_hints"]
    assert "sdr" in report["possible_iq_node_hints"]
    assert "No I/Q hint strings" not in report["note"]
    assert "sdr" in report["note"]
    assert "iq" in report["note"]
    assert "by hand" in report["note"].lower()


def test_real_ion_path_is_counted_and_note_names_it():
    report = recon.summarize({"dev_nodes": "crw------- 1 root root 10, 61 /dev/ion"})
    assert "ion" in report["dma_mentions"]
    assert "No I/Q hint strings" not in report["note"]
    assert "ion" in report["note"]
    assert "by hand" in report["note"].lower()


def test_iq_and_dma_hints_are_both_named_in_note():
    report = recon.summarize({"dev_nodes": "/dev/sdr_iq0\n/dev/ion"})
    assert report["possible_iq_node_hints"]
    assert report["dma_mentions"]
    assert "No I/Q hint strings" not in report["note"]
    for hint in ("sdr", "iq", "ion"):
        assert hint in report["note"]
    assert "by hand" in report["note"].lower()


def test_no_hints_shows_expected_note():
    report = recon.summarize({"model": "e3t_zv902", "dmesg": "nothing relevant"})
    assert report["possible_iq_node_hints"] == []
    assert report["dma_mentions"] == []
    assert "No I/Q hint strings" in report["note"]


def test_adb_error_line_stops_and_names_reason():
    with mock.patch.object(recon.subprocess, "run",
                           return_value=_fake(stderr="error: device offline")):
        with pytest.raises(SystemExit) as exc:
            recon.run_adb("adb", "e3t_zv902", "dmesg")
    msg = str(exc.value)
    assert "device offline" in msg
    assert "no report was written" in msg


def test_adb_prefix_line_stops_and_names_reason():
    with mock.patch.object(recon.subprocess, "run",
                           return_value=_fake(stderr="adb: error: device unauthorized")):
        with pytest.raises(SystemExit) as exc:
            recon.run_adb("adb", "e3t_zv902", "dmesg")
    msg = str(exc.value)
    assert "device unauthorized" in msg
    assert "no report was written" in msg


def test_no_answer_in_time_stops_no_report():
    with mock.patch.object(recon.subprocess, "run",
                           side_effect=subprocess.TimeoutExpired(cmd=["adb"], timeout=60)):
        with pytest.raises(SystemExit) as exc:
            recon.run_adb("adb", "e3t_zv902", "dmesg")
    msg = str(exc.value)
    assert "no answer" in msg
    assert "no report was written" in msg


def test_adb_cannot_start_has_no_path():
    with mock.patch.object(recon.subprocess, "run",
                           side_effect=PermissionError("not executable")):
        with pytest.raises(SystemExit) as exc:
            recon.run_adb("/home/alice/platform-tools/adb", "e3t_zv902", "dmesg")
    msg = str(exc.value)
    assert "/home/alice" not in msg
    assert "no report was written" in msg


def test_device_refused_command_is_normal_and_keeps_going():
    out = "dmesg: klogctl: Permission denied"
    with mock.patch.object(recon.subprocess, "run", return_value=_fake(stdout=out)):
        result = recon.run_adb("adb", "e3t_zv902", "dmesg")
    assert "Permission denied" in result


def test_windows_adb_line_stops_and_names_reason():
    # On Windows adb begins its own lines with its file name.
    for line in ("adb.exe: device offline", "adb.exe: no devices/emulators found",
                 "ADB.EXE: device unauthorized.", "adb-35.exe: device offline"):
        with mock.patch.object(recon.subprocess, "run", return_value=_fake(stderr=line)):
            with pytest.raises(SystemExit) as exc:
                recon.run_adb("adb", "e3t_zv902", "dmesg")
        assert line in str(exc.value)
        assert "no report was written" in str(exc.value)


def test_goggles_log_line_that_begins_like_an_adb_error_is_normal():
    out = "sprd-dma: ready\nerror: -110 while reading the tuner\nadb: function bound\n"
    with mock.patch.object(recon.subprocess, "run", return_value=_fake(stdout=out)):
        assert recon.run_adb("adb", "e3t_zv902", "dmesg") == out


def test_reason_does_not_show_the_serial_number():
    with mock.patch.object(recon.subprocess, "run",
                           return_value=_fake(stderr="error: device 'MADEUP123' not found")):
        with pytest.raises(SystemExit) as exc:
            recon.run_adb("adb", "MADEUP123", "dmesg")
    assert "MADEUP123" not in str(exc.value)
    assert "not found" in str(exc.value)


def test_cable_loose_half_way_leaves_no_report(tmp_path, monkeypatch):
    # Three good answers, then the cable comes loose: the whole program, with a made-up adb.
    answers = [_fake("e3t_zv902\n"), _fake("text\n"), _fake("text\n")]

    def run(argv, **kwargs):
        return answers.pop(0) if answers else _fake(stderr="adb.exe: device offline\n")

    monkeypatch.setattr(recon.subprocess, "run", run)
    monkeypatch.setattr(recon.sys, "argv", ["goggles_recon.py", "--serial", "MADEUP123",
                                            "--adb", "made-up-adb", "--out", str(tmp_path / "out")])
    with pytest.raises(SystemExit) as exc:
        recon.main()
    assert "device offline" in str(exc.value)
    assert not (tmp_path / "out" / "recon-report.json").exists()


def test_an_older_report_does_not_pass_for_a_run_that_stopped(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / "recon-report.json").write_text("older", encoding="utf-8")
    monkeypatch.setattr(recon.subprocess, "run", lambda argv, **kwargs: _fake(stderr="error: device offline\n"))
    monkeypatch.setattr(recon.sys, "argv", ["goggles_recon.py", "--serial", "MADEUP123",
                                            "--adb", "made-up-adb", "--out", str(out)])
    with pytest.raises(SystemExit):
        recon.main()
    assert not (out / "recon-report.json").exists()
    assert (out / "recon-report-old.json").read_text(encoding="utf-8") == "older"


if __name__ == "__main__":
    test_words_containing_hint_substrings_do_not_count()
    test_real_iq_path_is_counted_and_note_names_it()
    test_real_ion_path_is_counted_and_note_names_it()
    test_iq_and_dma_hints_are_both_named_in_note()
    test_no_hints_shows_expected_note()
    test_adb_error_line_stops_and_names_reason()
    test_adb_prefix_line_stops_and_names_reason()
    test_no_answer_in_time_stops_no_report()
    test_adb_cannot_start_has_no_path()
    test_device_refused_command_is_normal_and_keeps_going()
    test_windows_adb_line_stops_and_names_reason()
    test_goggles_log_line_that_begins_like_an_adb_error_is_normal()
    test_reason_does_not_show_the_serial_number()
    print("OK")
