#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every source file says its licence in one line. This looks for files that do not, and can put the line in.

  python -X utf8 tools/licence_note.py --check [FOLDER]     lists what lacks the note; exit 1 when there is any. Writes nothing
  python -X utf8 tools/licence_note.py --write [FOLDER]     puts the note into those, then checks again. Twice does no harm

FOLDER: a checkout or a folder of one (then git says which files are ours), or any unpacked copy; without it, the repo this file lies in.
The note goes to the top, after a line that has to stay first (#!, the coding of a Python file, <!doctype>, <?xml ?>, @charset, @echo off).
Bytes that are there are not touched: line ends, byte order mark, UTF-16 and the rest of the file stay as they are.

Never written to, only listed as somebody else's: a file whose note names another licence, one that has a copyright line and no note, and
every file without a note in a folder with a LICENSE of its own. What cannot hold a comment (json, txt, ...) is counted: LICENSE covers it.
"""
import argparse
import os
import re
import subprocess
import sys

OURS = 'AGPL-3.0-or-later'
HASH = {'.py', '.sh', '.bash', '.ps1', '.psm1', '.yml', '.yaml', '.toml', '.cmake', '.mk'}
STAR = {'.c', '.h', '.cc', '.cpp', '.hpp', '.cu', '.js', '.mjs', '.ts', '.css', '.java', '.kt', '.rs', '.glsl', '.vert', '.frag'}
ANGLE = {'.html', '.htm', '.svg', '.xml'}
BATCH = {'.bat', '.cmd'}
HASH_NAMES = {'Makefile', 'CMakeLists.txt', 'Dockerfile'}
NOTE = re.compile(r'^[\s/*#;<!\-"\']*(?:@?rem\s+)?SPDX-License-Identifier:[ \t]*([^\r\n]+)', re.M | re.I)
SOMEBODY = re.compile(r'copyright|\(c\)\s*(?:19|20)\d\d|licen[cs]ed under|permission is hereby granted|all rights reserved|'
                      r'GNU (?:Affero |Lesser )?General Public', re.I)
FIRST = {                       # lines that have to stay before the note, one after another
    'hash': [r'#!.*', r'[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+.*'],
    'star': [r'#!.*', r'@charset .*'],
    'angle': [r'\s*<\?xml.*\?>[ \t]*', r'\s*<!doctype[^>]*>[ \t]*'],
    'batch': [r'@echo off[ \t]*'],
}
SAY = {'hash': '# %s', 'star': '/* %s */', 'angle': '<!-- %s -->', 'batch': '@rem %s'}


def kind_of(path, text):
    name = os.path.basename(path)
    end = os.path.splitext(name)[1].lower()
    if name in HASH_NAMES or end in HASH:
        return 'hash'
    for ends, kind in ((STAR, 'star'), (ANGLE, 'angle'), (BATCH, 'batch')):
        if end in ends:
            return kind
    return 'hash' if not end and text.startswith('#!') else None


def read(path):
    """The file's mark, the name of its coding and its text; every byte comes back when the text is coded again."""
    with open(path, 'rb') as f:
        data = f.read()
    for mark, coding in ((b'\xef\xbb\xbf', 'utf-8'), (b'\xff\xfe', 'utf-16-le'), (b'\xfe\xff', 'utf-16-be')):
        if data.startswith(mark):
            break
    else:
        mark, coding = b'', 'utf-8'
    try:
        text = data[len(mark):].decode(coding)
        if text.encode(coding) == data[len(mark):]:
            return mark, coding, text
    except UnicodeDecodeError:
        pass
    return b'', 'latin-1', data.decode('latin-1')


def in_git(root):
    """Has git a word on this folder? The root of a checkout, or a folder in one that holds files git keeps. A copy unpacked somewhere in a checkout is none: git would call it empty."""
    if os.path.exists(os.path.join(root, '.git')):
        return True
    try:
        got = subprocess.run(['git', '-C', root, 'ls-files', '-z', '--cached'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return got.returncode == 0 and bool(got.stdout)


def files_of(root):
    if in_git(root):
        out = subprocess.run(['git', '-C', root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], check=True, stdout=subprocess.PIPE)
        names = [n.decode('utf-8') for n in out.stdout.split(b'\0') if n]
    else:
        names = []
        for folder, under, here in os.walk(root):
            under[:] = [d for d in under if d not in ('.git', '__pycache__', 'build', 'out')]
            names += [os.path.relpath(os.path.join(folder, n), root) for n in here]
    names = sorted({n.replace('\\', '/') for n in names})
    return [n for n in names if os.path.isfile(os.path.join(root, n)) and not os.path.islink(os.path.join(root, n))]


def own_licence(root, name, seen):
    """Has a folder between the root and this file a LICENSE of its own? Then what lies there may be somebody else's."""
    folder = os.path.dirname(name)
    while folder:
        if folder not in seen:
            seen[folder] = any(re.match(r'(licen[cs]e|copying)', n, re.I) for n in os.listdir(os.path.join(root, folder))
                               if os.path.isfile(os.path.join(root, folder, n)))
        if seen[folder]:
            return True
        folder = os.path.dirname(folder)
    return False


def judge(root, name, seen):
    """('has' | 'lacks' | 'theirs' | 'none' | 'empty', a word on it)"""
    _, _, text = read(os.path.join(root, name))
    kind = kind_of(name, text)
    if not kind:
        return 'none', os.path.splitext(name)[1].lower() or os.path.basename(name)
    if not text.strip():
        return 'empty', ''
    note = NOTE.search(text)
    if note:
        value = re.split(r'\s*(?:\*/|-->|"""|\'\'\')', note.group(1))[0].strip().rstrip('.')
        return ('has', '') if value == OURS else ('theirs', 'note says ' + value)
    if own_licence(root, name, seen):
        return 'theirs', 'a LICENSE of its own lies beside it'
    head = '\n'.join(text.splitlines()[:60])
    line = SOMEBODY.search(head)
    if line:
        return 'theirs', 'line %d has "%s" and no note' % (head.count('\n', 0, line.start()) + 1, line.group(0))
    return 'lacks', kind


def write(path, kind):
    mark, coding, text = read(path)
    end = re.search(r'\r\n|\n|\r', text)
    end = end.group(0) if end else '\n'
    at = 0
    for first in FIRST[kind]:
        line = re.compile(r'(%s)(\r\n|\n|\r|\Z)' % first, re.I).match(text, at)
        if line:
            at = line.end()
    before = text[:at]
    if before and before[-1] not in '\r\n':
        before += end
    said = SAY[kind] % ('SPDX-License-Identifier: ' + OURS)
    with open(path, 'wb') as f:
        f.write(mark + (before + said + end + text[at:]).encode(coding))


def look(root):
    seen, found = {}, {'has': [], 'lacks': [], 'theirs': [], 'none': [], 'empty': []}
    for name in files_of(root):
        state, word = judge(root, name, seen)
        found[state].append((name, word))
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    way = ap.add_mutually_exclusive_group(required=True)
    way.add_argument('--check', action='store_true')
    way.add_argument('--write', action='store_true')
    ap.add_argument('folder', nargs='?', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--short', action='store_true', help='counts only')
    a = ap.parse_args()
    found = look(a.folder)
    written = 0
    if a.write:
        for name, kind in found['lacks']:
            write(os.path.join(a.folder, name), kind)
            written += 1
        found = look(a.folder)
    if not a.short:
        for name, _ in found['lacks']:
            print('lacks   %s' % name)
        for name, word in found['theirs']:
            print('theirs  %s (%s)' % (name, word))
        ends = [w for _, w in found['none']]
        print('no room for a note: ' + (', '.join('%s %d' % (e, ends.count(e)) for e in sorted(set(ends))) or 'none'))
    print('NUMBER licence_note has %d lacks %d theirs %d written %d' % (len(found['has']), len(found['lacks']), len(found['theirs']), written))
    return 1 if found['lacks'] else 0


if __name__ == '__main__':
    sys.exit(main())
