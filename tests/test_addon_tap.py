# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs the TinkerGlass receiver with our add-on on a PC: on a made recording in place of the radio, and with a stand-in
for the goggles' display. Linux and gcc only (memfd, unix sockets); elsewhere it is skipped and says so.

- the pictures for the panel are the original's, byte for byte: with nobody connected, with a reader, with one that hangs,
  with one that is killed, with one that writes rubbish over the shared memory, when another program has the socket's name,
  and on a kernel without memfd or sealing;
- a reader gets every field, whole and in order, also when the receiver itself is too slow to show them all, and its lines
  are those the scaler was given;
- a reader can neither write to the memory nor cut it, there is one at a time, and a foreign user is not let in;
- the channel menu during a search.

Each of these has a negative control: a receiver that was broken on purpose has to fail the same check.

Run: python3 -X utf8 -I -m pytest -q tests/test_addon_tap.py   (or, without pytest: python3 -X utf8 -I tests/test_addon_tap.py)
"""
import concurrent.futures
import importlib.util
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("test_addon", HERE / "test_addon.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
port, skip, Temp = base.port, base.skip, base.Temp

NOT_HERE = ("view/screen.c", "view/load.c", "view/gfsk.c")      # they need the goggles: goggles_fake.c stands in
SHOWN = 200                                                     # pictures that are compared, at least
COPY = "    memcpy(V.f->y[V.lines], D.out_y[V.lines], n * FIELD_W);\n"     # view.c: the scaler gets new lines
_made = {}


def sh(*cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
    text = r.stdout.decode("utf-8", "replace")
    assert r.returncode == 0, "%s: exit code %d\n%s" % (" ".join(map(str, cmd))[-200:], r.returncode, text[-3000:])
    return text


class Lab:
    """Receivers built from one tree, each in a folder of its own, and the recordings."""

    def __init__(self, tmp):
        self.tmp = tmp
        addon, files, _ = base.pinned()
        self.tree, self.plain, self.sdk = tmp / "mod", tmp / "plain", tmp / "sdk"
        for d in (self.tree, self.plain, self.sdk):
            d.mkdir()
        port.write_files(self.plain, files)
        port.make(addon, files, self.tree, port.choose(addon, "menu,record,tap"), addon.pin["receiver"], base.quiet)
        port.make_sdk(addon, self.sdk, [], addon.pin["receiver"], True)
        for t in (self.tree, self.plain):
            shutil.copytree(base.ADDON / "test", t / "shramko_test")
        for name in ("make_recording", "tap_reader", "tap_unit"):
            sh("gcc", "-O2", "-std=gnu11", "-Wall", "-Wextra", "-Wno-unused-function", "-DCVBS_OUT_YUV", "-I", self.sdk, "-I", self.tree / "gen", "-o", tmp / name,
               self.tree / "shramko_test" / (name + ".c"), "-lm", "-lpthread")
        self.objects = {}
        self.name = "shramko-addon-test-%d" % os.getpid()       # not the real one: another test on this PC may use that
        self.original = self.receiver("original", tree=self.plain)
        self.ours = self.receiver("ours")
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda a: sh(tmp / "make_recording", *a), ((tmp / "ntsc", "ntsc", 5, 170, 200), (tmp / "pal", "pal", 4))))

    def obj(self, src, tree, defines=()):
        """One object, compiled once for a tree."""
        key = (src, str(tree), tuple(defines))
        if key not in self.objects:
            o = self.tmp / ("o%d.o" % len(self.objects))
            self.objects[key] = o
            sh("gcc", "-O2", "-std=gnu11", "-w", "-DCVBS_OUT_YUV", *["-D" + d for d in defines], "-I", self.sdk, "-I", tree / "gen", "-c", "-o", o, tree / src)
        return self.objects[key]

    def receiver(self, name, tree=None, edit=None, defines=()):
        """analog_view for this PC. edit: (file, old, new), a receiver broken on purpose."""
        tree = whole = tree or self.tree
        if edit:
            broken = self.tmp / ("tree-" + name)
            shutil.copytree(tree, broken)
            for file, old, new in edit:
                text = (broken / file).read_text("utf-8")
                assert text.count(old) == 1, "%s: %r is there %d times" % (file, old, text.count(old))
                (broken / file).write_text(text.replace(old, new), "utf-8")
            tree = broken
        src = [p.relative_to(tree).as_posix() for p in sorted((tree / "view").glob("*.c"))] + ["capture.c", "shramko_test/goggles_fake.c"]
        defines = tuple(defines) + ('SHRAMKO_TAP_NAME="%s"' % self.name,)
        changed = {file for file, _, _ in edit or ()}
        assert not any(f.endswith(".h") for f in changed), "a changed header: every object that includes it would have to be made again"
        objects = [self.obj(s, tree if s in changed else whole, defines if "shramko_tap.c" in s else ()) for s in src if s not in NOT_HERE]
        sh("gcc", "-o", self.tmp / name, *objects, "-ldl", "-lm", "-lpthread")
        return self.tmp / name


def lab():
    if not _made:
        if not sys.platform.startswith("linux"):
            skip("needs Linux (memfd, unix sockets); here it is %s" % sys.platform)
        if not shutil.which("gcc"):
            skip("needs gcc")
        import atexit
        t = Temp()
        _made["tmp"] = t
        _made["lab"] = Lab(t.__enter__())
        atexit.register(t.__exit__)
    return _made["lab"]


class Run:
    """A receiver that plays a recording for some seconds."""
    count = 0

    def __init__(self, program, recording="ntsc", seconds=4, **env):
        Run.count += 1
        self.dir = lab().tmp / ("run%d" % Run.count)
        self.dir.mkdir(mode=0o700)
        self.log = open(self.dir / "log", "wb")
        self.p = subprocess.Popen([str(program), "-r", str(lab().tmp / recording), "-t", str(seconds)], stdout=self.log, stderr=subprocess.STDOUT,
                                  env=dict(os.environ, TG_RUN_ROOT=str(self.dir), SHRAMKO_FRAMES=str(self.dir / "frames"), **env))

    def wait_door(self):
        end = time.time() + 5
        while "@" + lab().name not in Path("/proc/net/unix").read_text().split():
            assert time.time() < end and self.p.poll() is None, "no socket: " + self.said()
            time.sleep(0.01)
        time.sleep(0.05)
        return self

    def reader(self, *what, **kw):
        return subprocess.Popen([str(lab().tmp / "tap_reader"), lab().name, *map(str, what)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)

    def read(self, n, *file):
        r = self.reader("read", n, *file)
        text = r.communicate(timeout=60)[0].decode()
        assert r.returncode == 0, "the reader: %s\nthe receiver: %s" % (text, self.said())
        return {k: int(v) for k, v in (l.split() for l in text.splitlines())}

    def said(self):
        return (self.dir / "log").read_text("utf-8", "replace")

    def end(self):
        """(exit code, pictures, what it said)"""
        code = self.p.wait(timeout=60)
        self.log.close()
        frames = (self.dir / "frames").read_text().split() if (self.dir / "frames").exists() else []
        return code, frames, self.said()


def late(text):
    return sum(int(n) for n in re.findall(r"\blate (\d+)", text))


def pictures(name, program, during=None, tries=12):
    """(the pictures of a run in which nothing was lost, what the receiver said). The original mixes each picture with the
    one before, so after one lost field all that follow are others: under load it differs from itself. It counts what it
    loses and says so every 2 s: only pictures such a line speaks for are taken, and only if every count in it is 0."""
    for _ in range(tries):
        run = Run(program, seconds=5)
        try:
            if during:
                during(run)
        finally:
            code, frames, said = run.end()
        assert code == 0, "%s: exit code %d: %s" % (name, code, said)
        lines = [s for s in said.splitlines() if " fields/s" in s]
        lost = [int(n) for s in lines for n in re.findall(r"(?:ring overruns|restarts|no buffer|late|display skipped|errors) (\d+)", s)]
        assert len(lost) == 6 * len(lines), "the receiver counts something else by now: %s" % lines
        if not any(lost) and all("| lost 0.00%" in s for s in lines):
            covered = int(sum(2 * float(re.search(r"shown ([0-9.]+)/s", s).group(1)) for s in lines)) - 2
            assert covered > SHOWN, "%s: %d pictures, %s" % (name, covered, said)
            return frames[:covered], said
    skip("this PC is too busy: the receiver lost fields in every one of %d runs of %s" % (tries, name))


# ---- what the pilot sees ----------------------------------------------------------------------------------------------------------

def reads(run):
    assert run.wait_door().read(120)["fields"] == 120


def hangs(run):
    r = run.wait_door().reader("hold")
    assert r.stdout.readline() == b"in\n"
    os.kill(r.pid, signal.SIGSTOP)
    run.p.wait(timeout=60)
    r.kill()
    r.wait()


def is_killed(run):
    r = run.wait_door().reader("read", 1000)
    time.sleep(1)
    r.kill()
    r.wait()
    time.sleep(0.1)
    assert run.read(60)["fields"] == 60, "the next reader"


def writes_rubbish(run):
    r = run.wait_door().reader("rubbish", 2)
    text = r.communicate(timeout=30)[0].decode()
    assert r.returncode == 0 and int(text.split()[1]) > 100, "it could not write: %d %s" % (r.returncode, text)
    time.sleep(0.1)
    got = run.read(40)
    assert got["fields"] == 40 and not got["mixed"], "the next reader gets a clean memory: %s" % got


def has_no_door(run):
    time.sleep(0.5)
    r = run.reader("hello")
    r.wait(timeout=20)
    assert r.returncode == 4, "it was let in"


def test_the_pictures_are_the_originals():
    l = lab()
    writable = ("SHRAMKO_TAP_NO_WRITE=0",)      # a kernel older than F_SEAL_FUTURE_WRITE
    jobs = {"original": (l.original, None), "nobody connected": (l.ours, None), "a reader": (l.ours, reads), "a hung reader": (l.ours, hangs),
            "a killed reader": (l.ours, is_killed), "a reader that writes rubbish": (l.receiver("writable", defines=writable), writes_rubbish),
            "no memfd": (l.receiver("no_memfd", defines=("SHRAMKO_TAP_MEMFD=99999",)), has_no_door),
            "no sealing": (l.receiver("no_seal", defines=("SHRAMKO_TAP_SEAL=99999",)), has_no_door)}
    got = {n: pictures(n, *jobs[n]) for n in jobs}      # one at a time
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as other:
        other.bind("\0" + l.name)
        got["the name is taken"] = pictures("the name is taken", l.ours)
    want = got["original"][0]
    assert len(set(want[:SHOWN])) > SHOWN - 5, "the recording does not move: the comparison would say nothing"
    for name, (frames, _) in got.items():
        n = min(len(want), len(frames))
        first = next((i for i in range(n) if frames[i] != want[i]), None)
        assert first is None, "%s: picture %d of %d is another one" % (name, first, n)
        print("%s: %d pictures, each the original's byte for byte" % (name, n))
    for name, why in (("no memfd", "this kernel has no memfd_create"), ("no sealing", "this kernel cannot seal the memory's size"), ("the name is taken", "another program has its name")):
        assert "tap: off, %s; the video is not affected" % why in got[name][1], got[name][1]
    # the controls: one grey value changed in what the scaler gets is found; and a receiver that believes what stands in the
    # shared memory is brought down by the rubbish
    bad = l.receiver("scribbles", edit=[("view/view.c", COPY, COPY + "    if (V.lines <= 100 && lines > 100) V.f->y[100][300] ^= 128;\n")])
    assert pictures("scribbles", bad)[0][:SHOWN] != want[:SHOWN], "a changed picture went unnoticed"
    bad = l.receiver("believes", defines=writable, edit=[("view/shramko_tap.c", "sizeof(far_tap_head) + (size_t)i * SLOT_BYTES);\n    const uint64_t one", "sizeof(far_tap_head) + (size_t)i * ((far_tap_head *)(void *)T.m)->slot_bytes);\n    const uint64_t one")])
    run = Run(bad, seconds=3)
    run.wait_door().reader("rubbish", 1).communicate(timeout=30)
    assert run.end()[0] in (-signal.SIGSEGV, -signal.SIGBUS), "rubbish in the memory did nothing to a receiver that believes it"


def reading(program, recording, n, tries=4, **env):
    """What the reader found. It can be late itself on a busy PC, by more than the three fields that are kept: again."""
    for _ in range(tries):
        run = Run(program, recording, **env)
        file = run.dir / "tapped"
        try:
            got = run.wait_door().read(n, file)
        finally:
            code, _, said = run.end()
        assert code == 0, said
        if not got["missed"]:
            break
    return got, said, run.dir


def test_a_slow_panel_loses_fields_but_the_reader_does_not():
    l = lab()
    # the control: inside of `if (V.f)` the reader would lose what the scaler does not take
    ours = "    V.f = NULL;\n    SHRAMKO_TAP_FIELD(D.out_y, V.fields, t_us, clear);  /* shramko-addon: tap.field */\n"
    bad = l.receiver("only_shown", edit=[("view/view.c", ours, "    if (V.f) SHRAMKO_TAP_FIELD(D.out_y, V.fields, t_us, clear);\n    V.f = NULL;\n")])
    for program, recording, lines in ((l.ours, "ntsc", 240), (l.ours, "pal", 288), (bad, "ntsc", 240)):
        got, said, _ = reading(program, recording, 100, SHRAMKO_SLOW="20")
        assert late(said) > 5, "the receiver kept up, so this says nothing: " + said
        fine = got["fields"] == 100 and not (got["missed"] or got["mixed"] or got["unread"] or got["steps_wrong"] or got["lines_wrong"])
        assert fine == (program != bad), "%s: %s" % (recording, got)
        if fine:
            assert got["lines"] == lines and got["clear"] == 100 and got["lower"] == 50 and not (got["same_half"] or got["order_wrong"] or got["late"]), got


def test_the_lines_are_those_the_scaler_gets():
    """At the end of a field D.out_y still holds all of it: what the reader gets is what view.c copied into V.f->y line by
    line, byte for byte. (Not V.f->y as it is at the end: by then the scaler has mixed its lines with the last frame's.)"""
    l = lab()
    look = [("view/view.c", COPY, COPY + "    { void shramko_given(int, const uint8_t *, size_t); shramko_given(V.lines, D.out_y[V.lines], n * FIELD_W); }\n"),
            ("view/view.c", "        V.f->t_us = t_us;\n", "        V.f->t_us = t_us;\n        { void shramko_whole(unsigned, const uint8_t *, int); shramko_whole(V.fields, V.f->y[0], V.f->h); }\n")]
    wrong = ("view/shramko_tap.c", "    memcpy(s + 1, out_y, (size_t)T.lines * SHRAMKO_TAP_WIDTH);\n", "    memcpy(s + 1, out_y, (size_t)T.lines * SHRAMKO_TAP_WIDTH);\n    ((uint8_t *)(s + 1))[200 * 640 + 7] ^= 1;\n")
    seen, bad = l.receiver("seen", edit=look), l.receiver("one_bit", edit=look + [wrong])
    for program, recording, slow, n in ((seen, "ntsc", "0", 200), (seen, "ntsc", "20", 150), (seen, "pal", "20", 120), (bad, "ntsc", "0", 100)):
        d = Run.count + 1
        where = l.tmp / ("run%d" % d)
        got, _, folder = reading(program, recording, n, tries=1, SHRAMKO_SLOW=slow, SHRAMKO_FIELDS=str(where / "given"))
        given, tapped = (dict(s.split() for s in (folder / f).read_text().splitlines()) for f in ("given", "tapped"))
        both = [k for k in tapped if k in given]
        differ = [k for k in both if given[k] != tapped[k]]
        assert len(tapped) == got["fields"] == n and len(both) > n * 2 // 3
        if program == bad:
            assert len(differ) == len(both), "one changed bit went unnoticed"
            continue
        assert not differ, "%s: %d of %d fields are not what the scaler got: %s" % (recording, len(differ), len(both), differ[:5])
        assert slow == "0" or len(both) < len(tapped), "no field was without a scaler's place, so this says less than it should"
        print("%s, slow %s: %d fields are the scaler's byte for byte, %d more the scaler did not take" % (recording, slow, len(both), len(tapped) - len(both)))


def test_a_reader_gets_everything():
    """Every field once, in order, all lines from the same field, noise told from picture, the time as the format wants it."""
    got, said, _ = reading(lab().ours, "ntsc", 200, SHRAMKO_PANEL="1")
    assert got["fields"] == 200 and not (got["missed"] or got["lines_wrong"] or got["order_wrong"] or got["unread"] or got["late"]), got
    assert 25 <= got["noisy"] <= 34 and got["clear"] + got["noisy"] == 200, got
    assert got["mixed"] <= 2 and got["steps_wrong"] <= 2, "only where the noise begins and ends: %s" % got
    assert 90 <= got["lower"] <= 110, got
    print("oldest field when it was read: %d us" % got["age_max_us"])


# ---- what a reader cannot do ------------------------------------------------------------------------------------------------------

def test_a_reader_cannot_write_or_cut():
    run = Run(lab().ours, seconds=3)
    r = run.wait_door().reader("attack")
    text = r.communicate(timeout=20)[0].decode()
    assert r.returncode == 0, text
    time.sleep(0.1)
    r = run.reader("rubbish", 1)
    r.wait(timeout=20)
    assert r.returncode == 3, "it could write"
    code, _, said = run.end()
    assert code == 0, said
    assert dict(l.split() for l in text.splitlines()) == {
        "write": "EBADF", "map_to_write": "EACCES", "mprotect": "EACCES", "cut": "EINVAL", "fewer_seals": "EPERM", "open_again": "DONE",
        "again_write": "EPERM", "again_map_to_write": "EPERM", "again_cut": "EPERM", "again_grow": "EPERM", "again_punch": "EPERM"}
    # the control: without the seals and with a descriptor that can write, a reader ends the receiver
    bad = lab().receiver("unsealed", edit=[
        ("view/shramko_tap.c", "    if (fcntl(fd, SHRAMKO_TAP_SEAL, F_SEAL_SHRINK | F_SEAL_GROW) < 0) goto out;\n    fcntl(fd, SHRAMKO_TAP_SEAL, SHRAMKO_TAP_NO_WRITE);\n    if (fcntl(fd, SHRAMKO_TAP_SEAL, F_SEAL_SEAL) < 0) goto out;\n", ""),
        ("view/shramko_tap.c", "ro = open(self, O_RDONLY | O_CLOEXEC);", "ro = open(self, O_RDWR | O_CLOEXEC);")])
    run = Run(bad, seconds=3)
    text = run.wait_door().reader("cut").communicate(timeout=20)[0].decode()
    code, _, said = run.end()
    assert "cut DONE" in text and code == -signal.SIGBUS, "exit code %d, %s" % (code, text)


def stranger_is_let_in(run):
    for d in (run.dir, lab().tmp):
        os.chmod(d, 0o755)
    r = run.reader("hello", user=65534, group=65534)
    r.wait(timeout=10)
    return r.returncode == 0


def test_who_is_let_in():
    run = Run(lab().ours, seconds=4).wait_door()
    held = run.reader("hold")
    assert held.stdout.readline() == b"in\n"
    second = run.reader("hello")
    second.wait(timeout=10)
    assert second.returncode == 4, "a second reader was let in"
    held.kill()
    held.wait()
    time.sleep(0.1)
    talker = run.reader("talk")
    assert talker.wait(timeout=10) == 0, "a reader that talks was kept"
    time.sleep(0.1)
    root = os.geteuid() == 0                    # another user needs another uid to come from
    if root:
        assert not stranger_is_let_in(run), "a foreign uid was let in"
    ours = run.reader("hello")
    ours.wait(timeout=10)
    assert ours.returncode == 0, "our own uid was sent away"
    code, _, said = run.end()
    assert code == 0, said
    if not root:
        print("not checked: a reader of another uid (this needs root)")
        return
    assert "tap: a reader of uid 65534 is refused" in said
    bad = lab().receiver("lets_all_in", edit=[("view/shramko_tap.c", " || who.uid != geteuid()", "")])
    run = Run(bad, seconds=2).wait_door()
    assert stranger_is_let_in(run), "the control: without our check it has to be let in, or this test says nothing"
    run.end()


def test_the_waiting_thread_is_not_real_time():
    run = Run(lab().ours, seconds=2).wait_door()
    threads = {}
    for t in Path("/proc/%d/task" % run.p.pid).iterdir():
        threads.setdefault((t / "comm").read_text().strip(), []).append(os.sched_getscheduler(int(t.name)))
    run.end()
    assert threads.get("shramko-tap") == [os.SCHED_OTHER], threads
    if os.geteuid() == 0:
        assert any(p == os.SCHED_FIFO for ps in threads.values() for p in ps), "nothing is real-time here, so this says nothing: %s" % threads


def test_the_decoder_only_rings():
    """The decoder's thread makes one system call for a field, the eventfd's write; the byte is sent by the other thread."""
    text = (base.ADDON / "src/shramko_tap.c").read_text("utf-8")
    mine = text[text.index("/* ---- the decoder's thread ---- */"):text.index("/* ---- the thread that keeps the door")]
    for word in ("send", "accept", "malloc", "fprintf", "pthread_", "poll(", "mmap", "->slot_bytes", "s->turn +"):
        assert word not in mine, "%s in the decoder's part" % word
    assert mine.count("write(") == 1


def test_the_writers_alone():
    assert "ok: 0 failures" in sh(lab().tmp / "tap_unit")


def test_time_of_the_copy():
    """Only told, not judged: this is a PC, the goggles are slower."""
    l = lab()
    run = Run(l.receiver("timed", defines=("SHRAMKO_TAP_TIMING",)))
    run.wait_door().read(200)
    said = run.end()[2]
    line = next(s for s in said.splitlines() if s.startswith("tap: ") and "us a field" in s)
    print(line)
    assert float(line.split()[1]) < 2000


# ---- the menu ---------------------------------------------------------------------------------------------------------------------------

def menu(program, keys, *more):
    d = lab().tmp / ("menu%d" % len(list(lab().tmp.glob("menu[0-9]*"))))
    d.mkdir()
    # band, channel, MHz, -, -, -, dBm, video
    (d / "scan-results.txt").write_text("R 1 5658 0 0.10 0 -60 1\nR 2 5695 0 0.10 0 -55 1\nF 4 5800 0 0.10 0 -50 1\n")
    (d / "new.txt").write_text("R 1 5658 0 0.10 0 -60 1\nR 2 5695 0 0.10 0 -55 1\nF 4 5800 0 0.10 0 -50 1\nA 8 5725 0 0.10 0 -40 1\nE 1 5705 0 0.10 0 -45 1\n")
    said = sh(program, keys, *more, env=dict(os.environ, TG_ROOT=str(d)))
    commands = (d / "analog.cmd").read_text().split("\n") if (d / "analog.cmd").exists() else []
    return [s.split(" | ", 1)[1] for s in said.splitlines()], [c for c in commands if c.startswith("set-mode")]


def test_the_menu_during_a_search():
    l = lab()
    for name, tree in (("menu_ours", l.tree), ("menu_original", l.plain)):
        sh("gcc", "-O1", "-g", "-std=gnu11", "-w", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-I", l.sdk, "-I", tree / "gen", "-I", tree, "-o", l.tmp / name,
           tree / "shramko_test/menu_test.c")
    ours, original = l.tmp / "menu_ours", l.tmp / "menu_original"

    # who does nothing sees what upstream shows, key by key
    for keys in ("..F.", "..Fdo", "b", ".", "..F.lurd"):
        assert menu(ours, keys, "--entry-search") == menu(original, keys, "--entry-search"), keys
    # nor does anything change outside of a search
    assert menu(ours, "lddruodlrdrro") == menu(original, "lddruodlrdrro")

    # over to the last results and down a row while it searches; OK says why it waits; then the same channel is there
    way = "lurdo.Fo"
    seen, sent = menu(ours, way, "--entry-search")
    assert seen[1].startswith("Detected rail") and seen[3].startswith("Detected content row=R2"), seen
    assert "note=Searching: OK works when it ends" in seen[4], seen
    assert seen[6].startswith("Detected content row=R2") and seen[6].endswith("note=-"), "after the search: %s" % seen
    assert sent == ["set-mode analog band R ch 2 freq 5695"], sent
    # the control: upstream drops these keys, and OK takes the first row of the new list
    seen, sent = menu(original, way, "--entry-search")
    assert seen[4].startswith("Search content") and sent != ["set-mode analog band R ch 2 freq 5695"], (seen, sent)

    # over the channel grid
    seen, sent = menu(ours, "luurdrFo", "--entry-search")
    assert seen[2].startswith("Matrix rail") and seen[6].startswith("Matrix content") and len(sent) == 1, (seen, sent)
    grid = menu(ours, "drbb")
    assert grid[1] == []
    # every key in every place, a long way: nothing breaks (built with the address and undefined behaviour checks)
    way = "".join("udlro"[(i * i + 3 * i // 7) % 5] for i in range(1500))
    seen, sent = menu(ours, way + "F.", "--entry-search")
    assert len(seen) >= 1500 and sent == menu(original, "F.", "--entry-search")[1], "OK during a search sent %s" % sent
    # BACK still ends the search at once, wherever one is
    seen, sent = menu(ours, "lub", "--entry-search")
    assert len(seen) == 2 and sent == menu(original, "b", "--entry-search")[1], (seen, sent)


# ---- the recorder ------------------------------------------------------------------------------------------------------------------------

def test_the_recorder_is_asked_again():
    """A recording of ours that is not stopped when analog is left; and none of the person's own is ever stopped by it."""
    l = lab()

    def built(name, tree, edit=None):
        if edit:
            broken = l.tmp / ("tree-" + name)
            shutil.copytree(tree, broken)
            file, old, new = edit
            text = (broken / file).read_text("utf-8")
            assert text.count(old) == 1
            (broken / file).write_text(text.replace(old, new), "utf-8")
            tree = broken
        sh("gcc", "-O1", "-g", "-std=gnu11", "-w", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-I", l.sdk, "-I", tree / "gen", "-I", tree, "-o", l.tmp / name,
           tree / "shramko_test/record_test.c", tree / "movtime.c", "-lm", "-lpthread", "-ldl")
        return l.tmp / name
    ours = built("record_ours", l.tree)
    assert "ok: 0 failures" in sh(ours)
    # the controls: upstream asks once, and without the line in record_press() a recording of theirs would be stopped
    assert sh(built("record_original", l.plain), "asked").split() == ["1"] and sh(ours, "asked").split() == ["4"]
    bad = built("record_no_press", l.tree, ("record.c", "    SHRAMKO_STOP_PRESS();", "    "))
    r = subprocess.run([str(bad)], stdout=subprocess.PIPE)
    assert r.returncode == 1 and b"their recording goes on, although no round saw ours end" in r.stdout, r.stdout


if __name__ == "__main__":
    sys.exit(base.run_all(dict(globals())))
