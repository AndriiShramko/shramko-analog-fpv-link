# -*- coding: utf-8 -*-
"""integra_bringup.py (issue #74, heavy): dry-first, model-gated to zv901, read-only guards, no goggles needed.

The --dry plan and the guards are pure; the --force path is tested against a fake adb shell (monkeypatched),
so the whole tool is exercised without a device, the way test_integra_recon.py exercises its tool.
"""

import importlib.util
import os

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "integra_bringup", os.path.join(REPO, "tools", "recon", "integra_bringup.py"))
ib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ib)


# ----------------------------------------------------------------------------------------- the plan is valid
def test_validate_plan_passes():
    ib.validate_plan()                       # every readonly cmd passes the guard; placeholders carry no cmd


def test_the_bringup_arc_is_the_g3_structure_in_order():
    names = [s["name"] for s in ib.BRINGUP_STEPS]
    assert names == ["model_gate", "firmware", "service_mode", "radio_inventory",
                     "radio_reload", "radio_hook", "sample_read", "restore"]


def test_readonly_steps_are_exactly_the_three_discovery_probes():
    assert ib.READONLY_STEPS == ["model_gate", "firmware", "radio_inventory"]
    assert ib.PLACEHOLDER_STEPS == ["service_mode", "radio_reload", "radio_hook", "sample_read", "restore"]


def test_every_readonly_step_command_passes_the_guard():
    for step in ib.BRINGUP_STEPS:
        if step["kind"] == "readonly":
            ib.on_device_guard(step["cmd"])          # raises SystemExit if not read-only
        else:
            assert step["kind"] == "placeholder" and step.get("cmd") is None


def test_radio_steps_are_marked_placeholders_not_guesses():
    # The Integra radio chip is unknown, so the radio reload / hook / sample-read steps must be placeholders.
    for name in ("service_mode", "radio_reload", "radio_hook", "sample_read", "restore"):
        step = next(s for s in ib.BRINGUP_STEPS if s["name"] == name)
        assert step["kind"] == "placeholder"
        assert "DISCOVER ON BENCH" in step["integra"] or "depends on" in step["integra"]


# ----------------------------------------------------------------------------------------- the guard
@pytest.mark.parametrize("bad", [
    "rm -rf /vendor", "reboot", "setprop sys.usb.config adb", "mount -o remount,rw /vendor",
    "cat /proc/cpuinfo > /data/x", "getprop; reboot", "ls /vendor | sh", "cat $(echo /dev/mem)",
    "ls && reboot", "sha256sum `reboot`", "getprop ro.product.device\nreboot",
])
def test_guard_refuses_writes_and_chaining(bad):
    with pytest.raises(SystemExit):
        ib.on_device_guard(bad)


@pytest.mark.parametrize("good", [
    "getprop ro.product.device", "getprop ro.build.display.id",
    "ls -la /vendor/modem_firmware", "sha256sum /vendor/modem_firmware/x.img", "cat /proc/device-tree/model",
])
def test_guard_accepts_the_readonly_verbs(good):
    ib.on_device_guard(good)                # must not raise


# ----------------------------------------------------------------------------------------- identity gate
@pytest.mark.parametrize("device,verdict", [
    ("e3t_zv901", "integra"),
    ("zv901", "integra"),
    ("e3t_zv902", "not-integra"),           # Goggles 3
    ("e3t_zv900", "not-integra"),           # Goggles 2
    ("zv300", "not-integra"),               # N3
    ("bootrom", "bootrom-mode"),
])
def test_identity_gate(device, verdict):
    assert ib.identify(device)["verdict"] == verdict


def test_shared_platform_name_alone_is_unverified():
    # 'e3t' is a platform name shared by several goggles; it must never be read as "Integra" on its own.
    assert ib.identify("e3t-ABC123")["verdict"] == "unverified"
    assert ib.identify("")["verdict"] == "unverified"


# ----------------------------------------------------------------------------------------- dry / default run
def test_dry_run_prints_the_plan_and_runs_nothing(monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError(f"a subprocess was started during --dry-run: {a!r}")
    monkeypatch.setattr(ib, "_adb_shell", boom)
    assert ib.main(["--dry-run"]) == 0
    text = capsys.readouterr().out
    assert "model_gate" in text and "PLACEHOLDER" in text
    assert "nothing was read or run" in text


def test_default_run_is_the_safe_dry_default(monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError(f"a subprocess was started during the default run: {a!r}")
    monkeypatch.setattr(ib, "_adb_shell", boom)
    assert ib.main([]) == 0
    assert "safe default: nothing was read or run" in capsys.readouterr().out


def test_force_without_serial_is_refused(capsys):
    assert ib.main(["--force"]) == 64
    assert "--force needs --serial" in capsys.readouterr().out


# ----------------------------------------------------------------------------------------- --force path
def _fake_adb(model_text, calls):
    def fake(serial, cmd, adb="adb", timeout=30):
        calls.append(cmd)
        ib.on_device_guard(cmd)              # the fake also enforces the guard, like the real one
        if "ro.product.device" in cmd:
            return model_text + "\n"
        return "fake-device-output\n"
    return fake


def test_force_runs_only_the_readonly_steps_and_stops(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(ib, "_adb_shell", _fake_adb("e3t_zv901", calls))
    monkeypatch.setattr(ib.shutil, "which", lambda name: "/usr/bin/adb")
    assert ib.main(["--force", "--serial", "SYNTHSERIAL"]) == 0
    # exactly the three read-only probes, in plan order; no placeholder step was ever run
    assert calls == ["getprop ro.product.device", "getprop ro.build.display.id", "ls -la /vendor/modem_firmware"]
    text = capsys.readouterr().out
    assert "wrote nothing" in text
    for name in ib.PLACEHOLDER_STEPS:
        assert name in text                  # the tool tells the operator what a bench run must discover


def test_force_refuses_a_non_integra_device(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(ib, "_adb_shell", _fake_adb("e3t_zv902", calls))   # a Goggles 3, not an Integra
    monkeypatch.setattr(ib.shutil, "which", lambda name: "/usr/bin/adb")
    assert ib.main(["--force", "--serial", "SYNTHSERIAL"]) == 2
    assert calls == ["getprop ro.product.device"]   # it stopped at the model gate, ran no further step
    assert "not a DJI Goggles Integra" in capsys.readouterr().out


def test_force_refuses_an_unverified_device(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(ib, "_adb_shell", _fake_adb("e3t-ABC123", calls))   # generic platform name only
    monkeypatch.setattr(ib.shutil, "which", lambda name: "/usr/bin/adb")
    assert ib.main(["--force", "--serial", "SYNTHSERIAL"]) == 2
    assert calls == ["getprop ro.product.device"]
    assert "does not carry zv901" in capsys.readouterr().out