# -*- coding: utf-8 -*-
"""Regression tests for summarize() in tools/recon/goggles_recon.py (issue #298).

Uses short synthetic collected output only; never starts adb or touches a device.
"""

import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "goggles_recon", os.path.join(REPO, "tools", "recon", "goggles_recon.py")
)
recon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recon)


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


if __name__ == "__main__":
    test_words_containing_hint_substrings_do_not_count()
    test_real_iq_path_is_counted_and_note_names_it()
    test_real_ion_path_is_counted_and_note_names_it()
    test_iq_and_dma_hints_are_both_named_in_note()
    test_no_hints_shows_expected_note()
    print("OK")
