#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Does licence_note.py put the note where it belongs, once, and leave every other byte alone? Usage: python -X utf8 tools/licence_note_test.py

With --red it runs over a copy of the script that has a fault (it forgets the file's line ends): then this has to fail."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
NOTE = 'SPDX-License-Identifier: AGPL-3.0-or-later'

# name: (before, after); after None: the file must stay as it is
FILES = {
    'plain.py': (b'import os\nprint(1)\n', b'# %s\nimport os\nprint(1)\n'),
    'crlf.py': (b'#!/usr/bin/env python3\r\n# -*- coding: cp1251 -*-\r\nprint("\xcf")\r\n',
                b'#!/usr/bin/env python3\r\n# -*- coding: cp1251 -*-\r\n# %s\r\nprint("\xcf")\r\n'),
    'run.sh': (b'#!/bin/bash\nset -e\n', b'#!/bin/bash\n# %s\nset -e\n'),
    'only.sh': (b'#!/bin/bash', b'#!/bin/bash\n# %s\n'),
    'no_ending': (b'#!/bin/sh\ntrue\n', b'#!/bin/sh\n# %s\ntrue\n'),
    'a.c': (b'#define _GNU_SOURCE\n', b'/* %s */\n#define _GNU_SOURCE\n'),
    'page.html': (b'<!doctype html>\n<html></html>\n', b'<!doctype html>\n<!-- %s -->\n<html></html>\n'),
    'mark.py': (b'\xef\xbb\xbfprint(1)\r\n', b'\xef\xbb\xbf# %s\r\nprint(1)\r\n'),
    'wide.ps1': (b'\xff\xfe' + 'Get-Item\r\n'.encode('utf-16-le'), b'\xff\xfe' + ('# %s\r\nGet-Item\r\n' % NOTE).encode('utf-16-le')),
    'go.cmd': (b'@echo off\r\necho 1\r\n', b'@echo off\r\n@rem %s\r\necho 1\r\n'),
    'has.py': (b'"""A word.\nSPDX-License-Identifier: AGPL-3.0-or-later"""\n', None),
    'has.h': (b'/*\n * a.h\n * SPDX-License-Identifier: AGPL-3.0-or-later\n */\n', None),
    'says.py': (b'print("SPDX-License-Identifier: MIT")\n', b'# %s\nprint("SPDX-License-Identifier: MIT")\n'),
    'mit.py': (b'# SPDX-License-Identifier: MIT\nprint(1)\n', None),
    'theirs.c': (b'/* Copyright (c) 2020 Somebody */\nint a;\n', None),
    'sub/LICENSE': (b'MIT License\n', None),
    'sub/deep/b.py': (b'print(2)\n', None),
    'data.json': (b'{}\n', None),
    'empty.py': (b'', None),
}


def main():
    tool = os.path.join(HERE, 'licence_note.py')
    bad = []
    with tempfile.TemporaryDirectory() as top:
        if '--red' in sys.argv:
            with open(tool, encoding='utf-8', newline='') as f:
                text = f.read()
            cut = "end = end.group(0) if end else '\\n'"
            assert cut in text
            tool = os.path.join(top, 'red.py')
            with open(tool, 'w', encoding='utf-8', newline='') as f:
                f.write(text.replace(cut, "end = '\\n'"))
        root = os.path.join(top, 'repo')
        for name, (before, _) in FILES.items():
            os.makedirs(os.path.dirname(os.path.join(root, name)), exist_ok=True)
            with open(os.path.join(root, name), 'wb') as f:
                f.write(before)

        def call(*words):
            p = subprocess.run([sys.executable, '-X', 'utf8', tool, *words, root], stdout=subprocess.PIPE, text=True, encoding='utf-8')
            return p.returncode, p.stdout

        def want(name):
            before, after = FILES[name]
            return before if after is None else after.replace(b'%s', NOTE.encode())

        def differ(of):
            return [n for n in FILES if open(os.path.join(root, n), 'rb').read() != of(n)]

        lacking = sum(1 for _, after in FILES.values() if after is not None)
        code, said = call('--check')
        if code != 1 or 'lacks %d theirs 3' % lacking not in said or differ(lambda n: FILES[n][0]):
            bad.append('check before: exit %d, %s' % (code, said.splitlines()[-1]))
        for turn in ('first', 'second'):
            code, said = call('--write')
            if code or 'written %d' % (lacking if turn == 'first' else 0) not in said:
                bad.append('%s write: exit %d, %s' % (turn, code, said.splitlines()[-1]))
            bad += ['%s write, bytes of %s' % (turn, n) for n in differ(want)]
        code, said = call('--check')
        if code:
            bad.append('check after: exit %d' % code)
    for b in bad:
        print('BAD ', b)
    print('NUMBER licence_note_bad %d of %d files' % (len(bad), len(FILES)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
