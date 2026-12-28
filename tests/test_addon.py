# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for addon/: our changes to the TinkerGlass receiver, kept apart from its code (addon/README.md).

- the porting tool on a small made-up receiver: no network needed;
- the pinned receiver: every one of our places is there exactly once, and each check fails when it should;
- the build for the goggles: with the add-on it compiles, without it the programs are the original, byte for byte.

The pinned receiver comes from GitHub or from the cache of an earlier run; the build needs Android NDK r27d. A part that
cannot run is skipped and says why. ADDON_REQUIRE=1 (in CI) makes a skip a failure.

Run: python -X utf8 -I -m pytest -q tests/test_addon.py   (or, without pytest: python -X utf8 -I tests/test_addon.py [names of tests])
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "addon"


def load(name):
    spec = importlib.util.spec_from_file_location("addon_" + name, ADDON / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


port, build = load("port"), load("build")


class Skip(Exception):
    pass


def skip(why):
    if os.environ.get("ADDON_REQUIRE"):
        raise AssertionError("cannot run, and ADDON_REQUIRE is set: " + why)
    try:
        import pytest
    except ImportError:
        raise Skip(why) from None
    pytest.skip(why)


def quiet(_):
    pass


def stops(call, *words):
    """The call has to stop, and its message has to name what is wrong."""
    try:
        call()
    except port.Stop as e:
        text = "\n".join(e.problems)
        for w in words:
            assert w in text, "the message does not say %r: %s" % (w, text)
        return text
    raise AssertionError("it went through, it had to stop (%s)" % ", ".join(words))


class Temp:
    def __enter__(self):
        self.path = Path(tempfile.mkdtemp(prefix="addon-test-"))
        return self.path

    def __exit__(self, *_):
        def writable(func, path, _):            # git's object files are read-only on Windows
            os.chmod(path, 0o700)
            func(path)
        shutil.rmtree(self.path, onerror=writable)


# ---- a small receiver and a small add-on ----------------------------------------------------------------------------------

THEIRS = {
    "mod.json": json.dumps({"id": "analog", "build": {"bins": {"view": {"src": ["view/*.c"]}}}}),
    "view/view.c": '#include "view.h"\n\nstatic int lines;\n\nint grow(int n) {\n    if (n <= lines) return 0;\n    lines = n;\n    return 1;\n}\n\nint main(void) {\n    return grow(1);\n}\n',
    "view/view.h": "int grow(int n);\n",
    "tools/run.sh": "#!/bin/sh\n",
}
OUR_SEAMS = {
    "features": {"count": {"define": "SHRAMKO_COUNT", "default": True}},
    "config": {"receiver": "view/shramko_config.h"},
    "files": [{"from": "src/shramko_count.h", "to": "view/shramko_count.h"}, {"from": "src/shramko_count.c", "to": "view/shramko_count.c"}],
    "seams": [
        {"id": "count.include", "feature": "*", "file": "view/view.c", "where": "after", "anchor": '#include "view.h"',
         "line": '#include "shramko_count.h"  /* shramko-addon: count.include */', "why": "test"},
        {"id": "count.grow", "feature": "count", "file": "view/view.c", "where": "before", "anchor": "    if (n <= lines) return 0;",
         "line": "    SHRAMKO_GROW(n);  /* shramko-addon: count.grow */", "uses": ["lines", "view/view.h: grow"], "why": "test"},
    ],
}
OURS = {
    "src/shramko_count.h": '#include "shramko_config.h"\n#ifdef SHRAMKO_COUNT\nvoid shramko_grow(int n);\n#define SHRAMKO_GROW(n) shramko_grow(n)\n#else\n#define SHRAMKO_GROW(n)\n#endif\n',
    "src/shramko_count.c": '#include "shramko_count.h"\n#ifdef SHRAMKO_COUNT\nvoid shramko_grow(int n) { (void)n; }\n#endif\n',
}


def put(where, files):
    for name, text in files.items():
        p = where / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())


def git(where, *args):
    r = subprocess.run(["git", "-c", "user.name=Some One", "-c", "user.email=some.one@example.invalid", "-c", "core.autocrlf=false",
                        "-c", "core.hooksPath=" + os.devnull, *args], cwd=where, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    return r.stdout.decode().strip()


def commit(where, files, text="change"):
    put(where, files)
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", text)
    return git(where, "rev-parse", "HEAD")


def small(tmp, theirs=THEIRS, seams=OUR_SEAMS, ours=OURS):
    """(the receiver's repository, the add-on's folder), the add-on pinned to the receiver's commit."""
    repo, addon = tmp / "theirs", tmp / "addon"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    head = commit(repo, theirs, "their first version")
    pin = {"repo": "https://example.invalid/theirs", "commit": head, "tree": git(repo, "rev-parse", "HEAD^{tree}")}
    put(addon, dict(ours, **{"upstream.json": json.dumps({"receiver": pin, "sdk": dict(pin, headers=[])}), "seams.json": json.dumps(seams)}))
    (addon / "borrowed").mkdir()
    return repo, addon


def ported(tmp, repo, folder, on=None):
    addon = port.Addon(folder)
    files = port.pristine(addon.pin["receiver"], repo)
    tree = Path(tempfile.mkdtemp(prefix="tree-", dir=tmp))
    said = []
    port.make(addon, files, tree, port.choose(addon, on), addon.pin["receiver"], said.append)
    return tree, said


def changed(value, path, new):
    """A copy of a JSON value with one place changed."""
    got = json.loads(json.dumps(value))
    at = got
    for k in path[:-1]:
        at = at[k]
    at[path[-1]] = new
    return got


def test_small_port_and_off():
    with Temp() as tmp:
        repo, folder = small(tmp)
        tree, _ = ported(tmp, repo, folder)
        text = (tree / "view/view.c").read_bytes().decode()
        assert text.replace('#include "shramko_count.h"  /* shramko-addon: count.include */\n', "").replace(
            "    SHRAMKO_GROW(n);  /* shramko-addon: count.grow */\n", "") == THEIRS["view/view.c"], "more than our two lines changed"
        assert text.index("SHRAMKO_GROW(n)") < text.index("if (n <= lines)")
        assert "#define SHRAMKO_COUNT 1" in (tree / "view/shramko_config.h").read_text()
        off, _ = ported(tmp, repo, folder, "none")
        assert "SHRAMKO_COUNT" not in (off / "view/shramko_config.h").read_text()
        assert json.loads((tree / port.RECEIPT).read_text())["seams"] == ["count.include", "count.grow"]


def test_a_place_that_is_gone_twice_or_different():
    old = THEIRS["view/view.c"]
    line = "    if (n <= lines) return 0;\n"
    cases = [
        (old.replace(line, ""), "count.grow (view/view.c): its anchor is there no more"),
        (old.replace(line, line + line), "count.grow (view/view.c): its anchor is there 2 times"),
        (old.replace(line, "    if (n <= lines) return 0;  /* new */\n"), "no more"),
        (old.replace(line, "        if (n <= lines) return 0;\n"), "no more"),
        (old.replace(line, "    if (n <= lines)  return 0;\n"), "no more"),
    ]
    for text, word in cases:
        with Temp() as tmp:
            repo, folder = small(tmp, dict(THEIRS, **{"view/view.c": text}))
            stops(lambda: ported(tmp, repo, folder), word)
    with Temp() as tmp:
        repo, folder = small(tmp, dict(THEIRS, **{"view/view.h": "int rise(int n);\n"}))
        stops(lambda: ported(tmp, repo, folder), "count.grow", "view/view.h has no grow any more")
    with Temp() as tmp:
        repo, folder = small(tmp, {k: v for k, v in THEIRS.items() if k != "view/view.c"} | {"view/other.c": "int main(void) { return 0; }\n"})
        stops(lambda: ported(tmp, repo, folder), "the file is gone")


def test_windows_line_ends_stay():
    with Temp() as tmp:
        repo, folder = small(tmp, dict(THEIRS, **{"view/view.c": THEIRS["view/view.c"].replace("\n", "\r\n")}))
        tree, _ = ported(tmp, repo, folder)
        raw = (tree / "view/view.c").read_bytes()
        assert raw.count(b"\n") == raw.count(b"\r\n") == THEIRS["view/view.c"].count("\n") + 2


def test_own_files_have_to_be_built():
    with Temp() as tmp:                 # a file nobody named
        repo, folder = small(tmp, ours=dict(OURS, **{"src/forgotten.c": "int x;\n"}))
        stops(lambda: ported(tmp, repo, folder), "src/forgotten.c is not in the build")
    with Temp() as tmp:                 # a named file that is not there
        repo, folder = small(tmp, ours={k: v for k, v in OURS.items() if not k.endswith(".c")})
        stops(lambda: ported(tmp, repo, folder), "src/shramko_count.c: named in seams.json, but there is no such file")
    with Temp() as tmp:                 # put where no program takes it
        repo, folder = small(tmp, seams=changed(OUR_SEAMS, ("files", 1, "to"), "elsewhere/shramko_count.c"))
        stops(lambda: ported(tmp, repo, folder), "elsewhere/shramko_count.c is not in the build")
    with Temp() as tmp:                 # a header nothing includes
        ours = dict(OURS, **{"src/lonely.h": "\n"})
        seams = changed(OUR_SEAMS, ("files",), OUR_SEAMS["files"] + [{"from": "src/lonely.h", "to": "view/lonely.h"}])
        repo, folder = small(tmp, seams=seams, ours=ours)
        stops(lambda: ported(tmp, repo, folder), "view/lonely.h is not in the build: nothing includes it")
    with Temp() as tmp:                 # upstream has a file of our name by now
        repo, folder = small(tmp, dict(THEIRS, **{"view/shramko_count.h": "\n"}))
        stops(lambda: ported(tmp, repo, folder), "view/shramko_count.h: upstream has a file of that name now")


def test_a_copied_file_stays_what_it_was():
    with Temp() as tmp:
        noted = dict(OUR_SEAMS["files"][0], source="another project, count.h, commit 1234", sha256=hashlib.sha256(OURS["src/shramko_count.h"].encode()).hexdigest())
        repo, folder = small(tmp, seams=changed(OUR_SEAMS, ("files", 0), noted))
        ported(tmp, repo, folder)
        put(folder, {"src/shramko_count.h": OURS["src/shramko_count.h"].replace("int n", "int  n")})
        stops(lambda: ported(tmp, repo, folder), "src/shramko_count.h is not the file it was copied from (another project, count.h, commit 1234)")
    # the format of the tap belongs to its reader: our copy is noted with commit and hash, and is that file
    f = next(f for f in port.Addon().seams["files"] if f["from"] == "src/far_tap.h")
    assert len(f["sha256"]) == 64 and "commit " in f["source"]
    assert hashlib.sha256((ADDON / f["from"]).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == f["sha256"]


def test_seam_list_is_checked():
    cases = [
        (("seams", 1, "id"), "count.include", "two seams are called count.include"),
        (("seams", 1, "line"), "    SHRAMKO_GROW(n);", "has to be one line that ends with"),
        (("seams", 1, "line"), "    a();\n    b();  /* shramko-addon: count.grow */", "has to be one line"),
        (("seams", 1, "where"), "near", "where is before or after"),
        (("seams", 1, "why"), "", "no reason given"),
        (("seams", 1, "feature"), "other", "no feature other"),
    ]
    for path, new, word in cases:
        with Temp() as tmp:
            repo, folder = small(tmp, seams=changed(OUR_SEAMS, path, new))
            stops(lambda: ported(tmp, repo, folder), word)


def test_only_the_pinned_files_are_used():
    with Temp() as tmp:
        repo, folder = small(tmp)
        pin = json.loads((folder / "upstream.json").read_text())
        (folder / "upstream.json").write_text(json.dumps(changed(pin, ("receiver", "tree"), "0" * 40)))
        stops(lambda: ported(tmp, repo, folder), "Nothing was used")
        (folder / "upstream.json").write_text(json.dumps(changed(pin, ("receiver", "tree"), "main")))
        stops(lambda: port.Addon(folder), "not a full hash")
    for path in ("../out.c", "/etc/x", "a/../../b", ".git/config", "a\\b", "c:x", "a/ "):
        stops(lambda: port.safe(path), "not written to disk")


def test_tree_hash_is_gits():
    with Temp() as tmp:
        repo, folder = small(tmp, dict(THEIRS, **{"view.c": "x\n", "view-2/a": "y\n", "view/z/deep.h": "z\n"}))
        files, tree = port.read_tree(repo, git(repo, "rev-parse", "HEAD"))
        assert port.tree_hash(files) == tree == git(repo, "rev-parse", "HEAD^{tree}")
        port.write_files(tmp / "copy", files)
        assert port.tree_hash(port.read_back(tmp / "copy", files)) == tree
        (tmp / "copy/view/view.h").write_bytes(b"int grow(int n);\r\n")
        assert port.tree_hash(port.read_back(tmp / "copy", files)) != tree, "a changed file went unnoticed"


def test_borrowed_changes():
    with Temp() as tmp:
        repo, folder = small(tmp)
        addon = port.Addon(folder)
        base = addon.pin["receiver"]["commit"]
        git(repo, "checkout", "-q", "-b", "fork")
        better = THEIRS["view/view.c"].replace("return grow(1);", "return grow(2);")
        taken = commit(repo, {"view/view.c": better}, "view: grow by two")
        stops(lambda: port.take("https://example.invalid/fork", taken, "GPL-2.0-only", "", repo, addon, quiet), "GPL-2.0-only cannot be taken")
        stops(lambda: port.take("https://example.invalid/fork", taken[:10], "MIT", "", repo, addon, quiet), "in full")
        path = port.take("https://example.invalid/fork", taken, "MIT", "", repo, addon, quiet)
        text = path.read_text("utf-8")
        assert path.name == "0001-view-grow-by-two.patch" and "From: Some One <see the source commit>" in text
        assert "@" not in text.split("\ndiff --git ")[0].replace("@@", ""), "a mail address is in the file"
        for word in ("Shramko-Source: https://example.invalid/fork", "Shramko-Commit: " + taken, "Shramko-Licence: MIT"):
            assert word in text
        # it goes in before our lines do, and both are there
        tree, said = ported(tmp, repo, folder)
        got = (tree / "view/view.c").read_text()
        assert "return grow(2);" in got and "SHRAMKO_GROW(n);" in got
        assert any("grow by two" in s for s in said)
        assert json.loads((tree / port.RECEIPT).read_text())["borrowed"][0]["commit"] == taken
        # a version that has it by now: left out, and said
        pin = json.loads((folder / "upstream.json").read_text())
        newer = dict(pin["receiver"], commit=taken, tree=git(repo, "rev-parse", taken + "^{tree}"))
        (folder / "upstream.json").write_text(json.dumps(dict(pin, receiver=newer)))
        tree, said = ported(tmp, repo, folder)
        assert any("has it already (its lines are there)" in s for s in said) and (tree / "view/view.c").read_text().count("return grow(2);") == 1
        # a version it does not fit
        git(repo, "checkout", "-q", "-B", "other", base)
        third = commit(repo, {"view/view.c": THEIRS["view/view.c"].replace("return grow(1);", "return grow(7);")})
        (folder / "upstream.json").write_text(json.dumps(dict(pin, receiver=dict(newer, commit=third, tree=git(repo, "rev-parse", third + "^{tree}")))))
        stops(lambda: ported(tmp, repo, folder), "0001-view-grow-by-two.patch does not fit")
        # no source, no licence, a licence that cannot be combined with ours
        (folder / "upstream.json").write_text(json.dumps(pin))
        for a, b, word in (("Shramko-Commit: " + taken, "", "no line `Shramko-Commit:`"), ("Licence: MIT", "Licence: GPL-2.0-only", "cannot be taken"),
                           ("b/view/view.c", "b/../view.c", "not written to disk")):
            path.write_bytes(text.replace(a, b).encode())
            stops(lambda: ported(tmp, repo, folder), word)


def test_a_version_that_has_a_borrowed_change():
    """Upstream takes a borrowed change over: the port notices and says that the file can be dropped, by the version's history
    and, where it is there as another commit, by its text, also when a later borrowed change rewrote the same lines."""
    with Temp() as tmp:
        repo, folder = small(tmp)
        addon = port.Addon(folder)
        base = addon.pin["receiver"]["commit"]
        two = THEIRS["view/view.c"].replace("return grow(1);", "return grow(2);")
        first = commit(repo, {"view/view.c": two}, "view: grow by two")
        second = commit(repo, {"view/view.c": two.replace("grow(2);", "grow(2) + grow(3);")}, "view: and by three")
        for c in (first, second):
            port.take("https://example.invalid/fork", c, "MIT", "", repo, addon, quiet)
        tree, _ = ported(tmp, repo, folder)
        assert "return grow(2) + grow(3);" in (tree / "view/view.c").read_text()

        def port_to(where, with_history):
            files, tree_sha = port.read_tree(repo, where)
            tree = Path(tempfile.mkdtemp(prefix="tree-", dir=tmp))
            said = []
            had = (lambda older: port.has(repo, where, older)) if with_history else None
            port.make(addon, files, tree, port.choose(addon, None), {"repo": "x", "commit": where, "tree": tree_sha}, said.append, had)
            return (tree / "view/view.c").read_text(), json.loads((tree / port.RECEIPT).read_text()), "\n".join(said)
        assert port.history("https://example.invalid/theirs", second, repo) == repo
        for with_history, how in ((True, "its commit is in the history"), (False, "its lines are there")):
            text, receipt, said = port_to(second, with_history)
            assert text.count("grow(3)") == 1 and not receipt["borrowed"] and len(receipt["already_in_upstream"]) == 2
            assert said.count("this version has it already (%s), left out. The file can be dropped" % how) == 2, said
            text, receipt, said = port_to(first, with_history)          # only the first: the second still goes in
            assert "return grow(2) + grow(3);" in text and len(receipt["borrowed"]) == len(receipt["already_in_upstream"]) == 1, said
        # in the history, and the lines were changed since: whether the fix is still there a person has to read
        later = commit(repo, {"view/view.c": two.replace("return grow(2);", "return grow(9);")}, "view: grow by nine")
        said = stops(lambda: port_to(later, True), "The port cannot tell")
        for p in addon.patches():
            assert p.name + ": its commit is in the history of this version, but its lines are not in the files as they were" in said, said
        stops(lambda: port_to(later, False), "does not fit")
        # the version we came from has none of them
        _, receipt, _ = port_to(base, True)
        assert len(receipt["borrowed"]) == 2 and not receipt["already_in_upstream"]


def test_a_borrowed_change_that_was_taken_back():
    """In the version's history, but gone from its files: that is no fix we have. The port stops and says so."""
    with Temp() as tmp:
        repo, folder = small(tmp)
        addon = port.Addon(folder)
        old = THEIRS["view/view.c"]
        two = old.replace("return grow(1);", "return grow(2);")
        three = two.replace("grow(2);", "grow(2) + grow(3);")
        for text, what in ((two, "view: grow by two"), (three, "view: and by three")):
            port.take("https://example.invalid/fork", commit(repo, {"view/view.c": text}, what), "MIT", "", repo, addon, quiet)
        first, second = addon.patches()

        def port_to(where):
            files, sha = port.read_tree(repo, where)
            tree = Path(tempfile.mkdtemp(prefix="tree-", dir=tmp))
            port.make(addon, files, tree, port.choose(addon, None), {"repo": "x", "commit": where, "tree": sha}, quiet, lambda older: port.has(repo, where, older))
            return (tree / "view/view.c").read_text()
        assert "return grow(2) + grow(3);" in port_to(git(repo, "rev-parse", "HEAD"))
        half = commit(repo, {"view/view.c": two}, "Revert the second")
        said = stops(lambda: port_to(half), second.name + ": its commit is in the history of this version, but its lines are not in the files", "taken back there?")
        assert first.name not in said
        none = commit(repo, {"view/view.c": old}, "Revert the first too")
        stops(lambda: port_to(none), first.name + ": its commit is in the history", second.name + ": its commit is in the history")
        # taken back, and a line beside it is another one now: the patch does not fit any more, and that does not mean "has it"
        beside = commit(repo, {"view/view.c": old.replace("int main(void) {\n", "int main(void) {\n    start();\n")}, "Another line above")
        said = stops(lambda: port_to(beside), "taken back there, or only rewritten? The port cannot tell")
        for p in (first, second):
            assert p.name + ": its commit is in the history of this version, but its lines are not in the files as they were" in said, said
        # a person has read why, and wants them all the same
        for p in (first, second):
            p.write_bytes(p.read_bytes().replace(b"\nShramko-Licence:", b"\nShramko-Again: they took it back for another reason\nShramko-Licence:"))
        assert "return grow(2) + grow(3);" in port_to(none) and "return grow(2) + grow(3);" in port_to(half)
        # wanted and not adapted yet: named, not left out
        stops(lambda: port_to(beside), first.name + " does not fit", second.name + " does not fit")


def test_a_borrowed_change_brings_only_plain_files():
    """A link in a patch would let the port write through it, to any file of the person."""
    head = ("From %s Mon Sep 17 00:00:00 2001\nFrom: X <see the source commit>\nSubject: [PATCH] nice\n\nShramko-Source: https://example.invalid/x\n"
            "Shramko-Commit: %s\nShramko-Licence: MIT\n---\n\n") % ("1" * 40, "1" * 40)
    new = "diff --git a/%s b/%s\nnew file mode %s\nindex 0000000..1111111\n--- /dev/null\n+++ b/%s\n@@ -0,0 +1 @@\n+%s\n\\ No newline at end of file\n"
    with Temp() as tmp:
        repo, folder = small(tmp)
        mine = tmp / "mine.txt"
        mine.write_text("the person's own file\n")
        patch = folder / "borrowed/0001-nice.patch"
        for mode, name in (("120000", port.RECEIPT), ("120000", "view/shramko_config.h"), ("160000", "view/other")):
            patch.write_bytes((head + new % (name, name, mode, name, mine.as_posix())).encode())
            stops(lambda: ported(tmp, repo, folder), "0001-nice.patch: only plain files are taken, not mode " + mode)
        patch.write_bytes((head + "diff --git a/view/view.h b/view/view.h\nold mode 100644\nnew mode 120000\n--- a/view/view.h\n+++ b/view/view.h\n@@ -1 +1 @@\n-int grow(int n);\n+x\n").encode())
        stops(lambda: ported(tmp, repo, folder), "not mode 120000")
        # written by hand: git reads a link in the first five all the same
        index, through = tmp / "index", []
        index.mkdir()
        git(index, "init", "-q")
        for i, line in enumerate(("new file mode 0120000", "new file mode  120000", "new file mode 120000 ", "new file mode 120000\t", "new file mode \t120000",
                                  "new file mode 0100644", "new file mode 100644 ", "new file mode 100664", "new file mode 100644\nindex 0000000..1111111  120000")):
            patch.write_bytes((head + (new % (port.RECEIPT, port.RECEIPT, "", port.RECEIPT, mine.as_posix())).replace("new file mode ", line)).encode())
            if i < 5:
                git(index, "read-tree", "--empty")
                git(index, "apply", "--cached", str(patch))
                assert git(index, "ls-files", "-s").startswith("120000 "), line
            try:
                ported(tmp, repo, folder)
                through.append(line)
            except port.Stop as e:
                assert "0001-nice.patch: only plain files are taken, not mode " in str(e), e
        assert not through, "taken: %s" % through
        assert mine.read_text() == "the person's own file\n"
        # the author's words above the change are no modes
        plain = new % ("tools/new.sh", "tools/new.sh", "100755", "tools/new.sh", "x")
        patch.write_bytes((head.replace("\n\nShramko-Source", "\n\nnew mode for the menu\nindex of the bands\n\nShramko-Source") + plain).encode())
        assert (ported(tmp, repo, folder)[0] / "tools/new.sh").read_text() == "x"
        patch.write_bytes((head + new % ("tools/new.sh", "tools/new.sh", "100755", "tools/new.sh", "x")).encode())      # the control: a plain one goes in
        assert (ported(tmp, repo, folder)[0] / "tools/new.sh").read_text() == "x"


def test_force_replaces_only_what_the_port_made():
    with Temp() as tmp:
        repo, folder = small(tmp)

        def made():
            return ported(tmp, repo, folder)[0]
        out = tmp / "out"
        port.swap_in(made(), out, False)
        stops(lambda: port.swap_in(made(), out, False), "is not empty")
        (out / "old").write_text("x")
        port.swap_in(made(), out, True)
        assert not (out / "old").exists() and (out / port.RECEIPT).is_file()
        mine = tmp / "mine"
        for extra in ({}, {"tg_contract.h": "\n"}, {port.RECEIPT: "{}\n", ".git/HEAD": "x\n"}):
            put(mine, dict({"mod.json": "{}", "my-work.c": "int x;\n"}, **extra))
            stops(lambda: port.swap_in(made(), mine, True), "it is not replaced")
            assert (mine / "my-work.c").is_file()


def test_names_in_mod_json_stay_in_the_folder():
    """A fork's mod.json names the programs, and build.py writes files of these names."""
    with Temp() as tmp:
        for kind, name in (("images", "../../outside.bin"), ("images", "/outside.bin"), ("bins", "../outside"), ("bins", "a/b"), ("images", "c:x"),
                           ("images", ".."), ("images", "obj"), ("images", "")):
            spec = {"bins": {}, "images": {}}
            spec[kind] = {name: {"src": "x.c", "ld": "x.ld", "max": 1} if kind == "images" else {"src": ["x.c"]}}
            put(tmp / "tree", {"mod.json": json.dumps({"build": spec}), "x.c": "\n"})
            try:
                build.build(tmp / "tree", tmp, tmp / "a/b/out", tmp)
            except build.BuildError as e:
                assert "is no name for a program" in str(e), e
            else:
                raise AssertionError("%s %r was taken" % (kind, name))
        assert not (tmp / "a").exists()


def test_newer_headers_are_asked_for():
    def told(want, pinned="1.6.0"):
        return port.sdk_too_old({"mod.json": ("100644", json.dumps({"sdk": want} if want else {}).encode())}, {"version": pinned})
    assert "asks for SDK ^1.9.0" in told("^1.9.0") and "pins the headers of 1.6.0" in told("^1.9.0")
    assert told("^1.6.1") and told("^2.0.0") and told(">=1.10.0")
    assert not told("^1.5.0") and not told("^1.6.0") and not told(None) and not told("^1.9.0", "1.10.0")
    silent = [want for want in ("^1.9", "^2", "2.x", ">=1.10") if not told(want)]        # the platform allows these too
    assert not silent, "no warning for %s" % silent
    assert not told("^1.6") and not told("^1.5") and not told("^1") and not told("1.x") and not told("*") and not told("^1.9", "1.10.0")


def test_a_repository_with_the_receiver_in_a_subfolder():
    """--subdir forgotten: a sentence that says so, not a crash."""
    with Temp() as tmp:
        git(tmp, "init", "-q", "-b", "main")
        head = commit(tmp, dict({"mods/analog/" + n: text for n, text in THEIRS.items()}, **{"README.md": "x\n"}))
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            code = port.main(["--check", "--quiet", "--repo", "https://example.invalid/copy", "--ref", head, "--from", str(tmp)])
        assert code == 1 and said.getvalue().startswith("STOP: there is no mod.json at the top") and "--subdir mods/analog" in said.getvalue(), said.getvalue()
        assert port.sdk_too_old(port.read_tree(tmp, head, "mods/analog")[0], {"version": "1.6.0"}) is None       # the control: named, it is read


def test_a_borrowed_change_of_the_contract_changes_both_files():
    addon, files, _ = pinned()
    contract = files["contract.json"][1].decode("utf-8")
    assert contract.count('"min_frames": 150') == 1
    broken = dict(files, **{"contract.json": ("100644", contract.replace('"min_frames": 150', '"min_frames": 151').encode())})
    stops(lambda: port.set_platform(broken, "zv902"), "touched only one of contract.json")


def test_what_changed_around_our_places_is_told():
    with Temp() as tmp:
        repo, folder = small(tmp)
        addon = port.Addon(folder)
        old = port.pristine(addon.pin["receiver"], repo)
        new = commit(repo, {"view/view.c": THEIRS["view/view.c"].replace("    lines = n;\n", "    lines = n;\n    n++;\n")})
        said = []
        look = port.changed_around(addon.seams["seams"], old, port.read_tree(repo, new)[0], said.append)
        assert "count.grow" in look and any("+    n++;" in s for s in said)
        far = commit(repo, {"view/view.c": THEIRS["view/view.c"].replace("return grow(1);", "return grow(3);")})
        assert port.changed_around(addon.seams["seams"][1:], old, port.read_tree(repo, far)[0], quiet) == []


# ---- the pinned receiver ----------------------------------------------------------------------------------------------------

_pinned = {}


def pinned():
    if not _pinned:
        addon = port.Addon()
        try:
            _pinned.update(addon=addon, files=port.pristine(addon.pin["receiver"]), sdk=port.sdk_files(addon.pin["sdk"]))
        except port.Stop as e:
            if e.code == 3:
                skip("the pinned receiver is not in the cache and cannot be fetched: %s" % e)
            raise
    return _pinned["addon"], _pinned["files"], _pinned["sdk"]


def test_the_pinned_headers_are_the_version_they_are_said_to_be():
    addon, files, _ = pinned()
    headers = port.sdk_files(addon.pin["sdk"])
    assert '#define TG_SDK_VERSION "%s"' % addon.pin["sdk"]["version"] in headers["tg_contract.h"][1].decode("utf-8")
    assert port.sdk_too_old(files, addon.pin["sdk"]) is None


def test_pinned_receiver_takes_our_add_on():
    addon, files, _ = pinned()
    with Temp() as tmp:
        for i, on in enumerate(("none", "all", None)):
            tree = tmp / str(i)
            tree.mkdir()
            port.make(addon, files, tree, port.choose(addon, on), addon.pin["receiver"], quiet, patches=[])
        for name, (_, data) in files.items():
            text = (tree / name).read_bytes()
            ours = b"".join(l for l in text.splitlines(True) if b"/* shramko-addon: " not in l)
            if name == "mod.json":      # tells what the tap opens, at the end of its list, and nothing else is changed
                said, theirs = json.loads(text), json.loads(data)
                more = said["capabilities"][len(theirs["capabilities"]):]
                assert more == [addon.features["tap"]["capability"]]
                assert (tmp / "0" / name).read_bytes() == data, "mod.json changes without the feature"
                ours = text.replace((",\n    " + json.dumps(more[0])).encode(), b"")
            assert ours == data, "%s: more than our marked lines changed" % name
        # and with the borrowed changes only files that they name change besides
        for p in (tmp / "borrowed", tmp / "bare"):
            p.mkdir()
        port.make(addon, files, tmp / "borrowed", [], addon.pin["receiver"], quiet)
        port.write_files(tmp / "bare", files)
        port.borrow(tmp / "bare", addon.patches(), quiet)
        for p in (q for q in (tmp / "bare").rglob("*") if q.is_file()):
            ours = b"".join(l for l in (tmp / "borrowed" / p.relative_to(tmp / "bare")).read_bytes().splitlines(True) if b"/* shramko-addon: " not in l)
            assert ours == p.read_bytes(), "%s: more than our marked lines and the borrowed changes" % p.name


def test_every_place_of_ours_is_guarded():
    """The negative control, for each seam: without its anchor, or with a second one, the port stops and names it."""
    addon, files, sdk = pinned()
    seams = addon.seams["seams"]
    assert len(seams) >= 10
    for s in seams:
        all_files = sdk if s.get("tree") == "sdk" else files
        whole = all_files[s["file"]][1].decode("utf-8")
        for text, word in ((whole.replace(s["anchor"] + "\n", "", 1), "no more"), (whole + "\n" + s["anchor"] + "\n", "2 times")):
            assert text != whole, s["id"]
            with Temp() as tmp:
                names = {s["file"]} | {u.rpartition(": ")[0] or s["file"] for u in s.get("uses", [])}
                port.write_files(tmp, {n: all_files[n] for n in names})
                (tmp / s["file"]).write_bytes(text.encode("utf-8"))
                stops(lambda: port.sew([s], tmp), "seam %s (" % s["id"], word)


def test_contract_header_for_both_models():
    _, files, _ = pinned()
    contract = json.loads(files["contract.json"][1].decode("utf-8"))
    shipped = files["gen/tg_analog_contract.h"][1]
    ours = port.contract_header(contract, "zv902")
    assert ours.split(b"\n")[1:] == shipped.split(b"\n")[1:], "our generator does not give the header upstream ships"
    n3 = port.contract_header(contract, "zv300")
    assert n3 != ours and n3.count(b"#define") == ours.count(b"#define")
    stops(lambda: port.contract_header(contract, "zv999"), "has no value for zv999")
    broken = dict(files, **{"gen/tg_analog_contract.h": ("100644", shipped.replace(b"331776", b"331777"))})
    stops(lambda: port.set_platform(broken, "zv300"), "does not give the header")


# ---- the build for the goggles --------------------------------------------------------------------------------------------------

def tools():
    t = build.ndk()
    if not t:
        skip("no Android NDK: set NDK to its folder")
    return t


def make_tree(tmp, name, on, platform="zv902", patches=None):
    """on: the features, None for a tree without the add-on. patches: [] for one without the borrowed changes too."""
    addon, files, _ = pinned()
    tree, sdk = tmp / name / "mod", tmp / name / "sdk"
    for d in (tree, sdk):
        d.mkdir(parents=True)
    if on is None:
        port.write_files(tree, files)
        port.borrow(tree, addon.patches() if patches is None else patches, quiet)
    else:
        port.make(addon, files, tree, port.choose(addon, on), addon.pin["receiver"], quiet, patches=patches, platform=platform)
    port.make_sdk(addon, sdk, port.choose(addon, on) if on is not None else [], addon.pin["receiver"], on is None)
    return tree, sdk


def test_off_means_original():
    """Without our features every program and every object is the same, byte for byte: as upstream's own files give, and with
    the borrowed changes as those files with only these changes. The control: with our features it is not."""
    t = tools()
    with Temp() as tmp:
        got = {}
        for name, on, patches in (("original", None, []), ("off", "none", []), ("borrowed", None, None), ("borrowed, off", "none", None), ("on", "menu,record,tap", None)):
            folder = name.replace(", ", "-")
            tree, sdk = make_tree(tmp, folder, on, patches=patches)
            got[name] = build.build(tree, sdk, tmp / folder / "out", t)
        for off, bare in (("off", "original"), ("borrowed, off", "borrowed")):
            assert set(got[off]) - set(got[bare]) == {"obj/analog_view/view__shramko_tap.o"}
            differ = [n for n in got[bare] if got[off][n] != got[bare][n]]
            assert not differ, "without our features these differ from %s: %s" % (bare, differ)
        assert {"analog_view", "radio_hook.bin", "cp_hook.bin", "obj/channels/channels.o", "obj/preload/record.o"} <= set(got["original"])
        differ = {n for n in got["borrowed"] if got["on"][n] != got["borrowed"][n]}
        assert differ == {"analog_view", "obj/analog_view/view__view.o", "obj/channels/channels.o", "obj/preload/record.o"}, "with our features: %s" % sorted(differ)
        told = {n for n in got["original"] if got["borrowed"][n] != got["original"][n]}
        print("the borrowed changes give other bytes in: %s" % (", ".join(sorted(told)) or "nothing"))


def test_all_features_and_the_other_model_compile():
    t = tools()
    with Temp() as tmp:
        for name, on, platform in (("all", "all", "zv902"), ("n3", "menu,record,tap", "zv300")):
            tree, sdk = make_tree(tmp, name, on, platform)
            build.build(tree, sdk, tmp / name / "out", t)


def test_a_broken_add_on_does_not_build():
    """The negative control of the compile check: each of these has to fail."""
    t = tools()
    with Temp() as tmp:
        tree, sdk = make_tree(tmp, "broken", "menu,tap")
        for file, a, b in (("view/shramko_tap.h", "uint32_t number, uint64_t t_us, int clear);", "uint32_t number, int clear);"),
                           ("view/shramko_tap.c", "#include <poll.h>\n", ""),
                           ("view/picture.h", "#define FIELD_H  288", "#define FIELD_H  300")):      # upstream changes the field's size
            old = (tree / file).read_bytes()
            assert old.count(a.encode()) == 1, file
            (tree / file).write_bytes(old.replace(a.encode(), b.encode()))
            try:
                build.build(tree, sdk, tmp / "out", t, only=("analog_view",))
            except build.BuildError as e:
                assert "shramko" in str(e)
            else:
                raise AssertionError("it built with a broken %s" % file)
            (tree / file).write_bytes(old)


def run_all(names, only=()):
    """Without pytest. only: names of tests, none of them: all."""
    unknown = [n for n in only if n not in names]
    if unknown:
        print("no such test: " + ", ".join(unknown))
        return 2
    bad = 0
    for name, f in names.items():
        if name.startswith("test_") and (not only or name in only):
            try:
                f()
                print("ok    " + name)
            except Skip as e:
                print("skip  %s: %s" % (name, e))
            except AssertionError as e:
                bad += 1
                print("FAIL  %s: %s" % (name, e))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(run_all(dict(globals()), sys.argv[1:]))
