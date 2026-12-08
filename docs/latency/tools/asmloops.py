# SPDX-License-Identifier: AGPL-3.0-or-later
"""List the innermost loops (blocks that branch back to themselves or to an earlier label
within a short span) of each function in a clang aarch64 .s file, with instruction counts
and notable instructions.  usage: asmloops.py file.s [func_substr ...]"""
import re
import sys

path = sys.argv[1]
want = sys.argv[2:]
lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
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
        cur[2].append(s.split('//')[0].strip())

idx = {(b[0], b[1]): i for i, b in enumerate(blocks)}
for i, (fn, lab, ins) in enumerate(blocks):
    if want and not any(w in (fn or '') for w in want):
        continue
    if not ins:
        continue
    last = ins[-1]
    m = re.match(r'^(b\.\w+|b|cbnz|cbz|tbnz|tbz)\s+.*?(\.L\w+)$', last)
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
