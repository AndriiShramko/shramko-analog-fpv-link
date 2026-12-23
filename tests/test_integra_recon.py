# -*- coding: utf-8 -*-
"""integra_recon.py (issue #74, medium): read-only, serials masked, identity-gated, no goggles needed.

Everything runs on the synthetic fixture in tests/fixtures/integra_recon/synthetic (made-up values).
"""

import importlib.util
import json
import os
import shutil
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(REPO, "tests", "fixtures", "integra_recon", "synthetic")
spec = importlib.util.spec_from_file_location("integra_recon", os.path.join(REPO, "tools", "recon", "integra_recon.py"))
ir = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ir)

SECRETS = ("SYNTH0SERIAL0001", "SYNTHPROPSERIAL42", "PHONESERIAL0123", "OTHERSERIAL0999",
           "PRIVATE-KEYBOARD-NAME", "5359-4e54-4845")


@pytest.fixture
def no_subprocess(monkeypatch):
    def boom(*a, **k):
        raise AssertionError(f"a subprocess was started: {a!r}")
    monkeypatch.setattr(subprocess, "run", boom)


def _fixture_copy(tmp_path):
    dst = tmp_path / "fx"
    shutil.copytree(FIXTURE, dst)
    return dst


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")


def _edit_sysfs(fx, change):
    p = fx / "linux-sysfs.json"
    tree = json.loads(p.read_text(encoding="utf-8"))
    change(tree)
    p.write_text(json.dumps(tree), encoding="utf-8")


def _all_output(out):
    return "".join(p.read_text(encoding="utf-8") for p in out.iterdir())


# ----------------------------------------------------------------------------------------- plan / guards
def test_dry_run_reads_and_runs_nothing(no_subprocess, tmp_path, capsys):
    assert ir.main(["--dry-run", "--out", str(tmp_path / "out")]) == 0
    assert not (tmp_path / "out").exists()
    text = capsys.readouterr().out
    assert "no known Integra shell path - see #74" in text
    assert "nothing was read or run" in text


def test_on_device_plan_is_read_only():
    for _, _, cmd in ir.ON_DEVICE_PLAN:
        ir.on_device_guard(cmd)


@pytest.mark.parametrize("bad", [
    "rm -rf /vendor", "reboot", "setprop sys.usb.config adb", "mount -o remount,rw /vendor",
    "cat /proc/cpuinfo > /data/x", "getprop; reboot", "ls /vendor | sh", "cat $(echo /dev/mem)",
    "ls && reboot", "sha256sum `reboot`",
])
def test_on_device_guard_refuses_writes_and_chaining(bad):
    with pytest.raises(SystemExit):
        ir.on_device_guard(bad)


@pytest.mark.parametrize("argv", [
    ["adb", "shell", "getprop"], ["adb", "reboot"], ["adb", "push", "x", "/data/x"], ["adb", "devices"],
    ["adb.exe", "shell", "id"], ["fastboot", "devices"], ["powershell", "-Command", "Remove-Item x"],
    ["system_profiler", "SPUSBDataType"], ["lsusb", "-v"],
])
def test_host_guard_refuses_anything_off_the_list(argv):
    with pytest.raises(SystemExit):
        ir._host_guard(argv)


def test_host_guard_accepts_the_fixed_commands():
    ir._host_guard(["/usr/bin/adb", "devices", "-l"])
    ir._host_guard([r"C:\platform-tools\adb.exe", "devices", "-l"])
    for prog, args in ir.HOST_COMMANDS.values():
        ir._host_guard([prog] + args)


def test_the_one_verified_integra_code_is_zv901():
    # ZV901 per Shramko Goggles Link (orchestrator/feedback.py IDENTITY_MODELS; its author ran the
    # bridge live on a real Integra); see docs/recon/integra-recon.md. A stock Integra shows on USB
    # as the generic `e3t-<serial>`, so this code only matches when a string carries it.
    assert ir.INTEGRA_CODES == {"zv901": "DJI Goggles Integra"}


# ----------------------------------------------------------------------------------------- fixture runs
@pytest.mark.parametrize("host", ["linux", "windows", "macos"])
def test_fixture_run_masks_every_identifier(no_subprocess, tmp_path, host):
    out = tmp_path / "out"
    assert ir.main(["--fixture", FIXTURE, "--host-os", host, "--out", str(out)]) == 0
    text = _all_output(out)
    for s in SECRETS:
        assert s not in text, f"{s} leaked into the {host} report"
    rep = json.loads((out / "integra-recon-report.json").read_text(encoding="utf-8"))
    a = rep["part_a_usb"]
    assert (a["device"]["vid"], a["device"]["pid"]) == ("2ca3", "0020")
    assert a["serial"] == "<masked>" and "serial" not in a["device"]
    assert a["identity"]["verdict"] == "unverified"
    assert any("e3t" in n for n in a["identity"]["notes"])


def test_fixture_report_content_linux(no_subprocess, tmp_path):
    out = tmp_path / "out"
    assert ir.main(["--fixture", FIXTURE, "--out", str(out), "--menu-model", "DJI Goggles Integra",
                    "--menu-firmware", "01.10.0000"]) == 0
    rep = json.loads((out / "integra-recon-report.json").read_text(encoding="utf-8"))
    kinds = [i["kind"] for i in rep["part_a_usb"]["device"]["interfaces"]]
    assert kinds == ["vendor-specific", "cdc-acm (virtual serial)", "cdc-data"]
    assert rep["part_a_usb"]["device"]["adb"]["listed"] is False
    assert rep["part_a_usb"]["non_dji_adb_devices_seen"] == 1
    assert rep["part_a_usb"]["identity"]["verdict"] == "integra-per-operator"
    assert rep["operator_reported"] == {"menu_model": "DJI Goggles Integra", "menu_firmware": "01.10.0000"}
    b = rep["part_b_on_device"]
    assert b["status"] == "parsed-recorded-outputs"
    assert b["firmware_props"]["ro.build.display.id"] == "SYNTHETIC.01.00.0000"
    assert [x["path"].rsplit("/", 1)[1] for x in b["radio_images"]] == ["synthetic_a.img", "synthetic_b.img"]
    assert all(len(x["sha256"]) == 64 for x in b["radio_images"])
    sums = (out / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    assert sums[0].endswith("tools/recon/integra_recon.py") and sums[1].endswith("integra-recon-report.json")
    assert sums[1].split()[0] == ir.sha256_file(str(out / "integra-recon-report.json"))


def test_without_recorded_part_b_it_says_why_and_stops(no_subprocess, tmp_path):
    fx = _fixture_copy(tmp_path)
    shutil.rmtree(fx / "on-device")
    out = tmp_path / "out"
    assert ir.main(["--fixture", str(fx), "--out", str(out)]) == 0
    b = json.loads((out / "integra-recon-report.json").read_text(encoding="utf-8"))["part_b_on_device"]
    assert b == {"status": "not-run", "reason": ir.NO_SHELL_MESSAGE}


# ----------------------------------------------------------------------------------------- identity gate
@pytest.mark.parametrize("product", ["DJI e3t_zv902", "SYNTHETIC zv900", "ZV300 goggles"])
def test_other_models_are_refused(no_subprocess, tmp_path, product):
    fx = _fixture_copy(tmp_path)
    _edit_sysfs(fx, lambda t: t["1-2"].update(product=product))
    out = tmp_path / "out"
    assert ir.main(["--fixture", str(fx), "--out", str(out)]) == 2
    assert not out.exists()
    assert ir.main(["--fixture", str(fx), "--out", str(out), "--force-model"]) == 0


def test_verified_integra_code_zv901_is_a_corroborating_hint(no_subprocess, tmp_path):
    # ZV901 is verified only from a DUML identity answer (ggl); this tool has no DUML read yet, so a
    # USB/adb string carrying zv901 is recorded as a corroborating hint, not a standalone "integra"
    # verdict (Canaill51's review, PR #271). Identification stays menu-based.
    fx = _fixture_copy(tmp_path)
    _edit_sysfs(fx, lambda t: t["1-2"].update(product="e3t_zv901"))
    out = tmp_path / "out"
    assert ir.main(["--fixture", str(fx), "--out", str(out)]) == 0
    rep = json.loads((out / "integra-recon-report.json").read_text(encoding="utf-8"))
    ident = rep["part_a_usb"]["identity"]
    assert ident["verdict"] == "unverified"
    assert any("zv901" in n for n in ident["notes"])


def test_menu_model_other_model_wins_over_a_zv901_usb_string(no_subprocess, tmp_path):
    # Canaill51's review (PR #271): a USB/adb string carrying zv901 must not stand up a conflicting
    # --menu-model. e3t_zv901 + menu "DJI Goggles 3" is refused as not-integra (the menu wins); the
    # zv901 string is kept as a corroborating note, not a verdict.
    fx = _fixture_copy(tmp_path)
    _edit_sysfs(fx, lambda t: t["1-2"].update(product="e3t_zv901"))
    out = tmp_path / "out"
    assert ir.main(["--fixture", str(fx), "--out", str(out), "--menu-model", "DJI Goggles 3"]) == 2
    assert not out.exists()
    assert ir.main(["--fixture", str(fx), "--out", str(out), "--menu-model", "DJI Goggles 3", "--force-model"]) == 0
    rep = json.loads((out / "integra-recon-report.json").read_text(encoding="utf-8"))
    ident = rep["part_a_usb"]["identity"]
    assert ident["verdict"] == "not-integra"
    assert ident["model_hint"] == "DJI Goggles 3"
    assert any("zv901" in n for n in ident.get("notes", []))


def test_adb_banner_naming_goggles3_is_refused(no_subprocess, tmp_path):
    fx = _fixture_copy(tmp_path)
    _write(fx / "adb-devices.txt", "List of devices attached\n"
           "SYNTH0SERIAL0001 device usb:1-2 product:e3t model:x device:e3t_zv902 transport_id:1")
    assert ir.main(["--fixture", str(fx), "--out", str(tmp_path / "out")]) == 2


def test_menu_model_other_than_integra_is_refused(no_subprocess, tmp_path):
    assert ir.main(["--fixture", FIXTURE, "--out", str(tmp_path / "o"), "--menu-model", "DJI Goggles 3"]) == 2


def test_recorded_props_naming_another_model_are_refused(no_subprocess, tmp_path):
    fx = _fixture_copy(tmp_path)
    _write(fx / "on-device" / "props.txt", "[ro.product.device]: [e3t_zv902]")
    assert ir.main(["--fixture", str(fx), "--out", str(tmp_path / "out")]) == 2


def test_bootrom_mode_is_refused(no_subprocess, tmp_path):
    fx = _fixture_copy(tmp_path)
    _edit_sysfs(fx, lambda t: t["1-2"].update(idProduct="0040"))
    assert ir.main(["--fixture", str(fx), "--out", str(tmp_path / "out")]) == 2


def test_force_model_does_not_override_bootrom_mode(no_subprocess, tmp_path):
    fx = _fixture_copy(tmp_path)
    _edit_sysfs(fx, lambda t: t["1-2"].update(idProduct="0040"))
    out = tmp_path / "out"
    assert ir.main(["--fixture", str(fx), "--out", str(out), "--force-model"]) == 2
    assert not out.exists()


def test_never_picks_the_first_of_several_dji_devices(no_subprocess, tmp_path, capsys):
    fx = _fixture_copy(tmp_path)
    _edit_sysfs(fx, lambda t: t.update({"1-5": dict(t["1-2"], serial="SECONDSYNTHSERIAL")}))
    out = tmp_path / "out"
    assert ir.main(["--fixture", str(fx), "--out", str(out)]) == 2
    listing = capsys.readouterr().out
    assert "--select '1-2'" in listing and "--select '1-5'" in listing
    assert "SECONDSYNTHSERIAL" not in listing
    assert not out.exists()
    assert ir.main(["--fixture", str(fx), "--out", str(out), "--select", "1-5"]) == 0
    rep = json.loads((out / "integra-recon-report.json").read_text(encoding="utf-8"))
    assert rep["part_a_usb"]["device"]["location"] == "1-5"
    assert rep["part_a_usb"]["other_dji_devices_seen"] == 1
    assert "SECONDSYNTHSERIAL" not in _all_output(out)


@pytest.mark.parametrize("host", ["linux", "windows", "macos"])
def test_unit_id_inside_the_product_name_is_masked(no_subprocess, tmp_path, host):
    # A real Integra reports its USB product as "e3t-<14-char unit id>", unrelated to the USB serial.
    fx = _fixture_copy(tmp_path)
    _edit_sysfs(fx, lambda t: t["1-2"].update(product="e3t-SYNTH9UNIT9ID9"))
    for name in ("windows-pnp.json", "macos-spusb.json"):
        p = fx / name
        p.write_text(p.read_text(encoding="utf-8").replace('"SYNTHETIC e3t"', '"e3t-SYNTH9UNIT9ID9"'),
                     encoding="utf-8")
    out = tmp_path / "out"
    assert ir.main(["--fixture", str(fx), "--host-os", host, "--out", str(out)]) == 0
    text = _all_output(out)
    assert "SYNTH9UNIT9ID9" not in text
    assert "e3t-<unit-id masked, 14 chars>" in text


def test_plain_words_are_not_masked():
    m = ir.Masker()
    for s in ("RNDIS Communications Control", "Mass Storage", "BULK Interface", "SYNTHETIC vendor bulk"):
        m.add_embedded(s)
    assert m.text("RNDIS Communications Control") == "RNDIS Communications Control"


def test_no_dji_device(no_subprocess, tmp_path):
    fx = _fixture_copy(tmp_path)
    _edit_sysfs(fx, lambda t: t.pop("1-2"))
    assert ir.main(["--fixture", str(fx), "--out", str(tmp_path / "out")]) == 3


# ----------------------------------------------------------------------------------------- live path
@pytest.mark.skipif(os.name == "nt", reason="sysfs entry names hold ':', which Windows forbids in file names")
def test_live_run_only_ever_lists_adb_devices(monkeypatch, tmp_path):
    """A live Linux run reads sysfs and may call `adb devices -l`; nothing else, never `adb shell`."""
    calls = []

    class Res:
        stdout = "List of devices attached\n"

    def fake_run(argv, **kw):
        calls.append(list(argv))
        return Res()

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/adb")
    tree = json.loads(open(os.path.join(FIXTURE, "linux-sysfs.json"), encoding="utf-8").read())
    for name, attrs in tree.items():                   # materialise a real directory tree for SysfsDir
        for attr, value in attrs.items():
            _write(tmp_path / "sys" / name / attr, value)
    monkeypatch.setattr(ir, "LINUX_SYSFS_ROOT", str(tmp_path / "sys"))
    assert ir.main(["--host-os", "linux", "--out", str(tmp_path / "out")]) == 0
    assert calls == [["/usr/bin/adb", "devices", "-l"]]
    rep = json.loads((tmp_path / "out" / "integra-recon-report.json").read_text(encoding="utf-8"))
    assert rep["part_b_on_device"]["status"] == "not-run"


def test_live_windows_run_only_runs_the_two_fixed_queries(monkeypatch, tmp_path):
    calls = []
    pnp = open(os.path.join(FIXTURE, "windows-pnp.json"), encoding="utf-8").read()

    class Res:
        def __init__(self, out):
            self.stdout = out

    def fake_run(argv, **kw):
        calls.append(list(argv))
        return Res(pnp if argv[0] == "powershell" else "List of devices attached\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(shutil, "which", lambda name: r"C:\pt\adb.exe")
    out = tmp_path / "out"
    assert ir.main(["--host-os", "windows", "--out", str(out)]) == 0
    assert calls == [["powershell"] + ir.HOST_COMMANDS["windows"][1], [r"C:\pt\adb.exe", "devices", "-l"]]
    assert all("shell" not in c for c in calls)
    for s in SECRETS:
        assert s not in _all_output(out)


# ----------------------------------------------------------------------------------------- parsers
def test_windows_single_object_json_and_generated_ids():
    m = ir.Masker()
    one = json.dumps({"InstanceId": "USB\\VID_2CA3&PID_0020\\6&1a2b3c&0&2", "LocationInfo": "Port_#0001.Hub_#0002",
                      "BusReportedDeviceDesc": "x", "ContainerId": ""})
    devs = ir.windows_pnp_devices(one, m)
    assert len(devs) == 1 and devs[0]["serial"] == ""       # Windows-made id, not a serial
    assert ir.windows_pnp_devices("", m) == []


def test_iface_kind_table():
    assert ir.iface_kind("ff", "42", "01") == "adb"
    assert ir.iface_kind("FF", "42", "3") == "fastboot"
    assert ir.iface_kind("08", "06", "50") == "mass-storage"
    assert ir.iface_kind("dc", "00", "00") == "other"
