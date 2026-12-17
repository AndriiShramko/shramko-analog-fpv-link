#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pack the logs of one or two run folders into a zip for a tester report (issue #57).

    python -X utf8 collect_report.py <run folder> [<second run folder>]

Prints the path of the zip (next to the run folder, named analog-report-<run>.zip). Only text logs go in. Before
they do, personal details are masked: the user's folder name in paths, the user name, the computer name, adb serial
numbers and other serials, MAC addresses, e-mail addresses and tokens. The masking is done with plain regular expressions on this machine; nothing is sent anywhere.
Looks at the zip before you attach it: it is a normal zip, every file is plain text.
"""
import getpass
import os
import platform
import re
import sys
import zipfile

MAX_FILE = 5 * 1024 * 1024
SKIP_DIRS = {"bringup_work", "__pycache__"}
SKIP_EXT = {".py", ".bin", ".zip", ".exe", ".pyc"}


def masks():
    user = ""
    try:
        user = getpass.getuser()
    except Exception:
        pass
    rules = [
        (re.compile(r"([A-Za-z]:)[/\\]Users[/\\][^/\\\s\"'<>|:*?]+"), r"\1/Users/<user>"),
        (re.compile(r"/Users/[^/\\\s\"'<]+"), "/Users/<user>"),
        (re.compile(r"/home/[^/\\\s\"'<]+"), "/home/<user>"),
        (re.compile(r"(?im)^([ \t]*)[0-9A-Za-z]{8,40}([ \t]+(?:device|offline|unauthorized|recovery)\b)"), r"\1XXXXXXXXXXXX\2"),
        (re.compile(r"(?i)(serial[a-z_ .]*[:=][ \t]*)[0-9A-Za-z._-]{4,}"), r"\1XXXXXXXX"),
        (re.compile(r"(?i)(ro\.(?:boot\.)?serialno[:=\] \t\[]*)[0-9A-Za-z]{4,}"), r"\1XXXXXXXX"),
        (re.compile(r"(?i)(\b(?:sn|s/n)[ \t]*[:=][ \t]*)[0-9A-Za-z]{6,}"), r"\1XXXXXXXX"),
        (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"), "<e-mail>"),
        (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,})"), "<token>"),
        (re.compile(r"(?i)\b((?:token|api[_-]?key|secret|password|passwd|authorization)[\"']?[ \t]*[:=][ \t]*)(?:bearer[ \t]+)?[^\s\"',;]{6,}"), r"\1<hidden>"),
        (re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"), "XX:XX:XX:XX:XX:XX"),
    ]
    if len(user) >= 4:   # the bare name only as a whole word: a short name would hit ordinary words
        rules.append((re.compile(r"(?<![A-Za-z0-9])" + re.escape(user) + r"(?![A-Za-z0-9])", re.I), "<user>"))
    pc = os.environ.get("COMPUTERNAME", "") or platform.node().split(".")[0]
    if len(pc) >= 4 and pc.lower() != user.lower():
        rules.append((re.compile(r"(?<![A-Za-z0-9])" + re.escape(pc) + r"(?![A-Za-z0-9])", re.I), "<pc>"))
    return rules


def mask(text, rules):
    for rx, rep in rules:
        text = rx.sub(rep, text)
    return text


def read_text(path):
    with open(path, "rb") as fh:
        raw = fh.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE or b"\x00" in raw[:4096]:
        return None
    return raw.decode("utf-8", errors="replace")


def main(argv):
    if not argv:
        print(__doc__)
        return 64
    runs = [os.path.abspath(a) for a in argv]
    for r in runs:
        if not os.path.isdir(r):
            print("not a folder: " + r, file=sys.stderr)
            return 1
    rules = masks()
    out = os.path.join(os.path.dirname(runs[0]), "analog-report-" + os.path.basename(runs[0]) + ".zip")
    env = [
        "Shramko Analog FPV Link v0.4.2-alpha one-click report (logs are masked: user name, serials, MAC addresses)",
        "run folders: " + ", ".join(os.path.basename(r) for r in runs),
        "host: %s %s, python %s" % (platform.system(), platform.release(), platform.python_version()),
        "",
        "Please add to your report (by hand):",
        "  goggles firmware, camera and video transmitter (model, channel, power), distance, what you saw",
        "  (picture, bands, colour, delay), whether the picture stayed up, how the stop went.",
    ]
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("REPORT-INFO.txt", "\n".join(env) + "\n")
        for r in runs:
            base = os.path.basename(r)
            for dirpath, dirs, names in os.walk(r):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for name in sorted(names):
                    if os.path.splitext(name)[1].lower() in SKIP_EXT or name.startswith("."):
                        continue
                    p = os.path.join(dirpath, name)
                    text = read_text(p)
                    if text is None:
                        continue
                    rel = os.path.relpath(p, r).replace(os.sep, "/")
                    z.writestr(base + "/" + rel, mask(text, rules))
                    n += 1
    if n == 0:
        os.remove(out)
        return 1
    print(out.replace(os.sep, "/"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
