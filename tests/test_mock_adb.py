# -*- coding: utf-8 -*-
"""Host tests for mock_adb.py and the step 1 reference traces (spec §12).

The mock answers the v0.1 bring-up from replies recorded in the repository (the
release/v0.1/dry/ files and the words recorded in s2_ap_bringup.py) and logs every argv
and LK console line to $MOCK_ADB_TRACE. These tests check both halves:

  * unit tests drive the mock directly and compare its answers with the recorded files;
  * the integration tests run the whole bring-up in-process (plain and mute-lock) against
    the mock and require it to finish with rc 0 and a trace byte-identical to the committed
    reference in release/v0.1/bringup/traces/. A mock that invented device words would
    fail the mute-lock read-back (the bring-up raises before the AP boot trigger), so the
    integration tests are also the negative control for "no invented replies".

Regenerate the references after an intentional bring-up change:
    ODJI_RECORD_TRACE=1 python -m pytest tests/test_mock_adb.py -v
"""

import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRINGUP = os.path.join(REPO, "release", "v0.1", "bringup")
DRY = os.path.join(REPO, "release", "v0.1", "dry")
MOCK = os.path.join(BRINGUP, "mock_adb.py")
TRACES = os.path.join(BRINGUP, "traces")
HOOK_SRC = os.path.join(BRINGUP, "hooks", "s2_ap_hook_g3_r9.bin")
HOOK_DST = os.path.join(BRINGUP, "s2_ap_hook_g3.bin")

RECORD = os.environ.get("ODJI_RECORD_TRACE") == "1"

# The bridge text only has to carry /dev/ttyS1 for the mock to enter LK console mode.
FAKE_BRIDGE = ("stty -F /dev/ttyS1 921600 raw -echo -iuclc; "
               "cat /dev/ttyS1 & PID=$!; "
               "while IFS= read -r line; do printf '%s\\r' \"$line\" > /dev/ttyS1; done")

_ORIG_POPEN = subprocess.Popen


class _MockAdbPopen(_ORIG_POPEN):
    """Redirect the bring-up's bare `adb` argv[0] to the mock script.

    Windows CreateProcess only appends .exe to a bare name, so a PATH shim would not
    resolve there; going through the interpreter works identically on every platform.
    Only argv[0] == "adb" is touched, so other tests are unaffected.
    """

    def __init__(self, args, *a, **kw):
        if isinstance(args, (list, tuple)) and args and args[0] == "adb":
            args = [sys.executable, MOCK] + list(args[1:])
        super().__init__(args, *a, **kw)


subprocess.Popen = _MockAdbPopen


def _run_mock(args, env=None, trace=None):
    e = dict(os.environ)
    if trace is not None:
        e["MOCK_ADB_TRACE"] = trace
    if env:
        e.update(env)
    p = subprocess.run([sys.executable, MOCK] + list(args),
                       capture_output=True, text=True, env=e)
    lines = []
    if trace is not None and os.path.exists(trace):
        with open(trace, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    return p.returncode, p.stdout, lines


def _dry_ping(mode):
    name = "bringup_mutelock.txt" if mode == "mutelock" else "bringup_plain.txt"
    prefix = "[+++] POST-SDRS_AGENT USB 3.0 PING OK: "
    with open(os.path.join(DRY, name), encoding="utf-8") as fh:
        for line in fh.read().splitlines():
            if line.startswith(prefix):
                return line[len(prefix):]
    raise AssertionError("no recorded PING line in " + name)


def _lk_session(cmds, trace=None):
    """Drive one LK console session; return the full stdout text."""
    e = dict(os.environ)
    if trace is not None:
        e["MOCK_ADB_TRACE"] = trace
    p = subprocess.Popen([sys.executable, MOCK, "-t", "1", "shell", FAKE_BRIDGE],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, bufsize=0, env=e)
    out, _ = p.communicate(("\n".join(cmds) + "\n").encode("ascii"))
    assert p.returncode == 0
    return out.decode("latin1")


def test_mock_adb_devices_answers_with_the_documented_placeholder():
    trace = os.path.join(tempfile.mkdtemp(), "t.trace")
    rc, out, lines = _run_mock(["devices", "-l"], trace=trace)
    assert rc == 0
    assert "List of devices attached" in out
    assert "product:e3t_zv902" in out and "transport_id:1" in out
    assert lines == ["adb devices -l"]


def test_mock_adb_ping_replays_the_recorded_dry_reply():
    for mode in ("plain", "mutelock"):
        env = {"ODJI_MUTELOCK": "1"} if mode == "mutelock" else {}
        rc, out, _ = _run_mock(["-t", "1", "shell", "/data/local/tmp/s2_usb3_ctl ping"],
                               env=env)
        assert rc == 0
        assert out == _dry_ping(mode) + "\n", mode


def test_mock_adb_lk_console_words_state_and_prompt():
    trace = os.path.join(tempfile.mkdtemp(), "t.trace")
    text = _lk_session([
        "",                          # the sync_prompt empty line
        "dw 0x894 8",                # the omc window: 0000a625 must be in it
        "dw 0x71047084 4",           # the l1c band-4 pre-patch check word
        "dw 0x7302a710 4",           # mute-lock word 1, stock
        "mw 0x7302a710 0x0a02f04f",  # write the patched word
        "dw 0x7302a710 4",           # read it back
        "mb 0x6110bcc9 0x57",        # a byte write: prompt only
    ], trace=trace)
    assert "0x00000894:" in text and "0000a625" in text
    assert "0a8009eb" in text
    assert "1a12ea4f" in text          # stock word, from dry/words_stock.txt
    assert text.count("0a02f04f") >= 1  # the patched word after the mw
    assert text.count("] ") >= 7        # every answer ends with the prompt
    with open(trace, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    assert lines[0].startswith("adb -t 1 shell ") and "ttyS1" in lines[0]
    assert "lk> dw 0x7302a710 4" in lines
    assert "lk> mw 0x7302a710 0x0a02f04f" in lines


def test_mock_adb_die_probe_answers_carry_the_recorded_success_tokens():
    rc, out, _ = _run_mock(["-t", "1", "shell",
                            "DIE_PROBE_ALLOW_SEND=1 /data/local/tmp/die_probe "
                            "/dev/bus/usb/001/002 brload /vendor/modem_firmware/sparrow2/bootarea.img"])
    assert rc == 0 and "brload OK" in out
    rc, out, _ = _run_mock(["-t", "1", "shell",
                            "DIE_PROBE_ALLOW_SEND=1 /data/local/tmp/die_probe "
                            "/dev/bus/usb/001/003 fbflash modem-pub_key "
                            "/vendor/modem_firmware/sparrow2/bootarea.img"])
    assert rc == 0 and "OKAY" in out and "flash:modem-pub_key" in out


def test_mock_adb_usb_enumeration_answers_are_the_documented_placeholders():
    rc, out, _ = _run_mock(["-t", "1", "shell",
                            'for d in /sys/bus/usb/devices/*; do [ -f "$d/idVendor" ] || continue; '
                            'v=$(cat "$d/idVendor" 2>/dev/null); p=$(cat "$d/idProduct" 2>/dev/null); '
                            'if [ "$v" = "2ca3" ] && [ "$p" = "0040" ]; then exit 0; fi; done'])
    assert rc == 0 and out.strip() == "/dev/bus/usb/001/002"
    rc, out, _ = _run_mock(["-t", "1", "shell",
                            "grep -l 1020 /sys/bus/usb/devices/*/idProduct 2>/dev/null || true"])
    assert rc == 0 and out.strip() == "/sys/bus/usb/devices/1-1/idProduct"
    rc, out, _ = _run_mock(["-t", "1", "shell",
                            "cat /sys/bus/usb/devices/1-1/speed 2>/dev/null || true"])
    assert rc == 0 and out.strip() == "5000"


def test_mock_adb_quiet_commands_stay_quiet_and_push_logs_the_basename():
    trace = os.path.join(tempfile.mkdtemp(), "t.trace")
    for cmd in ("setprop dji.sdrs_agent_service 0",
                "chmod 755 /data/local/tmp/s2_usb3_ctl",
                "echo 0 > /sys/class/gpio/gpio0/value 2>/dev/null || true"):
        rc, out, _ = _run_mock(["-t", "1", "shell", cmd])
        assert rc == 0 and out == "", cmd
    rc, out, lines = _run_mock(["-t", "1", "push", "/nowhere/s2_ap_hook.bin",
                                "/data/local/tmp/s2_ap_hook.bin"], trace=trace)
    assert rc == 0 and out == ""
    assert lines == ["adb -t 1 push s2_ap_hook.bin /data/local/tmp/s2_ap_hook.bin"]


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _ensure_hook():
    """The reference trace is pinned to the r9 hook (spec §9: every bring-up uses it);
    reset the gitignored build slot so copy_sz in the trace is reproducible.
    _run_bringup restores the slot's original state afterwards, so the test
    leaves no build artifact behind (the scanner's --all would BLOCK it)."""
    if not os.path.exists(HOOK_DST) or _sha256(HOOK_DST) != _sha256(HOOK_SRC):
        shutil.copy2(HOOK_SRC, HOOK_DST)


def _hook_state():
    """The build slot's original bytes (None = absent), for the restore in _run_bringup."""
    if os.path.exists(HOOK_DST):
        with open(HOOK_DST, "rb") as fh:
            return fh.read()
    return None


def _run_bringup(mode):
    """Run the whole bring-up in-process against the mock; return (rc, stdout, trace)."""
    hook_orig = _hook_state()
    _ensure_hook()
    saved = {k: os.environ.get(k) for k in ("ODJI_PRODUCT", "ODJI_MUTELOCK", "MOCK_ADB_TRACE")}
    tmp = tempfile.mkdtemp(prefix="odji-trace-")
    trace = os.path.join(tmp, "bringup.trace")
    try:
        os.environ["ODJI_PRODUCT"] = "e3t_zv902"
        if mode == "mutelock":
            os.environ["ODJI_MUTELOCK"] = "1"
        else:
            os.environ.pop("ODJI_MUTELOCK", None)
        os.environ["MOCK_ADB_TRACE"] = trace
        with open(trace, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("# odji mock-adb reference trace: %s bring-up\n"
                     % ("mute-lock" if mode == "mutelock" else "plain"))
            fh.write("# tool: mock_adb.py + s2_ap_bringup.py (ODJI_PRODUCT=e3t_zv902)\n")
        spec = importlib.util.spec_from_file_location("s2_ap_bringup",
                                                      os.path.join(BRINGUP, "s2_ap_bringup.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main()
        with open(trace, encoding="utf-8") as fh:
            return rc, buf.getvalue(), fh.read()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if hook_orig is None:
            if os.path.exists(HOOK_DST):
                os.remove(HOOK_DST)
        else:
            with open(HOOK_DST, "wb") as fh:
                fh.write(hook_orig)


def _check_trace(mode, generated):
    ref = os.path.join(TRACES, "bringup_%s.trace" % ("mutelock" if mode == "mutelock" else "plain"))
    if RECORD:
        os.makedirs(TRACES, exist_ok=True)
        with open(ref, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(generated)
        return
    assert os.path.exists(ref), "missing reference " + ref + "; run with ODJI_RECORD_TRACE=1"
    with open(ref, encoding="utf-8") as fh:
        want = fh.read()
    if generated != want:
        import difflib
        diff = "\n".join(difflib.unified_diff(want.splitlines(), generated.splitlines(),
                                              "committed", "generated", lineterm=""))
        raise AssertionError("trace differs from the committed reference:\n" + diff)


def test_bringup_plain_completes_and_matches_the_reference_trace():
    rc, out, trace = _run_bringup("plain")
    assert rc == 0, out[-2000:]
    assert "POST-SDRS_AGENT USB 3.0 PING OK" in out
    _check_trace("plain", trace)


def test_bringup_mutelock_completes_and_matches_the_reference_trace():
    rc, out, trace = _run_bringup("mutelock")
    assert rc == 0, out[-2000:]
    assert "MUTELOCK applied 5/5" in out
    _check_trace("mutelock", trace)


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted((k, v) for k, v in globals().items()
                           if k.startswith("test_") and callable(v)):
        try:
            fn()
            print("PASS", name)
        except AssertionError as exc:
            fails += 1
            print("FAIL", name, "->", exc)
        except Exception as exc:  # noqa: BLE001
            fails += 1
            print("ERROR", name, "->", repr(exc))
    print("\n%d test(s), %d failure(s)" % (len([1 for k in globals() if k.startswith("test_")]), fails))
    sys.exit(1 if fails else 0)