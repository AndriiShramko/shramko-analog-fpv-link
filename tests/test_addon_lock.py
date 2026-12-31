# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the receiver's demodulator makes of the recordings in demod/data: per lane the sync evidence and the final
lock flag. addon/test/lock_probe.c is built against the pinned receiver's view/fm_cvbs_demod.c (colour off) and run
once a lane: one call of fm_cvbs_process_i16_strided over all of it, as the pin in addon/upstream.json names the
receiver. A made clean picture has to lock and a carrier without sync has to stay unlocked, at both sample rates of
the recordings, or the table says nothing; each of the two controls has a negative control that has to fail it.

ADDON_OTHER_REF=v0.10.0 (a tag, a branch or a full commit; ADDON_OTHER_REPO for another copy of the receiver)
compares a second version with the pinned one and reports only where the two differ, never which one is better:
at every new upstream version one sees what changed in the lock before anybody puts it on the goggles.

A capture is shorter than a field, so nothing here says anything about field lock or picture quality; s4_3 is
overloaded and its lock may be false (demod/data/README.md).

It needs a C compiler and the upstream source; without one of them it skips and says so, as tests/test_addon.py
does (ADDON_REQUIRE=1 makes a skip a failure). The pinned receiver comes from the cache of an earlier run or from
GitHub, checked against upstream.json; the other version is resolved as addon/port.py --ref resolves one.

Run: python3 -X utf8 -I -m pytest -q -s tests/test_addon_lock.py    (-s: without it pytest hides the table)
     ADDON_OTHER_REF=v0.10.0 python3 -X utf8 -I -m pytest -q -s tests/test_addon_lock.py
(or, without pytest: python3 -X utf8 -I tests/test_addon_lock.py [names of tests])
"""
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("test_addon", HERE / "test_addon.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
port, skip, Temp = base.port, base.skip, base.Temp

DATA = base.ROOT / "demod" / "data"
DEMOD = ("view/fm_cvbs_demod.c", "view/fm_cvbs_demod.h")   # all the probe takes of the receiver
FIELDS = ("hsync", "on_time", "missed", "vsync", "fields", "locked")
FS15, FS30 = 15360000, 30720000        # demod/data/README.md: b5_0c is recorded at 30.72 MS/s, the rest at 15.36
LANES = [                              # (name, file, samples a second, the lane's first int16, int16s a sample)
    ("s8_1", "s8_1.iq", FS15, 0, 2),
    ("s8_6", "s8_6.iq", FS15, 0, 2),
    ("s4_3", "s4_3.iq", FS15, 0, 2),
    ("t_a0c lane 0", "t_a0c.iq", FS15, 0, 4),
    ("t_a0c lane 1", "t_a0c.iq", FS15, 2, 4),
    ("b5_0c lane 0", "b5_0c.iq", FS30, 0, 4),
    ("b5_0c lane 1", "b5_0c.iq", FS30, 2, 4),
]


def cc():
    for name in (os.environ.get("CC"), "cc", "gcc", "clang"):
        if name and shutil.which(name):
            return name
    skip("needs a C compiler; CC names one")


def pin_of(ref=None):
    """(the pin, its files): the receiver addon/upstream.json pins, or the one ADDON_OTHER_REF names, fetched as
    addon/port.py fetches them and checked against their git tree hash."""
    addon = port.Addon(base.ADDON)
    if not ref:
        pin = addon.pin["receiver"]
        try:
            return pin, port.pristine(pin)
        except port.Stop as e:
            if e.code == 3:
                skip("the pinned receiver is not in the cache and cannot be fetched: %s" % e)
            raise
    repo = os.environ.get("ADDON_OTHER_REPO") or addon.pin["receiver"]["repo"]
    try:
        store, commit = port.find_commit(repo, ref)
        files, tree = port.read_tree(store, commit)
    except port.Stop as e:
        if e.code == 3:
            skip("%s cannot be fetched: %s" % (ref, e))
        raise
    if port.tree_hash(files) != tree:
        raise port.Stop("%s at %s: the files do not give git's tree %s. Nothing was used." % (repo, commit[:12], tree))
    return {"repo": repo, "tag": "" if port.SHA.match(ref) else ref, "commit": commit, "tree": tree}, files


def captures():
    """The recordings have to be the checked-in ones: a table of anything else means nothing."""
    sums = dict(reversed(l.split()) for l in (DATA / "SHA256SUMS.txt").read_text().splitlines() if l.strip())
    for _, file, _, _, _ in LANES:
        data = (DATA / file).read_bytes()
        assert sums.get(file) == hashlib.sha256(data).hexdigest(), "demod/data/%s is not the checked-in file" % file


def probe(tmp, name, pin, files, define=None):
    """The lock probe against one receiver's demodulator. define: -D for a receiver broken on purpose."""
    for f in DEMOD:
        assert f in files, "%s has no %s: the probe cannot be built against it" % (pin.get("tag") or pin["commit"][:12], f)
    tree = tmp / (name + "-tree")
    for f in DEMOD:
        p = tree / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(files[f][1])
    out = tmp / name
    cmd = [cc(), "-O2", "-std=gnu11", "-w", "-I", str(tree / "view")]
    if define:
        cmd.append("-D" + define)
    cmd += ["-o", str(out), str(base.ADDON / "test" / "lock_probe.c"), str(tree / DEMOD[0]), "-lm"]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
    assert r.returncode == 0, "the probe does not build against %s:\n%s" % (
        pin.get("tag") or pin["commit"][:12], r.stdout.decode("utf-8", "replace")[-3000:])
    return out


def row(program, want, *args):
    """(the line's evidence) of one signal, whose name has to come back as it was given."""
    r = subprocess.run([str(program), *[str(a) for a in args]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
    text = r.stdout.decode("utf-8", "replace")
    assert r.returncode == 0, "%s %s: exit code %d\n%s" % (program.name, " ".join(map(str, args)), r.returncode, text[-2000:])
    name, sep, values = text.strip().partition("\t")
    assert sep and name == want, "the probe answered %r for %r" % (text.strip()[:200], want)
    got = {k: int(v) for k, v in (p.split("=") for p in values.split())}
    assert sorted(got) == sorted(FIELDS), "the probe answered %r" % values
    return got


def table(program):
    """{lane: its evidence}, in the order of LANES."""
    return {name: row(program, name, fs, "lane", DATA / file, off, stride, name) for name, file, fs, off, stride in LANES}


def controls(program, what):
    """Both controls at both sample rates have to hold, or the table of this build says nothing. Returns their rows."""
    got = {}
    for fs in (FS15, FS30):
        clean = row(program, "clean", fs, "clean")
        carrier = row(program, "carrier", fs, "carrier")
        assert clean["locked"] == 1, "%s: the clean picture does not lock at %d: %s" % (what, fs, clean)
        assert carrier["locked"] == 0, "%s: the carrier without sync locks at %d: %s" % (what, fs, carrier)
        got[("clean", fs)], got[("carrier", fs)] = clean, carrier
    return got


def said(got):
    for name, r in got.items():
        print("%-13s %s" % (name, " ".join("%s=%d" % (k, r[k]) for k in FIELDS)))


def test_the_lock_table_of_the_pinned_receiver():
    pin, files = pin_of()
    captures()
    with Temp() as tmp:
        program = probe(tmp, "lock_probe", pin, files)
        ctl = controls(program, "the pinned receiver")
        got = table(program)
        print("the pinned receiver %s (%s), colour off, one call a lane:" % (pin.get("tag") or "", pin["commit"][:12]))
        said(got)
        for (mode, fs), r in sorted(ctl.items()):
            print("control %-8s %d: %s" % (mode, fs, " ".join("%s=%d" % (k, r[k]) for k in FIELDS)))
        print("the captures are shorter than a field: this says nothing about field lock or picture quality,")
        print("and s4_3 is overloaded, so its lock may be false (demod/data/README.md)")
        # the negative controls: a receiver that can never reach its lock confidence has to lose the clean control,
        # and a "carrier" that carries a picture has to lock, so a lock on anything cannot pass for one on sync
        broken = probe(tmp, "lock_probe-broken", pin, files, "CVBS_H_CONF=999999999")
        assert row(broken, "clean", FS15, "clean")["locked"] == 0, \
            "the clean control locked although the receiver can never reach its lock confidence: it says nothing"
        assert row(program, "carrier", FS15, "false-carrier")["locked"] == 1, \
            "the carrier control did not lock on a picture in place of the carrier: it says nothing"


def test_the_lock_table_of_two_pins():
    """ADDON_OTHER_REF names the second version; only what differs between the two is reported."""
    ref = os.environ.get("ADDON_OTHER_REF")
    if not ref:
        skip("no second pin is given: ADDON_OTHER_REF=v0.10.0 compares a version with the pinned one")
    pin, files = pin_of()
    other, ofiles = pin_of(ref)
    captures()
    with Temp() as tmp:
        ours = probe(tmp, "lock_probe-pinned", pin, files)
        theirs = probe(tmp, "lock_probe-other", other, ofiles)
        controls(ours, "the pinned receiver")
        controls(theirs, other.get("tag") or ref)
        a, b = table(ours), table(theirs)

        def name_of(p, fallback):
            return "%s (%s)" % (p.get("tag") or fallback, p["commit"][:12])
        print("pinned %s against %s; only the differences, which of the two is better is not for this test to say:"
              % (name_of(pin, "pinned"), name_of(other, ref)))
        differ = [(lane, k, a[lane][k], b[lane][k]) for lane in a for k in FIELDS if a[lane][k] != b[lane][k]]
        for lane, k, x, y in differ:
            print("%s: %s %d -> %d" % (lane, k, x, y))
        lanes = len({lane for lane, _, _, _ in differ})
        if not differ:
            print("no lane differs on any of the %d" % len(a))
        else:
            print("%d of %d lanes differ" % (lanes, len(a)))


if __name__ == "__main__":
    sys.exit(base.run_all(dict(globals()), sys.argv[1:]))
