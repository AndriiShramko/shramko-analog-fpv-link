#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""build.py - compiles a tree made by port.py for the goggles, without the TinkerGlass platform around it.

    python addon/port.py --out work/mod --sdk-out work/sdk
    python addon/build.py --tree work/mod --sdk work/sdk --out work/bin

It takes the sources and flags from the tree's own mod.json, as the platform's builder does (host/cli/src/build.ts):
bin/analog_view is linked, the radio images are linked, and the parts that need the platform's libraries (the menu,
the quick bar, the preload library) are compiled to objects only; a file that includes the platform's own sources
(stock_ui.c) is left out, and it is an error if the add-on is in such a file. For a release use the platform's builder; this one
answers two questions: does the add-on compile, and is a tree without it byte for byte the original.

Needs Android NDK r27d: $NDK, $ANDROID_NDK_LATEST_HOME, $ANDROID_NDK_ROOT or C:/dev/_tools/android-ndk-r27d.
Standard library only. Exit code: 0 built, 1 an error, 3 no compiler.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

NDK_WANTED = "27.3.13750724"
# As in host/cli/src/build.ts
COMMON = ("-O2 -g0 -Wall -Wextra -Wno-unused-parameter -std=gnu11 -ffunction-sections -fdata-sections "
          "-fstack-protector-strong -D_FORTIFY_SOURCE=2").split()
LINK = "-Wl,--gc-sections -Wl,-z,max-page-size=4096 -Wl,--build-id=none -Wl,-z,relro,-z,now".split()
M7 = "--target=armv7em-none-eabi -mcpu=cortex-m7 -mthumb -mfloat-abi=soft -O2 -ffreestanding -fno-builtin -std=gnu11 -Wall -Wextra -Werror".split()
A55 = "--target=aarch64-linux-android28"


class BuildError(Exception):
    pass


def ndk():
    """The toolchain's bin folder, or None. The version is part of the answer: another one gives other bytes."""
    host = {"Windows": "windows-x86_64", "Darwin": "darwin-x86_64"}.get(platform.system(), "linux-x86_64")
    for root in (os.environ.get(n) for n in ("NDK", "ANDROID_NDK_LATEST_HOME", "ANDROID_NDK_ROOT", "ANDROID_NDK_HOME")):
        if root and (Path(root) / "toolchains/llvm/prebuilt" / host / "bin").is_dir():
            return Path(root) / "toolchains/llvm/prebuilt" / host / "bin"
    d = Path("C:/dev/_tools/android-ndk-r27d/toolchains/llvm/prebuilt") / host / "bin"
    return d if d.is_dir() else None


def ndk_version(tools):
    text = (tools.parents[4] / "source.properties").read_text("utf-8")
    return text.split("Pkg.Revision", 1)[1].split("=", 1)[1].split()[0]


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    said = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode:
        raise BuildError("%s\n%s" % (" ".join(str(c) for c in cmd[:1] + cmd[-1:]), said[-3000:]))
    return said


def build(tree, sdk, dest, tools, defines=(), only=None, jobs=4, extra_src=()):
    """{name: sha256} of every object and program. only: names of mod.json's programs (None: all, with the images)."""
    tree, sdk, dest = (Path(p).resolve() for p in (tree, sdk, dest))
    exe = ".exe" if platform.system() == "Windows" else ""
    cc, objcopy, strip, ld = (tools / (n + exe) for n in ("clang", "llvm-objcopy", "llvm-strip", "ld.lld"))
    spec = json.loads((tree / "mod.json").read_text("utf-8"))["build"]
    units = {n: u for n, u in spec.get("bins", {}).items() if only is None or n in only}
    if only is None and spec.get("preload"):
        units["preload"] = spec["preload"]
    for name in [*units, *spec.get("images", {})]:      # they become files and folders in dest
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or name == "obj":
            raise BuildError("mod.json: %r is no name for a program" % name)
    dest.mkdir(parents=True, exist_ok=True)
    where = ["-ffile-prefix-map=%s=mod" % tree, "-ffile-prefix-map=%s=mod" % tree.as_posix(), "-ffile-prefix-map=%s=sdk" % sdk.as_posix()]
    inc = ["-I", sdk, "-I", tree / "gen"]
    todo, warnings, left = [], [], []
    for name, u in units.items():
        flags = [A55, *COMMON, *u.get("cflags", []), *["-D" + d for d in defines]]
        pic = ["-fPIC", "-fvisibility=hidden"] if name == "preload" else ["-fPIE"]
        src = sorted({p for g in list(u["src"]) + list(extra_src if name == "analog_view" else ()) for p in tree.glob(g)})
        for s in src:
            if '"../../device/' in s.read_text("utf-8"):    # reaches into the platform's own sources
                left.append(s.relative_to(tree).as_posix())
                continue
            o = dest / "obj" / name / (s.relative_to(tree).as_posix().replace("/", "__")[:-2] + ".o")
            o.parent.mkdir(parents=True, exist_ok=True)
            todo.append((o, [cc, *flags, *where, *inc, *pic, "-c", "-o", o, s]))
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        for (o, _), said in zip(todo, pool.map(lambda t: run(t[1]), todo)):
            if "shramko" in said:
                warnings.append(said)
    if "analog_view" in units:
        u, view = units["analog_view"], dest / "analog_view"
        objects = [o for o, _ in todo if o.parent.name == "analog_view"]
        run([cc, A55, *COMMON, "-fPIE", "-pie", *LINK, "-Qunused-arguments", "-o", view, *objects, *["-l" + n for n in u.get("libs", [])]])
        run([strip, "--strip-all", view])
    if only is None:
        for name, img in spec.get("images", {}).items():
            o, elf = dest / "obj" / (name + ".o"), dest / "obj" / (name + ".elf")
            run([cc, *M7, *where, *inc, *img.get("cflags", []), "-c", "-o", o, tree / img["src"]])
            run([ld, "-T", tree / img["ld"], "-o", elf, o])
            run([objcopy, "-O", "binary", elf, dest / name])
            if (dest / name).stat().st_size > img["max"]:
                raise BuildError("%s: %d bytes, %d at most" % (name, (dest / name).stat().st_size, img["max"]))
    if warnings:
        raise BuildError("warnings about the add-on:\n" + "\n".join(warnings))
    if any("shramko" in (tree / s).read_text("utf-8") for s in left):
        raise BuildError("the add-on is in a file this build leaves out: %s" % ", ".join(left))
    done = [o for o, _ in todo] + [p for p in dest.iterdir() if p.is_file()]
    return {p.relative_to(dest).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in done}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compiles a tree made by port.py.")
    ap.add_argument("--tree", required=True)
    ap.add_argument("--sdk", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--define", action="append", default=[], metavar="NAME[=VALUE]")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    tools = ndk()
    if not tools:
        print("no Android NDK found: set NDK to its folder", file=sys.stderr)
        return 3
    if ndk_version(tools) != NDK_WANTED:
        print("NDK %s, not %s: the bytes will differ from ours" % (ndk_version(tools), NDK_WANTED))
    try:
        got = build(a.tree, a.sdk, a.out, tools, a.define, jobs=a.jobs)
    except BuildError as e:
        print("FAILED: %s" % e, file=sys.stderr)
        return 1
    for name in sorted(n for n in got if "/" not in n):
        print("%s  %s" % (got[name], name))
    print("%d objects" % sum("/" in n for n in got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
