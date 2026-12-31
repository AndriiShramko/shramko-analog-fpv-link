# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs the TinkerGlass receiver with our add-on on a PC: on a made recording in place of the radio, and with a stand-in
for the goggles' display. Linux and gcc only (memfd, unix sockets); elsewhere it is skipped and says so.

- the pictures for the panel are the original's, byte for byte: with nobody connected, with a reader, with one that hangs,
  with one that is killed, with one that writes rubbish over the shared memory, when another program has the socket's name,
  and on a kernel without memfd or sealing;
- a reader gets every field, whole and in order, also when the receiver itself is too slow to show them all, and its lines
  are those the scaler was given;
- a reader can neither write to the memory nor cut it, there is one at a time, and a foreign user is not let in;
- the tap alone, under stress, with a full line, without descriptors, and with its name taken;
- the channel menu during a search, and the recorder that does not want to stop.

Each of these has a negative control: a receiver, or our code, that was broken on purpose has to fail the same check. The tests
of the tap alone, of the menu and of the recorder are small; the others build whole receivers and play recordings.

Run: python3 -X utf8 -I -m pytest -q tests/test_addon_tap.py   (or, without pytest: python3 -X utf8 -I tests/test_addon_tap.py [names of tests])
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


def swap(tree, file, old, new):
    """Breaks our code in one place."""
    text = (tree / file).read_text("utf-8")
    assert text.count(old) == 1, "%s: %r is there %d times" % (file, old, text.count(old))
    (tree / file).write_text(text.replace(old, new), "utf-8")


class Trees:
    """The pinned receiver with our add-on and without it, and the platform's headers."""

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
        self.name = "shramko-addon-test-%d" % os.getpid()       # not the real one: another test on this PC may use that
        self.breaks = 0

    def program(self, name, source, tree=None, edit=None, more=(), flags=("-O1", "-g", "-w", "-fsanitize=address,undefined", "-fno-sanitize-recover=all")):
        """A program of addon/test with the files of ours it includes. edit: (file, old, new), our code broken on purpose."""
        tree = tree or self.tree
        if edit:
            broken = self.tmp / ("tree-" + name)
            shutil.copytree(tree, broken, ignore=shutil.ignore_patterns("docs", "assets", "hook"))
            swap(broken, *edit)
            tree = broken
        sh("gcc", "-std=gnu11", *flags, "-DCVBS_OUT_YUV", "-I", self.sdk, "-I", tree / "gen", "-I", tree, "-o", self.tmp / name,
           tree / "shramko_test" / (source + ".c"), *[tree / m for m in more], "-lm", "-lpthread", "-ldl")
        return self.tmp / name

    def broken(self, source, edits, flags=("-O0", "-w"), more=()):
        """[(what is broken, the program)], for every (what, file, old, new)."""
        jobs = []
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            for what, *change in edits:
                self.breaks += 1
                jobs.append((what, pool.submit(self.program, "broken%d" % self.breaks, source, edit=change, flags=flags, more=more)))
        return [(what, job.result()) for what, job in jobs]


class Lab:
    """Receivers built from one tree, each in a folder of its own, and the recordings."""

    def __init__(self, t):
        self.tmp, self.tree, self.plain, self.sdk, self.name = t.tmp, t.tree, t.plain, t.sdk, t.name
        tmp = self.tmp
        for name in ("make_recording", "tap_reader"):
            t.program(name, name, flags=("-O2", "-Wall", "-Wextra", "-Wno-unused-function"))
        self.objects = {}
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
            for e in edit:
                swap(broken, *e)
            tree = broken
        src = [p.relative_to(tree).as_posix() for p in sorted((tree / "view").glob("*.c"))] + ["capture.c", "shramko_test/goggles_fake.c"]
        defines = tuple(defines) + ('SHRAMKO_TAP_NAME="%s"' % self.name,)
        changed = {file for file, _, _ in edit or ()}
        assert not any(f.endswith(".h") for f in changed), "a changed header: every object that includes it would have to be made again"
        objects = [self.obj(s, tree if s in changed else whole, defines if "shramko_tap.c" in s else ()) for s in src if s not in NOT_HERE]
        sh("gcc", "-o", self.tmp / name, *objects, "-ldl", "-lm", "-lpthread")
        return self.tmp / name


def trees():
    if not _made:
        if not sys.platform.startswith("linux"):
            skip("needs Linux (memfd, unix sockets); here it is %s" % sys.platform)
        if not shutil.which("gcc"):
            skip("needs gcc")
        import atexit
        t = Temp()
        atexit.register(t.__exit__)
        _made["trees"] = Trees(t.__enter__())
    return _made["trees"]


def lab():
    t = trees()
    if "lab" not in _made:
        _made["lab"] = Lab(t)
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
        told = "the receiver went\n"                    # it ended before the reader had them all: `fields` says how many
        return {k: int(v) for k, v in (l.split() for l in text.replace(told, "").splitlines())}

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
    for name, why in (("no memfd", "off, this kernel has no memfd_create"), ("no sealing", "off, this kernel cannot seal the memory's size"),
                      ("the name is taken", "another program has its name, waiting until it is free")):
        assert "tap: %s; the video is not affected" % why in got[name][1], got[name][1]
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
        for _ in range(4):              # on a busy PC the scaler takes too few fields to compare: again, but what is compared has to be right every time
            where = l.tmp / ("run%d" % (Run.count + 1))
            got, _, folder = reading(program, recording, n, tries=1, SHRAMKO_SLOW=slow, SHRAMKO_FIELDS=str(where / "given"))
            given, tapped = (dict(s.split() for s in (folder / f).read_text().splitlines()) for f in ("given", "tapped"))
            both = [k for k in tapped if k in given]
            differ = [k for k in both if given[k] != tapped[k]]
            assert program == bad or not differ, "%s: %d of %d fields are not what the scaler got: %s" % (recording, len(differ), len(both), differ[:5])
            if len(tapped) == got["fields"] == n and len(both) > n * 2 // 3:
                break
        else:
            raise AssertionError("%s, slow %s: the reader got %d of %d fields and the scaler took only %d of them, more than %d are needed: this PC is too busy" % (recording, slow, got["fields"], n, len(both), n * 2 // 3))
        if program == bad:
            assert len(differ) == len(both), "one changed bit went unnoticed"
            continue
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


TAP = "view/shramko_tap.c"
ODD = "    __atomic_store_n(&s->turn, ++T.turn[i], __ATOMIC_RELAXED);      /* odd: being written */\n"
FENCE = "    __atomic_thread_fence(__ATOMIC_RELEASE);\n"
LINES = "    memcpy(s + 1, out_y, (size_t)T.lines * SHRAMKO_TAP_WIDTH);\n"
EVEN = "    __atomic_store_n(&s->turn, ++T.turn[i], __ATOMIC_RELEASE);\n"
NEWEST = "    __atomic_store_n(&((far_tap_head *)(void *)T.m)->newest, number, __ATOMIC_RELEASE);\n"
WARN = ("-O2", "-Wall", "-Wextra", "-Wno-unused-function")


def ends(program, *args):
    """(exit code, what it printed)"""
    r = subprocess.run([str(program), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    return r.returncode, r.stdout.decode("utf-8", "replace")


def test_the_writers_alone():
    """Every byte, and the order of the writer's steps."""
    t = trees()
    code, said = ends(t.program("tap_unit", "tap_unit", flags=WARN))
    assert code == 0 and "ok: 0 failures" in said, said
    for what, program in t.broken("tap_unit", (
            ("the turn is not odd while the slot is written", TAP, ODD, "    ++T.turn[i];\n"),
            ("no fence after the odd turn", TAP, ODD + FENCE, ODD),
            ("newest is told before the lines are there", TAP, LINES, NEWEST + LINES),
            ("newest is told before the turn is even", TAP, EVEN + NEWEST, NEWEST + EVEN),
            ("the even turn may overtake the lines", TAP, EVEN, EVEN.replace("RELEASE", "RELAXED")),
            ("newest may overtake the turn", TAP, NEWEST, NEWEST.replace("RELEASE", "RELAXED")),
            ("a number is written before the odd turn", TAP, ODD, "    s->number = number;\n" + ODD))):
        code, said = ends(program)
        assert code == 1 and "FAIL line" in said, "went unnoticed: %s: %s" % (what, said)


def stress(name, edits):
    t = trees()
    flags = WARN + ("-Wno-unused-result", '-DSHRAMKO_TAP_NAME="%s-alone"' % t.name, "-DSHRAMKO_TAP_AGAIN_MS=200")
    ours = t.tmp / "tap_stress"
    if not ours.exists():
        t.program("tap_stress", "tap_stress", flags=flags)
    code, said = ends(ours, *name.split())
    assert code == 0 and "ok: 0 failures" in said, said
    print("tap alone, %s: %s" % (name, "; ".join(s for s in said.splitlines() if not s.startswith(("ok: ", "tap: "))) or "fine"))
    for what, program in t.broken("tap_stress", edits, flags=flags):
        code, said = ends(program, *name.split())
        assert code == 1 and "FAIL " in said, "went unnoticed: %s: %s" % (what, said)


def test_the_tap_under_stress():
    """Readers that come, hang, talk, come twice and are killed, at 34 times the real pace: no field is torn, nothing is left open."""
    half = "(size_t)T.lines * SHRAMKO_TAP_WIDTH / 2"
    slowly = "    memcpy(s + 1, out_y, %s);\n    usleep(300);\n    memcpy((uint8_t *)(s + 1) + %s, out_y + %s, %s);\n" % (half, half, half, half)
    between = (trees().tree / TAP).read_text("utf-8").split(ODD, 1)[1].split(LINES, 1)[0]
    stress("run 4", [("the turn is not odd while the slot is written", TAP, ODD + between + LINES, "    ++T.turn[i];\n" + between + slowly)])


def test_a_late_reader_is_kept():
    stress("late", [("a full line counts as gone", TAP, "gone = errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR;", "gone = 1;")])


def test_nothing_is_written_when_the_reader_has_left():
    stress("leaves", [("the decoder is not told", TAP, "            __atomic_store_n(&T.on, 0, __ATOMIC_RELEASE);\n            close(p[2].fd);", "            close(p[2].fd);")])


def test_no_busy_loop_at_a_door_that_cannot_be_opened():
    stress("spin", [("it tries again at once", TAP, "            else if (s == FAILED) { p[0].fd = -1; shut = now_ms() + REST_MS; }\n", "")])


def test_every_descriptor_is_closed_in_other_programs():
    stress("fds", [("the " + what, TAP, old, new) for what, old, new in (
        ("memory's", "MFD_CLOEXEC | MFD_ALLOW_SEALING);", "MFD_ALLOW_SEALING);"), ("reader's memory's", "O_RDONLY | O_CLOEXEC", "O_RDONLY"),
        ("bell's", "EFD_NONBLOCK | EFD_CLOEXEC", "EFD_NONBLOCK"), ("door's", "SOCK_SEQPACKET | SOCK_CLOEXEC |", "SOCK_SEQPACKET |"),
        ("reader's line", "NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK", "NULL, NULL, SOCK_NONBLOCK"))])


def test_the_name_is_waited_for():
    stress("taken", [("it does not try again", TAP, "            poll(NULL, 0, SHRAMKO_TAP_AGAIN_MS);\n", "            break;\n")])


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

# band, channel, MHz, -, -, -, dBm, video
LAST = "R 1 5658 0 0.10 0 -60 1\nR 2 5695 0 0.10 0 -55 1\nF 4 5800 0 0.10 0 -50 1\n"
FOUND = LAST + "A 8 5725 0 0.10 0 -40 1\nE 1 5705 0 0.10 0 -45 1\n"
FIRST = "R 1 5658 0 0.10 0 -60 1\nR 2 5695 0 0.10 0 -55 1\nF 4 5800 0 0.02 0 -90 0\n"      # one without video: the list has the row "All scanned channels"
NO_VIDEO = "R 1 5658 0 0.02 0 -90 0\nR 2 5695 0 0.02 0 -90 0\nF 4 5800 0 0.02 0 -90 0\n"   # a camera that was off: only that row
MENU = "view/shramko_menu.h"


def menu(program, keys, *more, last=LAST, found=FOUND):
    """(what the user saw after each key, the channels that were sent). last: the results before the search, found: after it."""
    d = trees().tmp / ("menu%d" % len(list(trees().tmp.glob("menu[0-9]*"))))
    d.mkdir()
    if last:
        (d / "scan-results.txt").write_text(last)
    (d / "new.txt").write_text(found)
    said = sh(program, keys, *more, env=dict(os.environ, TG_ROOT=str(d)))
    commands = (d / "analog.cmd").read_text().split("\n") if (d / "analog.cmd").exists() else []
    return [s.split(" | ", 1)[1] for s in said.splitlines()], [c for c in commands if c.startswith("set-mode")]


def menus():
    """(ours, the original)"""
    t = trees()
    if "menus" not in _made:
        _made["menus"] = t.program("menu_ours", "menu_test"), t.program("menu_original", "menu_test", tree=t.plain)
    return _made["menus"]


def place(line):
    """Where the cursor is: tab, side and cell, without the note."""
    return re.sub(r" note=.*?(?= at=|$)", "", line)


def grid_way(n=6000):
    """Keys that stay in the channel grid: every direction from everywhere, back in after LEFT went out to the tabs, and OK where it
    only turns the page."""
    seed, way = 7, ""
    while len(way) < n:
        seed = (seed * 1103515245 + 12345) % 2 ** 31
        way += ("u", "uu", "d", "d", "ddd", "ddddd", "r", "rr", "rrrr", "lR", "lR", "lRlR", "ddddr", "uuuuuuB", "rrrrrrruuuuuuud", "uuuuuulr")[(seed >> 16) % 16]
    return way


def grid_differs(program, original):
    """The same keys in the grid during a search, and with the original outside of one: the first place where they part, or None."""
    way = grid_way()
    there = [place(s) for s in menu(original, "Flur" + way, "--entry-search")[0]]
    here = [place(s) for s in menu(program, "luur" + way + "F", "--entry-search")[0]]
    cells, bars = ({s for s in there[4:] if word in s} for word in (" cell ", " bar "))
    assert len(cells) > 50 and len(bars) == 4 and any("rail" in s for s in there[4:]), "the way misses much of the grid: %d cells, %d fields of the bar" % (len(cells), len(bars))
    for i in range(3, 4 + len(way)):
        if here[i] != there[i]:
            return "after %s: %s, the original: %s" % (way[max(0, i - 15):i - 3], here[i], there[i])
    if here[-1] != there[-1]:
        return "after the search: %s, the original: %s" % (here[-1], there[-1])
    return None


def first_search_differs(program, original):
    """No results yet, or a last search that found no video, and the user waits on the Detected tab: the first channel, as the
    original shows it. After such a search the list has one row, "All scanned channels", and RIGHT goes to it."""
    for last, ways in (("", ("lu", "ldd", "luud")), (NO_VIDEO, ("lu", "ldd", "luud", "lur", "lurd"))):
        first = place(menu(original, "F", "--entry-search", last=last, found=FIRST)[0][-1])
        assert first.startswith("Detected content row=R1"), first
        for way in ways:
            inside = "r" in way
            want = first if inside else first.replace("content", "rail")
            seen, _ = menu(program, way + "F", "--entry-search", last=last, found=FIRST)
            if place(seen[-1]) != want:
                return "%s after %r: %s, the original: %s" % (way, last, seen[-1], want)
            sent = menu(program, way + ("Fo" if inside else "Fro"), "--entry-search", last=last, found=FIRST)[1]
            if sent != ["set-mode analog band R ch 1 freq 5658"]:
                return "%s after %r: sent %s" % (way, last, sent)
    # who really stood on the row "All scanned channels" is there again
    seen, _ = menu(program, "luruF", "--entry-search", last=FIRST, found=FIRST)
    if "row=All scanned channels" not in seen[-2] or place(seen[-1]) != place(seen[-2]):
        return "the last row: %s, then %s" % (seen[-2], seen[-1])
    return None


def test_the_grid_during_a_search():
    ours, original = menus()
    parts = grid_differs(ours, original)
    assert not parts, parts
    # OK then tunes to the channel the original tunes to; and OK during the search leaves the cursor where it is
    way = grid_way()
    there = menu(original, "Flur" + way, "--entry-search")[0]
    on_a_cell = [n for n in range(5, len(way)) if " cell " in there[3 + n]]
    for n in on_a_cell[::len(on_a_cell) // 7]:
        want = menu(original, "Flur" + way[:n] + "o", "--entry-search")[1]
        assert len(want) == 1 and menu(ours, "luur" + way[:n] + "Fo", "--entry-search")[1] == want, way[:n]
        seen, sent = menu(ours, "luur" + way[:n] + "oFo", "--entry-search")
        assert sent == want and place(seen[4 + n]) == place(seen[3 + n]) and "note=Searching: OK works when it ends" in seen[4 + n], (seen[3 + n:], sent)
    for what, program in trees().broken("menu_test", (
            ("LEFT at the edge does not go to the tabs", MENU, "        else if (k == TG_UI_LEFT) v->focus = 0;\n    }\n}", "    }\n}"),
            ("RIGHT goes left", MENU, "const int step = k == TG_UI_LEFT ? -1 : 1;", "const int step = -1;"),
            ("LEFT goes right", MENU, "const int step = k == TG_UI_LEFT ? -1 : 1;", "const int step = 1;"),
            ("DOWN does nothing", MENU, "if (v->mat_row < 4) {", "if (0) {"),
            ("UP does nothing", MENU, "else { v->mat_row--;", "else {"),
            ("UP from the first row always to the left field", MENU, "v->mat_top = v->mat_col >= 5;", "v->mat_top = 0;"),
            ("DOWN from the bar does nothing", MENU, "if (k == TG_UI_DOWN) { v->mat_row = 0;", "if (k == TG_UI_DOWN) {"),
            ("LEFT on the bar goes out at once", MENU, "if (v->mat_top > 0) v->mat_top = 0; else v->focus = 0;", "v->focus = 0;"),
            ("RIGHT on the bar does not turn the page", MENU, "if (v->mat_top == 0) v->mat_top = 1; else v->page ^= 1;", "v->mat_top = 1;"),
            ("UP on the bar turns the page", MENU, "else if (k == TG_UI_OK && v->mat_top == 1)", "else if (v->mat_top == 1)"),
            ("OK on the bar does not turn the page", MENU, "else if (k == TG_UI_OK && v->mat_top == 1) v->page ^= 1;", ";"))):
        assert grid_differs(program, original), "went unnoticed: " + what


def test_the_cursor_after_a_first_search():
    ours, original = menus()
    parts = first_search_differs(ours, original)
    assert not parts, parts
    more = "g_shramko_menu.more = v->tab == TAB_DETECTED && l->n && l->more && v->det_sel == l->n;"
    for what, program in trees().broken("menu_test", (
            ("an empty list counts as its last row", MENU, more, "g_shramko_menu.more = v->tab == TAB_DETECTED && !on_row;"),
            ("a list with no other row counts as its last row", MENU, more, "g_shramko_menu.more = v->tab == TAB_DETECTED && l->more && v->det_sel == l->n;"),
            ("the last row is forgotten", MENU, more, "g_shramko_menu.more = 0;"))):
        assert first_search_differs(program, original), "went unnoticed: " + what


def test_the_menu_during_a_search():
    ours, original = menus()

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

RECORD = "view/shramko_record.h"


def test_the_recorder_is_asked_again():
    """A recording of ours that is not stopped when analog is left; and none of the person's own is ever stopped by it."""
    t, more = trees(), ("movtime.c",)
    ours = t.program("record_ours", "record_test", more=more)
    code, said = ends(ours)
    assert code == 0 and "ok: 0 failures" in said, said
    # the controls: upstream asks once, and without the line in record_press() a recording of theirs would be stopped
    original = t.program("record_original", "record_test", tree=t.plain, more=more)
    assert ends(original, "asked")[1].split() == ["1"] and ends(ours, "asked")[1].split() == ["4"]
    for what, program in t.broken("record_test", (
            ("one that began by itself is asked again too", "record.c", "        SHRAMKO_STOP_ASK();", "        "),
            ("their recording goes on, although no round saw ours end", "record.c", "    SHRAMKO_STOP_PRESS();", "    "),
            ("their recording after ours ended goes on", RECORD, "if (analog || !record_runs())", "if (analog)"),
            ("back in analog nothing is stopped", RECORD, "if (analog || !record_runs())", "if (!record_runs())"),
            ("refused for ever: for 5 s", RECORD, "if (now_ns(CLOCK_MONOTONIC) > until) {", "if (0) {"),
            ("slow calls do not make it longer", RECORD, "if (now_ns(CLOCK_MONOTONIC) > until) {", "if (g_shramko_asked > 21) {")), more=more):
        code, said = ends(program)
        assert code == 1 and "FAIL " + what in said, "went unnoticed: %s: %s" % (what, said)


def test_a_press_while_the_recorder_is_asked():
    """The person ends our recording and starts their own while DJI's recorder still thinks about our stop."""
    t, more = trees(), ("movtime.c",)
    code, said = ends(t.program("record_press", "record_test", more=more), "press")
    assert code == 0, said
    answer = "#define SHRAMKO_STOP_ANSWER(r) do { if (!(r)) F_SET(g_shramko_stop, 0); } while (0)"
    for what, program in t.broken("record_test", (
            ("their recording is stopped after presses during the first call", RECORD, answer,
             "#define SHRAMKO_STOP_ANSWER(r) F_SET(g_shramko_stop, (r) ? now_ns(CLOCK_MONOTONIC) + SHRAMKO_STOP_NS : 0)"),
            ("their recording is stopped after presses during a later call", RECORD, "R.stop(R.get()) != 0) return;", "R.stop(R.get()) != 0) { F_SET(g_shramko_stop, until); return; }")), more=more):
        code, said = ends(program, "press")
        assert code == 1 and "FAIL " in said and what in said, "went unnoticed: %s: %s" % (what, said)


if __name__ == "__main__":
    sys.exit(base.run_all(dict(globals()), sys.argv[1:]))
