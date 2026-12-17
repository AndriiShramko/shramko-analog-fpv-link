#!/usr/bin/env python3
# launcher_exe.py - entry point of the one-click .exe (issue #98).
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The .exe is START-HERE-WINDOWS.cmd as a single double-clickable file: it runs the very same
# _oneclick\launcher.ps1 (same questions, same checks, same restore) from the files bundled next
# to it. PyInstaller unpacks the bundle into sys._MEIPASS; the layout inside mirrors the zip:
#     <bundle root>\_oneclick\launcher.ps1 (+ tools.json, oneclick_run.sh, collect_report.py)
#     <bundle root>\_app\            the tested v0.3.1 start script and its programs
#     <bundle root>\SAFETY.md, DISCLAIMER.md
# Nothing else is downloaded or started beyond what launcher.ps1 already does.
import os
import subprocess
import sys


def bundle_root():
    # Inside the frozen .exe the files live in PyInstaller's unpack folder; run from a source
    # checkout (python launcher_exe.py) they live one level up, next to exe/.
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    root = bundle_root()
    ps1 = os.path.join(root, '_oneclick', 'launcher.ps1')
    if not os.path.isfile(ps1):
        sys.stderr.write('launcher.ps1 was not found next to the .exe (%s).\n' % ps1)
        return 1
    # Same call as START-HERE-WINDOWS.cmd: powershell -NoProfile -ExecutionPolicy Bypass -File.
    rc = subprocess.call(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                          '-File', ps1] + sys.argv[1:], cwd=root)
    if rc != 0:
        # The .cmd pauses on error so the window does not vanish; launcher.ps1 usually pauses
        # itself (Finish), this is the fallback for a crash before it gets there.
        try:
            input('Press Enter to close this window')
        except EOFError:
            pass    # non-interactive run (a test piping stdin): nothing to wait for
    return rc


if __name__ == '__main__':
    sys.exit(main())