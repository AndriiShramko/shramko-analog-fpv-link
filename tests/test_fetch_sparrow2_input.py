# -*- coding: utf-8 -*-
"""Input-handling tests for tools/fetch_sparrow2/fetch_sparrow2.py (issue #356).

Covers, one case per requirement:
  * a --targets entry must be ONE plain file name (ASCII letters, digits, '.',
    '_', '-', not starting with '.'); anything else is ap.error, exit code 2,
    before the first call to the goggles;
  * _guard refuses ';', '&', '|', '<', '>', '$', a backtick or a line break,
    while every command the tool itself sends (including its own trailing
    " 2>/dev/null") stays accepted;
  * when getprop fails or answers nothing, ONE line says the goggles did not
    answer (no more "device model is '[stderr]'");
  * a file that was not copied gets no line in sha256sums.txt.

Nothing is started: fs2.run_adb is replaced by a recording stand-in, and
subprocess.run / subprocess.Popen are replaced by raisers, so any attempt to
start a real process (adb or anything else) fails the test. No goggles needed.
Runs under pytest and under plain `python3 tests/test_fetch_sparrow2_input.py`.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "fetch_sparrow2", os.path.join(REPO, "tools", "fetch_sparrow2", "fetch_sparrow2.py")
)
fs2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs2)


class StandInAdb:
    """Stand-in for fs2.run_adb: records every call, answers from canned data,
    starts nothing. Anything the test did not plan raises AssertionError."""

    def __init__(self, responder):
        self.calls = []
        self.responder = responder

    def __call__(self, adb, serial, argv_tail, timeout=180):
        self.calls.append([str(a) for a in argv_tail])
        return self.responder(list(argv_tail))


def _completed(returncode, stdout="", stderr=""):
    return subprocess.CompletedProcess(
        args=["adb"], returncode=returncode, stdout=stdout, stderr=stderr
    )


def _never(argv_tail):
    raise AssertionError(f"adb was called with {argv_tail!r}")


@contextlib.contextmanager
def stand_in(responder):
    """Install the stand-in plus process-start raisers around one test body."""
    fake = StandInAdb(responder)

    def boom(*args, **kwargs):
        raise AssertionError("the tool tried to start a real process")

    saved = (fs2.run_adb, subprocess.run, subprocess.Popen, fs2.shutil.which, sys.argv)
    fs2.run_adb = fake
    subprocess.run = boom
    subprocess.Popen = boom
    fs2.shutil.which = lambda name: name
    try:
        yield fake
    finally:
        (fs2.run_adb, subprocess.run, subprocess.Popen, fs2.shutil.which, sys.argv) = saved


def _exit_of(fn):
    """Run fn(); return its SystemExit (fail the test if it does not exit)."""
    try:
        fn()
    except SystemExit as exc:
        return exc
    raise AssertionError("expected SystemExit; the tool ran on")


# Every entry has at least one comma-piece that is not one plain file name.
BAD_TARGETS = [
    "../../../x.bin",       # issue example: would write outside --out
    "cp.img;id",            # issue example: second command for the goggles
    "cp.img,",              # issue example: empty name = whole folder
    "cp.img, ../../../x.bin",  # issue example, second entry
    ".",
    "..",
    ".hidden",
    "sub/dir.img",
    "/abs.img",
    "cp.img|tee x",
    "cp.img>out",
    "cp.img < in",
    "$(id).img",
    "cp`id`.img",
    "cp.img&&reboot",
    "cp.img\nrm x",         # embedded line break survives .strip()
    "cp img",               # space
    " ",                    # strips to the empty name
    "cp-\u00fc.img",        # non-ASCII letter: names are plain ASCII only
    "\u0441p.img",          # Cyrillic confusable for 'c'
]


def test_target_name_rule():
    # The tool's own defaults must stay valid, plus any plain file name.
    for good in fs2.DEFAULT_TARGETS + ["a-b_c.d", "A1", "x"]:
        assert fs2._is_target_name(good), good
    # fullmatch: a trailing newline alone must already fail.
    for bad in ["", ".", "..", ".hidden", "cp.img\n", "cp.img\nrm x", "a/b",
                "cp.img ", ";", "cp.img;id", "cp-\u00fc.img", "\u0441p.img"]:
        assert not fs2._is_target_name(bad), repr(bad)


def test_bad_targets_exit_2_before_any_adb_call():
    for value in BAD_TARGETS:
        with tempfile.TemporaryDirectory() as tmp:
            with stand_in(_never) as fake:
                sys.argv = ["fetch_sparrow2.py", "--serial", "TESTSERIAL",
                            "--out", os.path.join(tmp, "out"), "--targets", value]
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    exc = _exit_of(fs2.main)
            assert exc.code == 2, f"--targets {value!r}: exit code {exc.code!r}, expected 2"
            assert "--targets" in err.getvalue(), f"--targets {value!r}: {err.getvalue()!r}"
            assert fake.calls == [], f"--targets {value!r}: adb was called: {fake.calls}"


def test_bad_target_rejected_in_dry_run_too():
    with tempfile.TemporaryDirectory() as tmp:
        with stand_in(_never) as fake:
            sys.argv = ["fetch_sparrow2.py", "--dry-run",
                        "--out", os.path.join(tmp, "out"), "--targets", "cp.img;id"]
            with contextlib.redirect_stderr(io.StringIO()):
                exc = _exit_of(fs2.main)
        assert exc.code == 2
        assert fake.calls == []


GUARD_BAD = [
    "sha256sum /vendor/x; id",              # second command after ';'
    "getprop ro.product.device && reboot",  # '&&'
    "getprop ro.product.device & reboot",   # '&'
    "ls /data | sh",                        # single '|'
    "ls /data || reboot",                   # any '|' is refused
    "sha256sum x < /data/y",                # '<'
    "sha256sum x > /data/y",                # '>'
    "getprop $(id)",                        # '$'
    "sha256sum `id` x",                     # backtick
    "sha256sum x\nreboot",                  # line break
    "sha256sum x\rreboot",                  # carriage return
    "sha256sum x 2>/dev/null; id",          # metacharacter after the own redirect
    "ls /data || cat /proc/version",        # "||" is chaining too, even between read-only verbs
    "cat a || sha256sum b",
    "",                                     # empty command
    "reboot",                               # first token not allowed (kept behaviour)
]


def test_guard_refuses_metacharacters():
    for cmd in GUARD_BAD:
        try:
            fs2._guard(cmd)
        except SystemExit:
            continue
        raise AssertionError(f"guard accepted {cmd!r}")


def test_guard_accepts_every_command_the_tool_sends():
    fs2._guard("getprop ro.product.device")            # device_model()
    fs2._guard(fs2.hash_cmd(fs2.DEFAULT_TARGETS))      # device_hashes(), own " 2>/dev/null"
    fs2._guard(fs2.hash_cmd(["cp.img", "a-b_c.bin"]))  # any validated --targets set


def test_shell_sends_its_own_commands_through_the_stand_in():
    with stand_in(lambda tail: _completed(0, "e3t_zv902\n")) as fake:
        assert fs2.shell("adb", "TESTSERIAL", "getprop ro.product.device") == "e3t_zv902\n"
        fs2.shell("adb", "TESTSERIAL", fs2.hash_cmd(fs2.DEFAULT_TARGETS))
    assert fake.calls == [["shell", "getprop ro.product.device"],
                          ["shell", fs2.hash_cmd(fs2.DEFAULT_TARGETS)]]


GETPROP_NO_ANSWER = [
    (1, "", "error: no devices/emulators found\n"),  # nobody answered (adb error)
    (0, "", ""),                                     # answered with nothing
    (0, "   \n", ""),                                # answered with blanks
]


def test_getprop_failure_says_the_goggles_did_not_answer():
    for rc, out, err in GETPROP_NO_ANSWER:
        def responder(argv_tail, rc=rc, out=out, err=err):
            if argv_tail[0] == "shell" and argv_tail[1].startswith("getprop"):
                return _completed(rc, out, err)
            raise AssertionError(f"adb was called with {argv_tail!r}")

        with tempfile.TemporaryDirectory() as tmp:
            with stand_in(responder) as fake:
                sys.argv = ["fetch_sparrow2.py", "--serial", "TESTSERIAL",
                            "--out", os.path.join(tmp, "out")]
                exc = _exit_of(fs2.main)
            msg = str(exc.code)
            assert "did not answer" in msg, msg
            assert "\n" not in msg, msg                     # one line
            assert "[stderr]" not in msg, msg               # old misleading wording
            assert "not Goggles 3" not in msg, msg
            assert fake.calls == [["shell", "getprop ro.product.device"]]


CP_BYTES = b"fake-cp-image-bytes"
CP_SHA = hashlib.sha256(CP_BYTES).hexdigest()


def test_failed_copy_gets_no_sha256sums_line():
    def responder(argv_tail):
        verb = argv_tail[0]
        if verb == "shell" and argv_tail[1].startswith("getprop"):
            return _completed(0, "e3t_zv902\n")
        if verb == "shell" and argv_tail[1].startswith("sha256sum"):
            return _completed(
                1,
                f"{CP_SHA}  {fs2.DEVICE_DIR}/cp.img\n",
                f"sha256sum: {fs2.DEVICE_DIR}/missing.img: No such file or directory\n",
            )
        if verb == "pull":
            src, dest = argv_tail[1], argv_tail[2]
            if src == f"{fs2.DEVICE_DIR}/cp.img":
                with open(dest, "wb") as fh:
                    fh.write(CP_BYTES)
                return _completed(0, "1 file pulled\n")
            return _completed(1, "", "adb: error: remote object does not exist\n")
        raise AssertionError(f"adb was called with {argv_tail!r}")

    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out")
        with stand_in(responder) as fake:
            sys.argv = ["fetch_sparrow2.py", "--serial", "TESTSERIAL", "--out", out,
                        "--targets", "cp.img,missing.img"]
            rc = fs2.main()
        assert rc == 1  # missing.img was not verified against the device

        with open(os.path.join(out, "sha256sums.txt"), encoding="utf-8") as fh:
            sums = fh.read()
        assert sums == f"{CP_SHA}  cp.img\n"  # only the copied file, checksum present
        assert "missing.img" not in sums      # no line without a checksum

        with open(os.path.join(out, "manifest.json"), encoding="utf-8") as fh:
            manifest = json.load(fh)
        by_name = {e["name"]: e for e in manifest["files"]}
        assert by_name["cp.img"]["pull_ok"] and by_name["cp.img"]["match"]
        assert not by_name["missing.img"]["pull_ok"]
        assert manifest["model"] == "e3t_zv902"

        # Everything went through the stand-in, and every path stayed inside --out.
        assert [c[0] for c in fake.calls] == ["shell", "shell", "pull", "pull"]
        assert fake.calls[0][1].startswith("getprop")
        assert fake.calls[1][1].startswith("sha256sum ")
        assert fake.calls[1][1].endswith(" 2>/dev/null")
        for c in fake.calls[2:]:
            assert c[1].startswith(fs2.DEVICE_DIR + "/")
            assert os.path.dirname(c[2]) == out


if __name__ == "__main__":
    test_target_name_rule()
    test_bad_targets_exit_2_before_any_adb_call()
    test_bad_target_rejected_in_dry_run_too()
    test_guard_refuses_metacharacters()
    test_guard_accepts_every_command_the_tool_sends()
    test_shell_sends_its_own_commands_through_the_stand_in()
    test_getprop_failure_says_the_goggles_did_not_answer()
    test_failed_copy_gets_no_sha256sums_line()
    print("OK")
