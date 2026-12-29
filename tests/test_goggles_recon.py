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
    print("OK")
