#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""port.py - puts the Shramko add-on on top of the TinkerGlass analog receiver.

    python addon/port.py --out DIR                 the pinned receiver with our add-on: a complete mod tree
    python addon/port.py --out DIR --pristine      the same receiver, untouched
    python addon/port.py --check                   everything --out does, into a folder that is thrown away
    python addon/port.py --check --ref v0.10.0     would our add-on fit that version? what changed around it?
    python addon/port.py --pin v0.10.0             the same, and if it fits, write it into upstream.json
    python addon/port.py --take COMMIT --repo URL --licence AGPL-3.0-or-later
                                                   one commit of another copy, as a file in borrowed/

Order: pristine files (their git tree hash is checked) -> borrowed/*.patch -> seams.json -> src/ -> checks.
Nothing is guessed: an anchor that is missing or there twice stops the port and names the place, and DIR is written
only when every step passed. README.md beside this file explains the whole layer.

Standard library only; git has to be on the PATH. Exit code: 0 done, 1 the port stopped, 2 wrong use, 3 the
receiver could not be fetched (no network and not in the cache).
"""
import argparse
import difflib
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECEIPT = "shramko-addon.json"      # written into the ported tree, never into a pristine one
SHA = re.compile(r"^[0-9a-f]{40}$")
# Licences that may be combined into our AGPL-3.0-or-later receiver. GPL-2.0-only and "no licence" are not among them.
LICENCES = ("AGPL-3.0-or-later", "AGPL-3.0-only", "GPL-3.0-or-later", "GPL-3.0-only", "GPL-2.0-or-later",
            "LGPL-3.0-or-later", "LGPL-2.1-or-later", "Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Zlib", "0BSD")


class Stop(Exception):
    """The port cannot go on. problems: one line each."""

    def __init__(self, *problems, code=1):
        super().__init__("; ".join(problems))
        self.problems, self.code = list(problems), code


# ---- git, as a store of files -----------------------------------------------------------------------------------------

def git(*args, cwd=None, data=None, check=True, env=None):
    e = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C", **(env or {}))
    r = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.hooksPath=" + os.devnull, *args],
                       cwd=cwd, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e)
    if check and r.returncode:
        raise Stop("git %s: %s" % (args[0], r.stderr.decode("utf-8", "replace").strip()[-400:]))
    return r


def out(*args, cwd):
    return git(*args, cwd=cwd).stdout.decode("utf-8").strip()


def cache_dir():
    return Path(os.environ.get("SHRAMKO_ADDON_CACHE") or Path.home() / ".cache" / "shramko-addon")


def have(gitdir, name):
    return git("cat-file", "-e", name + "^{commit}", cwd=gitdir, check=False).returncode == 0


def find_commit(repo, ref, clone=None, lean=False):
    """(folder of a git store that has it, full commit). clone: a local clone to read instead of the network."""
    if clone:
        for name in (ref, "refs/tags/" + ref, "origin/" + ref):
            if have(clone, name):
                return Path(clone), out("rev-parse", name + "^{commit}", cwd=clone)
        raise Stop("%s: no commit, tag or branch %s there" % (clone, ref))
    if not re.match(r"^https://[\w.-]+/[\w./-]+$", repo):
        raise Stop("not an https repository address: %s" % repo)
    store = cache_dir() / (hashlib.sha256(repo.encode()).hexdigest()[:16] + ".git")
    if not (store / "HEAD").exists():
        store.mkdir(parents=True, exist_ok=True)
        git("init", "-q", "--bare", ".", cwd=store)
    if SHA.match(ref) and have(store, ref):
        return store, ref
    tries = [ref] if SHA.match(ref) else ["refs/tags/" + ref, "refs/heads/" + ref]
    if not SHA.match(ref) and re.match(r"^[0-9a-f]{7,39}$", ref):
        raise Stop("%s: a commit has to be given in full (40 characters), GitHub does not hand out short ones" % ref)
    said = ""
    for name in tries:
        for _ in range(3):
            r = git("fetch", "-q", "--depth", "1", "--no-tags", *(["--filter=blob:none"] if lean else []), repo, name, cwd=store, check=False)
            if r.returncode == 0:
                return store, out("rev-parse", "FETCH_HEAD^{commit}", cwd=store)
            said = r.stderr.decode("utf-8", "replace").strip()
            if "couldn't find remote ref" in said or "not our ref" in said:
                break
    raise Stop("%s: cannot fetch %s: %s" % (repo, ref, said[-300:]), code=3)


def safe(path):
    """A path from someone else's repository, before it is written."""
    parts = path.split("/")
    ok = all(p and p not in (".", "..") and not p.lower() == ".git" and not p.endswith((" ", ".")) for p in parts)
    if not ok or re.search(r'[\x00-\x1f\\:*?"<>|]', path):
        raise Stop("a path that is not written to disk: %r" % path)
    return path


def tree_hash(files):
    """git's own hash of a folder. files: {path: (mode, bytes)}"""
    top = {}
    for path, (mode, data) in files.items():
        d = top
        *dirs, name = path.split("/")
        for p in dirs:
            d = d.setdefault(p, {})
        d[name] = (mode, hashlib.sha1(b"blob %d\0" % len(data) + data).digest())

    def one(d):
        rows = []
        for name, v in d.items():
            if isinstance(v, dict):
                rows.append((name.encode() + b"/", b"40000 " + name.encode() + b"\0" + one(v)))
            else:
                rows.append((name.encode(), v[0].lstrip("0").encode() + b" " + name.encode() + b"\0" + v[1]))
        body = b"".join(r for _, r in sorted(rows))
        return hashlib.sha1(b"tree %d\0" % len(body) + body).digest()
    return one(top).hex()


def read_tree(store, commit, subdir=""):
    """({path: (mode, bytes)}, git's tree hash). Bytes as git has them: no line-end conversion, no attributes."""
    name = commit + ":" + subdir.strip("/") if subdir.strip("/") else commit + "^{tree}"
    tree = out("rev-parse", name, cwd=store)
    rows = []
    for line in git("ls-tree", "-r", "-z", "--full-tree", tree, cwd=store).stdout.decode("utf-8").split("\0"):
        if not line:
            continue
        head, path = line.split("\t", 1)
        mode, kind, sha = head.split()
        if kind != "blob" or mode not in ("100644", "100755"):
            raise Stop("%s: a %s, only plain files are taken" % (path, "link" if mode == "120000" else kind))
        rows.append((safe(path), mode, sha))
    return {p: (m, d) for (p, m, _), d in zip(rows, blobs(store, [s for _, _, s in rows]))}, tree


def blobs(store, shas):
    raw, at, got = git("cat-file", "--batch", cwd=store, data="".join(s + "\n" for s in shas).encode()).stdout, 0, []
    for s in shas:
        end = raw.index(b"\n", at)
        name, kind, size = raw[at:end].decode().split()
        if name != s or kind != "blob":
            raise Stop("git gave %s for %s" % (name, s))
        got.append(raw[end + 1:end + 1 + int(size)])
        at = end + 2 + int(size)
    return got


def write_files(where, files):
    for path, (_, data) in files.items():
        p = where / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def read_back(where, files):
    """What is on the disk now, with the modes git gave (Windows keeps none)."""
    return {p: (m, (where / p).read_bytes()) for p, (m, _) in files.items()}


# ---- the pin ----------------------------------------------------------------------------------------------------------

class Addon:
    """The add-on's own folder: pin, seams, own files, borrowed patches."""

    def __init__(self, root=HERE):
        self.root = Path(root)
        self.pin = json.loads((self.root / "upstream.json").read_text("utf-8"))
        self.seams = json.loads((self.root / "seams.json").read_text("utf-8"))
        bad = []
        for name in ("receiver", "sdk"):
            for key in ("commit", "tree"):
                if not SHA.match(self.pin[name][key]):
                    bad.append("upstream.json: %s.%s is not a full hash" % (name, key))
        ids = [s["id"] for s in self.seams["seams"]]
        bad += ["seams.json: two seams are called %s" % i for i in sorted(set(ids)) if ids.count(i) > 1]
        for s in self.seams["seams"]:
            mark = "/* shramko-addon: %s */" % s["id"]
            if "\n" in s["line"] or not s["line"].endswith(mark):
                bad.append("seam %s: its line has to be one line that ends with %s" % (s["id"], mark))
            if s["where"] not in ("before", "after"):
                bad.append("seam %s: where is before or after" % s["id"])
            if s["feature"] not in self.features and s["feature"] != "*":
                bad.append("seam %s: no feature %s" % (s["id"], s["feature"]))
            if not s.get("why"):
                bad.append("seam %s: no reason given" % s["id"])
        listed = {f["from"] for f in self.seams["files"]}
        there = {"src/" + p.relative_to(self.root / "src").as_posix() for p in (self.root / "src").rglob("*") if p.is_file()}
        bad += ["%s is not in the build: seams.json does not name it" % p for p in sorted(there - listed)]
        bad += ["%s: named in seams.json, but there is no such file" % p for p in sorted(listed - there)]
        if bad:
            raise Stop(*bad)

    @property
    def features(self):
        return self.seams["features"]

    def patches(self):
        return sorted((self.root / "borrowed").glob("*.patch"))


def pristine(pin, clone=None, subdir=""):
    """The pinned files, only if they are the pinned files."""
    store, commit = find_commit(pin["repo"], pin["commit"], clone)
    files, tree = read_tree(store, commit, subdir or pin.get("subdir", ""))
    if commit != pin["commit"] or tree != pin["tree"] or tree_hash(files) != pin["tree"]:
        raise Stop("%s at %s: its tree is %s, the pin says %s. Nothing was used." % (pin["repo"], pin["commit"][:12], tree_hash(files), pin["tree"]))
    return files


def sdk_files(pin, clone=None):
    """The platform's headers, flat in one folder, each checked against the pinned tree."""
    store, commit = find_commit(pin["repo"], pin["commit"], clone, lean=not clone)
    if commit != pin["commit"] or out("rev-parse", commit + "^{tree}", cwd=store) != pin["tree"]:
        raise Stop("%s at %s: not the pinned tree" % (pin["repo"], pin["commit"][:12]))
    names = {}
    for line in git("ls-tree", "-r", "-z", commit, cwd=store).stdout.decode("utf-8").split("\0"):
        if line:
            head, path = line.split("\t", 1)
            if any(fnmatch.fnmatchcase(path, g) and path.count("/") == g.count("/") for g in pin["headers"]):
                names[path] = head.split()[2]
    if not names:
        raise Stop("the SDK has none of the headers %s" % ", ".join(pin["headers"]))
    got = {}
    for (path, sha), data in zip(names.items(), blobs(store, list(names.values()))):
        name = safe(path.rsplit("/", 1)[1])
        if name in got or hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != sha:
            raise Stop("the SDK header %s is there twice or damaged" % path)
        got[name] = ("100644", data)
    return got


# ---- borrowed changes ---------------------------------------------------------------------------------------------------

def patch_head(path):
    """Where a borrowed change comes from: all of it has to be in the file."""
    text = path.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
    head = text.split("\ndiff --git ", 1)[0]
    got = {k: (re.search(r"^%s: *(.+)$" % k, head, re.M) or [None, ""])[1].strip() for k in
           ("From", "Subject", "Shramko-Source", "Shramko-Commit", "Shramko-Licence")}
    bad = ["borrowed/%s: no line `%s:`" % (path.name, k) for k, v in got.items() if not v]
    if got["Shramko-Commit"] and not SHA.match(got["Shramko-Commit"]):
        bad.append("borrowed/%s: Shramko-Commit is not a full hash" % path.name)
    if got["Shramko-Licence"] and got["Shramko-Licence"] not in LICENCES:
        bad.append("borrowed/%s: licence %s cannot be taken (these can: %s)" % (path.name, got["Shramko-Licence"], ", ".join(LICENCES)))
    files = sorted(set(re.findall(r"^\+\+\+ b/(.+?)\t?$", text, re.M)) | set(re.findall(r"^--- a/(.+?)\t?$", text, re.M)))
    if not files:
        bad.append("borrowed/%s: changes no file" % path.name)
    # git reads the mode as a number: with a 0, blanks or a tab around it 120000 is a link all the same. So nothing but the two
    # modes of a plain file, written as git writes them, goes through. The text above the first change is the author's
    first = re.search(r"^diff --git ", text, re.M)
    modes = {mode.strip() or "(none)" for what, mode in re.findall(r"^((?:old|new|new file|deleted file) mode|index \S*)(.*)$", text[first.start() if first else 0:], re.M)
             if mode not in (" 100644", " 100755") and (mode or what.endswith("mode"))}
    if modes:
        bad.append("borrowed/%s: only plain files are taken, not mode %s. The two that are: 100644 and 100755, with one blank before and nothing behind" % (path.name, ", ".join(sorted(modes))))
    if bad:
        raise Stop(*bad)
    for f in files:
        safe(f)
    return dict(got, files=files, again=bool(re.search(r"^Shramko-Again: *\S", head, re.M)))


def history(repo, commit, clone=None):
    """A git store with every commit before this one, without their files. None: it cannot be had now."""
    if clone:
        return Path(clone) if out("rev-parse", "--is-shallow-repository", cwd=clone) == "false" else None
    store = cache_dir() / (hashlib.sha256(repo.encode()).hexdigest()[:16] + ".history.git")
    if not (store / "HEAD").exists():
        store.mkdir(parents=True, exist_ok=True)
        git("init", "-q", "--bare", ".", cwd=store)
    if not have(store, commit) and git("fetch", "-q", "--filter=tree:0", "--no-tags", repo, commit, cwd=store, check=False).returncode:
        return None
    return store


def has(store, commit, older):
    """Is `older` part of the history of `commit`?"""
    return git("merge-base", "--is-ancestor", older, commit, cwd=store, check=False, env={"GIT_NO_LAZY_FETCH": "1"}).returncode == 0


def apply(tree, patch, *how):
    # `git apply` works outside a repository: the ceiling keeps it out of one around us
    return git("apply", "--whitespace=nowarn", *how, str(patch.resolve()), cwd=tree, check=False, env={"GIT_CEILING_DIRECTORIES": str(tree.parent)})


def already(tree, heads, had):
    """({file name: how we know} of the changes this version has by now, {file name: what is wrong} of those it had, and maybe has not).
    Its text decides, whether it took one over as the same commit or as another: the last change first and each one undone in a
    copy, because a later one may have changed lines of an earlier. In the history and not in the text: taken back, or only
    rewritten. Which of the two, a person has to read: a fix is never left out on a guess."""
    past = {p.name for p, h in heads if had and had(h["Shramko-Commit"])}
    known, unsure = {}, {}
    with tempfile.TemporaryDirectory(prefix="shramko-undo-") as d:
        undo, redo = Path(d) / "undo", Path(d) / "redo"
        for copy in (undo, redo):
            copy.mkdir()
            for f in {f for _, h in heads for f in h["files"]}:
                if (tree / f).is_file():
                    (copy / f).parent.mkdir(parents=True, exist_ok=True)
                    (copy / f).write_bytes((tree / f).read_bytes())
        for p, _ in reversed(heads):
            if apply(undo, p, "--reverse").returncode == 0:         # all of it or nothing
                known[p.name] = "its commit is in the history" if p.name in past else "its lines are there"
        for p, h in heads:
            if p.name in past and p.name not in known:
                fits = apply(redo, p).returncode == 0
                if not h["again"]:
                    unsure[p.name] = ("and it would still fit: taken back there? Read what they did after it. Then delete the file, or keep it with "
                                      "a line `Shramko-Again: <why>` in its head" if fits else
                                      "as they were, and it does not fit there now: taken back there, or only rewritten? The port cannot tell. Read what "
                                      "they did after it. Then delete the file, or, when the fix is gone and we want it, adapt it to their new lines and "
                                      "add a line `Shramko-Again: <why>` to its head")
    return known, unsure


def borrow(tree, patches, say, had=None):
    """The borrowed changes, in order, without any fuzz. One that the version has by now is left out, and said.
    Returns (what was put in, what was there already)."""
    done = []
    heads = [(p, patch_head(p)) for p in patches]
    known, unsure = already(tree, heads, had)
    bad = ["borrowed/%s: its commit is in the history of this version, but its lines are not in the files %s" % n for n in unsure.items()]
    for p, head in heads:
        if p.name in unsure:
            continue
        if p.name in known:
            say("borrowed/%s: this version has it already (%s), left out. The file can be dropped when the pin moves here." % (p.name, known[p.name]))
            continue
        before = {f: (tree / f).read_bytes() if (tree / f).is_file() else None for f in head["files"]}
        r = apply(tree, p)
        if r.returncode:
            bad.append("borrowed/%s does not fit: %s" % (p.name, r.stderr.decode("utf-8", "replace").strip().replace("\n", " | ")[:300]))
            continue
        if before == {f: (tree / f).read_bytes() if (tree / f).is_file() else None for f in head["files"]}:
            bad.append("borrowed/%s: git said it fits, but no file changed" % p.name)
            continue
        say("borrowed/%s: %s, by %s, commit %s, %s" % (p.name, re.sub(r"^\[PATCH[^\]]*\] ", "", head["Subject"]), head["From"].split(" <")[0], head["Shramko-Commit"][:12], head["Shramko-Licence"]))
        done.append({"file": p.name, "source": head["Shramko-Source"], "commit": head["Shramko-Commit"], "licence": head["Shramko-Licence"]})
    if bad:
        raise Stop(*bad)
    return done, sorted(known)


# ---- our places in their files --------------------------------------------------------------------------------------------

def places(text, anchor):
    """Where the anchor stands as whole lines: [(start, end)], end after its last character."""
    nl = "\r\n" if "\r\n" in text else "\n"
    find = re.compile(r"(?:(?<=\n)|\A)" + re.escape(anchor.replace("\n", nl)) + r"(?=\r?\n|\Z)")
    return [m.span() for m in find.finditer(text)]


def sew(seams, root):
    """Every line of ours into its file. All that is wrong is found first, then nothing or everything is written."""
    bad, texts, puts = [], {}, {}
    for s in seams:
        path = root / s["file"]
        name = "%s (%s)" % (s["id"], s["file"])
        if s["file"] not in texts:
            if not path.is_file():
                bad.append("seam %s: the file is gone" % name)
                continue
            texts[s["file"]] = path.read_bytes().decode("utf-8")
        text = texts[s["file"]]
        if "shramko-addon: " + s["id"] + " " in text:
            bad.append("seam %s: the file has our line already, it is not pristine" % name)
            continue
        at = places(text, s["anchor"])
        if len(at) != 1:
            bad.append("seam %s: its anchor is there %s: %r" % (name, "%d times" % len(at) if at else "no more", s["anchor"]))
            continue
        for word in s.get("uses", []):
            where, _, what = word.rpartition(": ")          # "view/picture.h: name" looks in another file
            other = root / where if where else path
            if not other.is_file() or not re.search(r"(?<![\w.])" + re.escape(what) + r"(?!\w)", other.read_bytes().decode("utf-8")):
                bad.append("seam %s: the place is there, but %s has no %s any more, which our line uses" % (name, where or "the file", what))
        nl = "\r\n" if "\r\n" in text else "\n"
        a, b = at[0]
        if s["where"] == "before":
            puts.setdefault(s["file"], []).append((a, s["line"] + nl))
        else:
            puts.setdefault(s["file"], []).append((b, nl + s["line"]))
    if bad:
        raise Stop(*bad)
    for file, todo in puts.items():
        text = texts[file]
        for at, line in sorted(todo, key=lambda t: t[0], reverse=True):
            text = text[:at] + line + text[at:]
        (root / file).write_bytes(text.encode("utf-8"))


def around(text, seam):
    """The function (or, outside of one, the lines) a seam stands in, for the report."""
    at = places(text, seam["anchor"])
    if len(at) != 1:
        return None
    lines = text.splitlines()
    n = text.count("\n", 0, at[0][0])
    first = n
    while first > 0 and not re.match(r"^[A-Za-z_].*\(.*\{\s*$", lines[first]):
        first -= 1
    last = first
    while last < len(lines) - 1 and not lines[last].startswith("}"):
        last += 1
    if not (re.match(r"^[A-Za-z_].*\(.*\{\s*$", lines[first]) and first <= n <= last):
        first, last = max(0, n - 6), min(len(lines) - 1, n + 6)
    return lines[first:last + 1]


def changed_around(seams, old, new, say):
    """What upstream changed in the functions our lines stand in. Returns the seams a person has to look at."""
    look, seen = [], set()
    for s in seams:
        if s["file"] not in old or s["file"] not in new:
            continue
        a = around(old[s["file"]][1].decode("utf-8"), s)
        b = around(new[s["file"]][1].decode("utf-8"), s)
        if a is None or b is None or a == b:
            continue
        look.append(s["id"])
        if (s["file"], b[0]) in seen:
            say("seam %s: in the same function as above" % s["id"])
            continue
        seen.add((s["file"], b[0]))
        say("seam %s: upstream changed the code around it in %s, read it:" % (s["id"], s["file"]))
        for line in list(difflib.unified_diff(a, b, "pinned", "new", lineterm="", n=2))[2:]:
            say("    " + line)
    return look


# ---- our own files --------------------------------------------------------------------------------------------------------

def config_header(addon, on, base):
    rows = ["/* SPDX-License-Identifier: AGPL-3.0-or-later */",
            "/* Written by addon/port.py: which parts of the Shramko add-on this tree is built with.",
            " * Without any of them every line the add-on put into the receiver's files is empty. */",
            "#ifndef SHRAMKO_CONFIG_H", "#define SHRAMKO_CONFIG_H"]
    rows += ["#define %s 1" % addon.features[f]["define"] for f in on]
    if on:
        rows += ["#ifndef SHRAMKO_BASE", '#define SHRAMKO_BASE "%s"' % base, "#endif"]
    return ("\n".join(rows + ["#endif", ""])).encode()


def built(tree):
    """(source files the mod builds, the headers they reach): from its own mod.json, as the platform's builder reads it."""
    build = json.loads((tree / "mod.json").read_text("utf-8"))["build"]
    globs = [g for u in list(build.get("bins", {}).values()) + [build.get("preload") or {}] for g in u.get("src", [])]
    todo = [p for g in globs for p in sorted(tree.glob(g)) if p.is_file()]
    units, seen = {p.relative_to(tree).as_posix() for p in todo}, set()
    while todo:
        p = todo.pop()
        rel = p.relative_to(tree).as_posix()
        if rel in seen:
            continue
        seen.add(rel)
        for inc in re.findall(r'^\s*#\s*include\s+"([^"]+)"', p.read_text("utf-8"), re.M):
            for q in (p.parent / inc, tree / "gen" / inc):      # as the compiler looks
                if q.is_file():
                    todo.append(q.resolve())
                    break
    return units, seen


def add_own(addon, tree, on, base, part):
    bad, put = [], []
    for f in addon.seams["files"]:
        if f.get("tree", "receiver") != part:
            continue
        to = tree / safe(f["to"])
        if to.exists():
            bad.append("%s: upstream has a file of that name now" % f["to"])
            continue
        data = (addon.root / f["from"]).read_bytes().replace(b"\r\n", b"\n")
        if f.get("sha256") and hashlib.sha256(data).hexdigest() != f["sha256"]:
            bad.append("%s is not the file it was copied from (%s). Undo the change, or copy the new version and note its commit and hash in seams.json"
                       % (f["from"], f.get("source", "no source noted")))
            continue
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(data)
        put.append(f["to"])
    config = tree / addon.seams["config"][part]
    if config.exists():
        bad.append("%s: upstream has a file of that name now" % config.name)
    if bad:
        raise Stop(*bad)
    config.write_bytes(config_header(addon, on, base))
    if part == "receiver":
        units, reached = built(tree)
        for name in put + [addon.seams["config"][part]]:
            if name not in (units if name.endswith(".c") else reached):
                bad.append("%s is not in the build: %s" % (name, "no program of mod.json takes it" if name.endswith(".c") else "nothing includes it"))
        if bad:
            raise Stop(*bad)


def tell(addon, tree, on):
    """The mod's own description says what a feature opens to others: its `capability`, as one more line at the end of the
    list in mod.json. Without such a feature the file stays as it is."""
    lines = [addon.features[f]["capability"] for f in on if addon.features[f].get("capability")]
    if not lines:
        return
    path = tree / "mod.json"
    text = path.read_bytes().decode("utf-8")
    man = json.loads(text)
    last = json.dumps(man["capabilities"][-1], ensure_ascii=False) if man.get("capabilities") else ""
    if not last or text.count(last + "\n  ]") != 1:
        raise Stop("mod.json: the end of its list of capabilities is not where it was, so the line about %s has no place" % ", ".join(on))
    path.write_bytes(text.replace(last + "\n  ]", ",\n    ".join([last] + [json.dumps(l, ensure_ascii=False) for l in lines]) + "\n  ]").encode("utf-8"))
    man["capabilities"] += lines
    if json.loads(path.read_text("utf-8")) != man:
        raise Stop("mod.json: more than its list of capabilities would change")


# ---- the contract header of another platform -----------------------------------------------------------------------------------

def contract_header(contract, platform, ident="analog"):
    """gen/tg_<id>_contract.h from contract.json, as the platform's host/cli/src/gen.ts writes it."""
    def up(s):
        return re.sub(r"[^A-Z0-9]", "_", s.upper())

    def lit(v):
        return json.dumps(v, ensure_ascii=False)
    guard = "TG_%s_CONTRACT_H" % up(ident)
    rows = ["/* GENERATED by `./tg dev build` from contract.json. Do not edit. */", "#ifndef " + guard, "#define " + guard, ""]
    for block, values in contract.items():
        if block.startswith("$"):
            continue
        for key, v in values.items():
            if key.startswith("$"):
                continue
            name = "TG_%s_%s" % (up(block), up(key))
            if isinstance(v, dict):
                if platform not in v:
                    raise Stop("contract.json: %s has no value for %s" % (name, platform))
                v = v[platform]
            if isinstance(v, list):
                rows += ["#define %s_COUNT %d" % (name, len(v)), "#define %s { %s }" % (name, ", ".join(map(lit, v)))]
            else:
                rows.append("#define %s %s" % (name, lit(v)))
        rows.append("")
    return "\n".join(rows + ["#endif /* %s */" % guard, ""]).encode("utf-8")


def set_platform(files, platform):
    """The tree for another goggles model. Used only when the same code gives the shipped header for the shipped model."""
    path = "gen/tg_analog_contract.h"
    contract = json.loads(files["contract.json"][1].decode("utf-8"))
    shipped = files[path][1]
    if contract_header(contract, "zv902").split(b"\n")[1:] != shipped.split(b"\n")[1:]:
        raise Stop("contract.json: our generator does not give the header upstream ships for zv902 any more. Either their generator changed "
                   "(host/cli/src/gen.ts), or a borrowed change touched only one of contract.json and gen/tg_analog_contract.h")
    head, _, rest = contract_header(contract, platform).partition(b"\n")
    files[path] = (files[path][0], shipped.split(b"\n")[0] + b"\n" + rest)


# ---- the port ------------------------------------------------------------------------------------------------------------------

def choose(addon, wanted):
    if wanted is None:
        return [f for f, d in addon.features.items() if d["default"]]
    if wanted in ("none", ""):
        return []
    if wanted == "all":
        return list(addon.features)
    names = [w.strip() for w in wanted.split(",") if w.strip()]
    unknown = [n for n in names if n not in addon.features]
    if unknown:
        raise Stop("no feature %s (there are: %s)" % (", ".join(unknown), ", ".join(addon.features)), code=2)
    return [f for f in addon.features if f in names]


def make(addon, files, where, on, pin, say, had=None, patches=None, platform="zv902"):
    """The ported tree from pristine files, in an empty folder. patches: None for all that are in borrowed/."""
    write_files(where, files)
    borrowed, known = borrow(where, addon.patches() if patches is None else patches, say, had)
    both = ("contract.json", "gen/tg_analog_contract.h")
    if (borrowed or platform != "zv902") and all(n in files for n in both):
        now = read_back(where, {n: files[n] for n in both})     # after the borrowed changes: they may touch the contract
        set_platform(now, platform)
        write_files(where, now)
    seams = [s for s in addon.seams["seams"] if s.get("tree", "receiver") == "receiver"]
    sew(seams, where)
    add_own(addon, where, on, "TinkerGlass analog mod %s (%s)" % (pin.get("tag") or pin["commit"][:12], pin["commit"]), "receiver")
    tell(addon, where, on)
    say("%d seams, %d own files, features: %s" % (len(seams), sum(f.get("tree", "receiver") == "receiver" for f in addon.seams["files"]), ", ".join(on) or "none"))
    receipt = {"about": "TinkerGlass analog mod with the Shramko add-on, made by addon/port.py of shramko-analog-fpv-link",
               "upstream": {k: pin[k] for k in ("repo", "tag", "commit", "tree") if pin.get(k)},
               "platform": platform, "features": on, "borrowed": borrowed, "already_in_upstream": known, "seams": [s["id"] for s in seams]}
    (where / RECEIPT).write_text(json.dumps(receipt, indent=2) + "\n", "utf-8", newline="\n")


def sdk_too_old(files, pin):
    """One sentence when this version of the receiver asks for newer headers than the pinned ones, else None."""
    if "mod.json" not in files:
        raise Stop("there is no mod.json at the top of what was read, so this is not the receiver. If it lies in a subfolder of that repository, "
                   "name the folder: --subdir mods/analog")
    want = str(json.loads(files["mod.json"][1].decode("utf-8")).get("sdk", ""))
    number = re.search(r"(\d+)(?:\.(\d+)(?:\.(\d+))?)?", want)          # ^1.9.0, ^1.9 and ^2 are all allowed there
    if number and tuple(int(n or 0) for n in number.groups()) > tuple(map(int, pin["version"].split("."))):
        return ("its mod.json asks for SDK %s, and upstream.json pins the headers of %s: pin newer ones, README.md says how "
                "(\"Take a new TinkerGlass version\", 6)" % (want, pin["version"]))
    return None


def make_sdk(addon, where, on, pin, plain, clone=None):
    write_files(where, sdk_files(addon.pin["sdk"], clone))
    if not plain:
        sew([s for s in addon.seams["seams"] if s.get("tree") == "sdk"], where)
        add_own(addon, where, on, "", "sdk")
    (where / RECEIPT).write_text(json.dumps({"about": "headers of TinkerGlass, written by addon/port.py of shramko-analog-fpv-link",
                                             "sdk": {k: addon.pin["sdk"][k] for k in ("repo", "version", "commit") if addon.pin["sdk"].get(k)}}, indent=2) + "\n", "utf-8", newline="\n")


def swap_in(made, dest, force):
    if dest.exists() and any(dest.iterdir()):
        ours = (dest / RECEIPT).is_file() and not (dest / RECEIPT).is_symlink() and not (dest / ".git").exists()
        if not force or not ours:
            raise Stop("%s is not empty%s" % (dest, " (--force replaces a folder in which this tool left its %s)" % RECEIPT if not force else
                                              ", and it is not replaced: there is no %s of this tool in it, or it is a git folder. An untouched tree has none; delete it yourself" % RECEIPT), code=2)
        shutil.rmtree(dest)
    elif dest.exists():
        dest.rmdir()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(made), str(dest))


def take(repo, commit, licence, subdir, clone, addon, say):
    """One commit of another copy as borrowed/NNNN-subject.patch. The author's name stays, the mail address does not."""
    if licence not in LICENCES:
        raise Stop("licence %s cannot be taken. These can: %s" % (licence, ", ".join(LICENCES)))
    if not SHA.match(commit):
        raise Stop("the commit has to be given in full")
    store = Path(clone) if clone else find_commit(repo, commit)[0]
    if not clone:
        git("fetch", "-q", "--depth", "2", "--no-tags", repo, commit, cwd=store)
    parents = out("rev-list", "--parents", "-n", "1", commit, cwd=store).split()[1:]
    if len(parents) != 1:
        raise Stop("%s has %d parents: take the commits of a merge one by one" % (commit[:12], len(parents)))
    raw = git("format-patch", "-1", "--stdout", "--full-index", "--no-signature", *(["--relative=" + subdir.strip("/")] if subdir else []), commit, cwd=store).stdout
    if b"\ndiff --git " not in raw:
        raise Stop("%s changes nothing%s" % (commit[:12], " in " + subdir if subdir else ""))
    head, body = raw.split(b"\n---\n", 1)
    head = re.sub(rb"^(From: .*?) *<[^>\n]*>", rb"\1 <see the source commit>", head, count=1, flags=re.M)
    head = re.sub(rb"^((?:Co-authored-by|Signed-off-by|Reviewed-by): .*?) *<[^>\n]*>", rb"\1", head, flags=re.M | re.I)
    head += ("\n\nShramko-Source: %s\nShramko-Commit: %s\nShramko-Licence: %s" % (repo, commit, licence)).encode()
    subject = re.search(rb"^Subject: (?:\[PATCH[^\]]*\] )?(.+)$", head, re.M)[1].decode("utf-8", "replace")
    slug = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-")[:48]
    n = 1 + max([int(p.name[:4]) for p in addon.patches() if p.name[:4].isdigit()] or [0])
    path = addon.root / "borrowed" / ("%04d-%s.patch" % (n, slug))
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(head + b"\n---\n" + body)
    patch_head(path)
    say("wrote borrowed/%s. Read it, then run: python addon/port.py --check" % path.name)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Puts the Shramko add-on on top of the TinkerGlass analog receiver.",
                                 epilog="README.md beside this file explains the layer.")
    do = ap.add_argument_group("what to do")
    do.add_argument("--out", metavar="DIR", help="write the complete mod tree there")
    do.add_argument("--check", action="store_true", help="do all of it, keep nothing")
    do.add_argument("--pin", metavar="REF", help="check that tag or commit, and if it fits write it into upstream.json")
    do.add_argument("--take", metavar="COMMIT", help="save one commit of --repo as a borrowed patch")
    how = ap.add_argument_group("how")
    how.add_argument("--pristine", action="store_true", help="the untouched receiver, no add-on")
    how.add_argument("--features", metavar="LIST", help="comma list, `all` or `none` (default: those marked default in seams.json)")
    how.add_argument("--no-borrowed", action="store_true", help="without the changes in borrowed/ (with --features none: the original again)")
    how.add_argument("--platform", choices=("zv902", "zv300"), default="zv902", help="zv902 Goggles 3 (as upstream ships it), zv300 Goggles N3")
    how.add_argument("--sdk-out", metavar="DIR", help="also write the platform's headers, flat, for a build without the platform")
    how.add_argument("--ref", help="another tag, branch or full commit instead of the pin")
    how.add_argument("--repo", help="another copy of the receiver (default: the pinned one)")
    how.add_argument("--subdir", default="", help="where the receiver lies in that repository, e.g. mods/analog")
    how.add_argument("--from", dest="clone", metavar="CLONE", help="read a local clone instead of the network; the hashes are checked all the same")
    how.add_argument("--sdk-from", metavar="CLONE", help="the same for the platform's headers")
    how.add_argument("--licence", help="with --take: the SPDX name of the source's licence")
    how.add_argument("--force", action="store_true", help="replace what an earlier run wrote (it left " + RECEIPT + " there)")
    how.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if sum(map(bool, (a.out, a.check, a.pin, a.take))) != 1:
        ap.error("one of --out, --check, --pin, --take")
    if a.pin and (a.ref or a.pristine):
        ap.error("--pin takes the version itself and needs the add-on")

    def say(text):
        if not a.quiet:
            print(text, flush=True)

    made = None
    try:
        addon = Addon()
        repo = a.repo or addon.pin["receiver"]["repo"]
        if a.take:
            if not a.licence:
                raise Stop("--take needs --licence", code=2)
            take(repo, a.take, a.licence, a.subdir, a.clone, addon, say)
            return 0
        on = [] if a.pristine else choose(addon, a.features)
        ref = a.pin or a.ref
        other = bool(ref or a.repo or a.subdir)
        if other:
            store, commit = find_commit(repo, ref or addon.pin["receiver"]["commit"], a.clone)
            files, tree = read_tree(store, commit, a.subdir)
            if tree_hash(files) != tree:
                raise Stop("%s: the files do not give git's tree %s" % (repo, tree))
            pin = {"repo": repo, "tag": ref if ref and not SHA.match(ref) else "", "commit": commit, "tree": tree}
            if a.subdir:
                pin["subdir"] = a.subdir.strip("/")
        else:
            pin, files = addon.pin["receiver"], pristine(addon.pin["receiver"], a.clone)
        say("receiver: %s %s, commit %s, tree %s, %d files" % (pin["repo"], pin.get("tag", ""), pin["commit"], pin["tree"], len(files)))
        if a.platform != "zv902":
            say("contract header written for %s" % a.platform)
            if a.pristine:
                set_platform(files, a.platform)
        old_sdk = sdk_too_old(files, addon.pin["sdk"])
        if old_sdk:
            print("WARNING: " + old_sdk, file=sys.stderr)       # with --quiet too
        dest = Path(a.out).resolve() if a.out else None
        made = Path(tempfile.mkdtemp(prefix=".shramko-port-", dir=dest.parent if dest and dest.parent.is_dir() else None))
        (made / "tree").mkdir()
        if a.pristine:
            write_files(made / "tree", files)
            if a.platform == "zv902" and tree_hash(read_back(made / "tree", files)) != pin["tree"]:
                raise Stop("what was written is not the pristine tree")
        else:
            patches, had = [] if a.no_borrowed else addon.patches(), None
            if patches:
                store = history(pin["repo"], pin["commit"], a.clone)
                if store:
                    def had(older):
                        return has(store, pin["commit"], older)
                else:
                    say("the history of this version cannot be had now: only its text says whether a borrowed change is in it")
            make(addon, files, made / "tree", on, pin, say, had, patches, a.platform)
        if a.sdk_out or a.check or a.pin:
            (made / "sdk").mkdir()
            make_sdk(addon, made / "sdk", on, pin, a.pristine, a.sdk_from)
        if other and not a.pristine:
            old = pristine(addon.pin["receiver"], a.clone if a.clone and have(a.clone, addon.pin["receiver"]["commit"]) else None)
            look = changed_around([s for s in addon.seams["seams"] if s.get("tree", "receiver") == "receiver"], old, files, say)
            say("our places with changed code around them: %s" % (", ".join(look) or "none"))
        if dest:
            swap_in(made / "tree", dest, a.force)
        if a.sdk_out:
            swap_in(made / "sdk", Path(a.sdk_out).resolve(), a.force)
        if a.pin:
            addon.pin["receiver"] = {k: v for k, v in pin.items() if v}
            (addon.root / "upstream.json").write_text(json.dumps(addon.pin, indent=2) + "\n", "utf-8", newline="\n")
            say("upstream.json now pins %s" % pin["commit"])
        say("OK" + (": " + str(dest) if dest else ""))
        return 0
    except Stop as e:
        for p in e.problems:
            print("STOP: " + p, file=sys.stderr)
        return e.code
    finally:
        if made:
            shutil.rmtree(made, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
