# SPDX-License-Identifier: AGPL-3.0-or-later
"""List the innermost loops (blocks that branch back to themselves or to an earlier label
within a short span) of each function in a clang aarch64 .s file, with instruction counts
and notable instructions.  usage: asmloops.py file.s [func_substr ...]"""
import re
import sys

BRANCH_RE = re.compile(r'^(b\.\w+|b|cbnz|cbz|tbnz|tbz)\s+.*?(\.L\w+)$')

if len(sys.argv) < 2:
    print('usage: asmloops.py file.s [func_substr ...]', file=sys.stderr)
    sys.exit(2)
path = sys.argv[1]
want = sys.argv[2:]
try:
    with open(path, encoding='utf-8', errors='replace') as fh:
        lines = fh.read().splitlines()
except OSError as exc:
    print(f'{path}: {exc.strerror or exc}', file=sys.stderr)
    sys.exit(1)
func = None
blocks = []  # (func, label, [insns])
cur = None
for ln in lines:
    s = ln.strip()
    m = re.match(r'^([A-Za-z_.$][\w.$]*):', s)
    if m:
        name = m.group(1)
        if not name.startswith('.L'):
            func = name
        cur = (func, name, [])
        blocks.append(cur)
        continue
    if not s or s.startswith('.') or s.startswith('//') or s.startswith('@'):
        continue
    if cur is not None:
        insn = s.split('//')[0].strip()
        cur[2].append(insn)
        if BRANCH_RE.match(insn):
            cur = (func, cur[1], [])  # a jump ends the block; the code after it goes on under the same label
            blocks.append(cur)

idx = {}
for i, b in enumerate(blocks):
    idx.setdefault((b[0], b[1]), i)  # a jump to a label goes to its first block
found = 0
for i, (fn, lab, ins) in enumerate(blocks):
    if want and not any(w in (fn or '') for w in want):
        continue
    if not ins:
        continue
    last = ins[-1]
    m = BRANCH_RE.match(last)
    if not m:
        continue
    tgt = m.group(2)
    j = idx.get((fn, tgt))
    if j is None or j > i:
        continue
    body = []
    for k in range(j, i + 1):
        body += blocks[k][2]
    if len(body) > 400:
        continue
    note = []
    for key in ('fdiv', 'frecpe', 'frecps', 'ld4', 'ld2', 'ld1', 'scvtf', 'fcvt', 'bsl', 'bif', 'bit', 'fcsel', 'fmla', 'fmul'):
        c = sum(1 for x in body if x.split()[0].startswith(key))
        if c:
            note.append(f'{key}x{c}')
    vec = sum(1 for x in body if re.search(r'\bv\d+\.(4s|8h|16b|2d|8b|4h|2s)', x))
    print(f'{fn:28s} {tgt:>10s}..{lab:<10s} insns={len(body):4d} vec_insns={vec:4d}  {" ".join(note)}')
    found += 1
if not found:
    print('no loops found')
