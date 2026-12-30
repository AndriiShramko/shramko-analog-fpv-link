# SPDX-License-Identifier: AGPL-3.0-or-later
"""An adb for tests that writes down every call, as a program any code can start by its name: adb.exe on Windows, where a
.cmd would not be found on PATH."""
import io
import json
import os
import platform
import sys
import zipfile
from pathlib import Path

import pytest

CODE = '''import json, os, sys
with open(%r, "a", encoding="utf-8") as f:
    f.write(json.dumps([%r, sys.argv[1:], os.environ.get("ADB_SERVER_SOCKET")]) + "\\n")
print("List of devices attached" if sys.argv[1:2] == ["devices"] else "Android Debug Bridge version 1.0.41")
sys.exit(%d)
'''


def stand_in(folder, record, name='stand-in', code=0):
    """The path of an adb in `folder` that adds [name, its arguments, ADB_SERVER_SOCKET] to the file `record`, answers
    `devices` with an empty list and ends with `code`."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    text = CODE % (str(record), name, code)
    if os.name != 'nt':
        (folder / 'adb.py').write_text(text, encoding='utf-8')
        adb = folder / 'adb'
        adb.write_text('#!/bin/sh\nexec "%s" -I "%s" "$@"\n' % (sys.executable, folder / 'adb.py'), encoding='utf-8')
        adb.chmod(0o755)
        return adb
    # what pip makes for a command of a Python package: a small starter, the Python to use, and the program as a zip
    distlib = pytest.importorskip('pip._vendor.distlib')
    starter = Path(distlib.__file__).with_name('t64-arm.exe' if platform.machine() == 'ARM64' else 't64.exe')
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, 'w') as z:
        z.writestr('__main__.py', text)
    adb = folder / 'adb.exe'
    adb.write_bytes(starter.read_bytes() + b'#!"%s" -I\n' % os.fsencode(sys.executable) + packed.getvalue())
    return adb


def calls(record):
    """[name, arguments, ADB_SERVER_SOCKET] of every call so far."""
    record = Path(record)
    return [json.loads(ln) for ln in record.read_text(encoding='utf-8').splitlines()] if record.exists() else []
