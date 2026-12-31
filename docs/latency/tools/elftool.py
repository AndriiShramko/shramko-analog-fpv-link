# SPDX-License-Identifier: AGPL-3.0-or-later
"""Minimal ELF64 (aarch64) inspector: dynsym, NEEDED, strings, PLT map, call-site register tracking.
Usage:
  elftool.py info LIB            -> NEEDED, exports (defined), imports (undef)
  elftool.py strings LIB [min]   -> vaddr  string
  elftool.py calls LIB SYM[,SYM] [window] -> every BL to SYM@plt with tracked x0..x3 and nearby strings
  elftool.py xref LIB substr [window] -> code that references a string containing substr (ADRP+ADD)
  elftool.py func LIB addr|sym [n] -> decode n insns from address / exported symbol
"""
import struct, sys, re

def u32(b, o): return struct.unpack_from('<I', b, o)[0]

class Elf:
    def __init__(s, path):
        s.b = open(path, 'rb').read()
        b = s.b
        assert b[:4] == b'\x7fELF' and b[4] == 2
        (s.e_type, s.e_machine, _, s.e_entry, s.e_phoff, s.e_shoff, _, _, s.e_phentsize, s.e_phnum,
         s.e_shentsize, s.e_shnum, s.e_shstrndx) = struct.unpack_from('<HHIQQQIHHHHHH', b, 16)
        s.ph = []
        for i in range(s.e_phnum):
            p_type, p_flags, p_off, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from('<IIQQQQQQ', b, s.e_phoff + i * s.e_phentsize)
            s.ph.append((p_type, p_flags, p_off, p_vaddr, p_filesz, p_memsz))
        s.sh = []
        for i in range(s.e_shnum):
            f = struct.unpack_from('<IIQQQQIIQQ', b, s.e_shoff + i * s.e_shentsize)
            s.sh.append(dict(name=f[0], type=f[1], flags=f[2], addr=f[3], off=f[4], size=f[5], link=f[6], info=f[7], entsize=f[9]))
        if s.sh:
            strt = s.sh[s.e_shstrndx]
            for x in s.sh:
                x['n'] = s.cstr(strt['off'] + x['name'])
        s.secs = {x['n']: x for x in s.sh}
        s.load_dyn()

    def cstr(s, o):
        e = s.b.index(b'\0', o)
        return s.b[o:e].decode('latin1')

    def v2o(s, va):
        for (t, fl, off, va0, fsz, msz) in s.ph:
            if t == 1 and va0 <= va < va0 + fsz:
                return off + va - va0
        return None

    def load_dyn(s):
        s.syms = []
        ds = s.secs.get('.dynsym'); dstr = s.secs.get('.dynstr')
        if ds:
            for i in range(ds['size'] // 24):
                st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from('<IBBHQQ', s.b, ds['off'] + i * 24)
                s.syms.append(dict(name=s.cstr(dstr['off'] + st_name), info=st_info, shndx=st_shndx, value=st_value, size=st_size))
        s.needed = []
        d = s.secs.get('.dynamic')
        if d:
            for i in range(d['size'] // 16):
                tag, val = struct.unpack_from('<qQ', s.b, d['off'] + i * 16)
                if tag == 1: s.needed.append(s.cstr(dstr['off'] + val))
                if tag == 0: break
        # relocations: GOT slot -> symbol
        s.got2sym = {}
        for n in ('.rela.plt', '.rela.dyn'):
            r = s.secs.get(n)
            if not r: continue
            for i in range(r['size'] // 24):
                off, info, add = struct.unpack_from('<QQq', s.b, r['off'] + i * 24)
                si = info >> 32
                if si and si < len(s.syms):
                    s.got2sym[off] = s.syms[si]['name']
        # PLT stubs -> symbol
        s.plt = {}
        p = s.secs.get('.plt')
        if p:
            a = p['addr']
            while a < p['addr'] + p['size']:
                i0 = s.insn(a); i1 = s.insn(a + 4)
                if (i0 & 0x9F00001F) == 0x90000010 and (i1 & 0xFFC003FF) == 0xF9400211:
                    page = adrp_val(i0, a)
                    slot = page + ((i1 >> 10) & 0xFFF) * 8
                    if slot in s.got2sym:
                        s.plt[a] = s.got2sym[slot]
                a += 4
        s.funcs = [(x['name'], x['value']) for x in s.syms if x['shndx'] and x['value'] and (x['info'] & 0xF) == 2]
        s.addr2name = {a: n for n, a in s.funcs}
        s.sym2addr = dict(s.funcs)  # every exported name: two names can share one address
        s.funcs_sorted = sorted(s.addr2name)

    def insn(s, va):
        o = s.v2o(va)
        return u32(s.b, o) if o is not None else 0

    def text_range(s):
        t = s.secs['.text']
        return t['addr'], t['addr'] + t['size']

    def str_at(s, va):
        o = s.v2o(va)
        if o is None: return None
        e = s.b.find(b'\0', o, o + 300)
        if e < 0: return None
        raw = s.b[o:e]
        if len(raw) >= 3 and all(32 <= c < 127 or c in (9, 10) for c in raw):
            return raw.decode()
        return None

    def owner(s, va):
        import bisect
        i = bisect.bisect_right(s.funcs_sorted, va) - 1
        if i >= 0:
            f = s.funcs_sorted[i]
            return '%s+0x%x' % (s.addr2name[f], va - f)
        return '?'


def sext(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v

def adrp_val(i, pc):
    imm = ((i >> 5) & 0x7FFFF) << 2 | ((i >> 29) & 3)
    return (pc & ~0xFFF) + (sext(imm, 21) << 12)

def bitmask(N, imms, immr, size):
    x = (N << 6) | (~imms & 0x3F)
    ln = x.bit_length() - 1
    if ln < 1: return None
    lv = (1 << ln) - 1
    S = imms & lv; R = immr & lv; es = 1 << ln
    w = (1 << (S + 1)) - 1
    w = ((w >> R) | (w << (es - R))) & ((1 << es) - 1)
    out = 0
    for k in range(size // es):
        out |= w << (k * es)
    return out

def decode(e, va, regs):
    """Return text, update regs dict (reg-> int) in place for simple ops."""
    i = e.insn(va)
    rd = i & 31
    sf = i >> 31
    mask = 0xFFFFFFFFFFFFFFFF if sf else 0xFFFFFFFF
    r = 'x' if sf else 'w'
    if (i & 0xFC000000) == 0x94000000:
        t = (va + (sext(i & 0x3FFFFFF, 26) << 2)) & 0xFFFFFFFFFFFFFFFF
        nm = e.plt.get(t) or e.addr2name.get(t) or hex(t)
        for k in range(0, 19): regs.pop(k, None)
        return 'bl %s' % nm
    if (i & 0xFC000000) == 0x14000000:
        t = va + (sext(i & 0x3FFFFFF, 26) << 2)
        return 'b %s' % (e.plt.get(t) or e.addr2name.get(t) or hex(t))
    if (i & 0x7F800000) in (0x52800000, 0x12800000, 0x72800000):
        hw = (i >> 21) & 3; imm = ((i >> 5) & 0xFFFF) << (16 * hw)
        op = (i >> 29) & 3
        if op == 2: regs[rd] = imm & mask; n = 'movz'
        elif op == 0: regs[rd] = (~imm) & mask; n = 'movn'
        else:
            regs[rd] = ((regs.get(rd, 0) & ~(0xFFFF << (16 * hw))) | imm) & mask; n = 'movk'
        return '%s %s%d, #0x%x  ; =0x%x' % (n, r, rd, imm, regs[rd])
    if (i & 0x7F800000) == 0x32000000 and ((i >> 5) & 31) == 31:
        v = bitmask((i >> 22) & 1, (i >> 10) & 0x3F, (i >> 16) & 0x3F, 64 if sf else 32)
        if v is not None:
            regs[rd] = v & mask
            return 'mov %s%d, #0x%x' % (r, rd, v)
    if (i & 0x9F000000) == 0x90000000:
        regs[rd] = adrp_val(i, va)
        return 'adrp x%d, 0x%x' % (rd, regs[rd])
    if (i & 0x9F000000) == 0x10000000:
        imm = ((i >> 5) & 0x7FFFF) << 2 | ((i >> 29) & 3)
        regs[rd] = va + sext(imm, 21)
        st = e.str_at(regs[rd])
        return 'adr x%d, 0x%x%s' % (rd, regs[rd], '  ; "%s"' % st if st else '')
    if (i & 0x7F800000) == 0x11000000:
        rn = (i >> 5) & 31; imm = ((i >> 10) & 0xFFF) << (12 * ((i >> 22) & 1))
        if rn in regs and rn != 31:
            regs[rd] = (regs[rn] + imm) & mask
            st = e.str_at(regs[rd])
            return 'add %s%d, %s%d, #0x%x  ; =0x%x%s' % (r, rd, r, rn, imm, regs[rd], '  "%s"' % st if st else '')
        regs.pop(rd, None)
        return 'add %s%d, %s%d, #0x%x' % (r, rd, r, rn if rn != 31 else 'sp' and 31, imm)
    if (i & 0x7FE0FFE0) == 0x2A0003E0:
        rm = (i >> 16) & 31
        if rm == 31: regs[rd] = 0
        elif rm in regs: regs[rd] = regs[rm] & mask
        else: regs.pop(rd, None)
        return 'mov %s%d, %s%d' % (r, rd, r, rm)
    if (i & 0xFFC00000) in (0xF9400000, 0xB9400000):
        sc = 8 if (i & 0xFFC00000) == 0xF9400000 else 4
        rn = (i >> 5) & 31; off = ((i >> 10) & 0xFFF) * sc
        txt = 'ldr %s%d, [x%d, #0x%x]' % ('x' if sc == 8 else 'w', rd, rn, off)
        if rn in regs and rn != 31:
            a = regs[rn] + off
            if a in e.got2sym: txt += '  ; GOT %s' % e.got2sym[a]
            else:
                o = e.v2o(a)
                if o is not None and o + sc <= len(e.b):
                    v = struct.unpack_from('<Q' if sc == 8 else '<I', e.b, o)[0]
                    txt += '  ; [0x%x]=0x%x' % (a, v)
        regs.pop(rd, None)
        return txt
    if (i & 0xFF000010) == 0x54000000:
        cc = ['eq','ne','hs','lo','mi','pl','vs','vc','hi','ls','ge','lt','gt','le','al','nv'][i & 15]
        return 'b.%s 0x%x' % (cc, va + (sext((i >> 5) & 0x7FFFF, 19) << 2))
    if (i & 0x7E000000) == 0x34000000:
        return '%s %s%d, 0x%x' % ('cbnz' if i & 0x01000000 else 'cbz', r, rd, va + (sext((i >> 5) & 0x7FFFF, 19) << 2))
    if (i & 0x7E000000) == 0x36000000:
        bit = ((i >> 31) << 5) | ((i >> 19) & 31)
        return '%s x%d, #%d, 0x%x' % ('tbnz' if i & 0x01000000 else 'tbz', rd, bit, va + (sext((i >> 5) & 0x3FFF, 14) << 2))
    if (i & 0x7F800000) == 0x51000000 or (i & 0x7F800000) == 0x71000000:
        rn = (i >> 5) & 31; imm = ((i >> 10) & 0xFFF) << (12 * ((i >> 22) & 1))
        if (i & 0x7F800000) == 0x71000000 and rd == 31:
            return 'cmp %s%d, #0x%x' % (r, rn, imm)
        regs.pop(rd, None)
        return 'sub%s %s%d, %s%d, #0x%x' % ('s' if i & 0x20000000 else '', r, rd, r, rn, imm)
    if (i & 0x3B000000) == 0x39000000:
        size = i >> 30; opc = (i >> 22) & 3; rn = (i >> 5) & 31
        off = ((i >> 10) & 0xFFF) << size
        nm = ('str' if opc == 0 else 'ldr') + ['b', 'h', '', ''][size]
        if opc and rd in regs: regs.pop(rd, None)
        return '%s %s%d, [%s, #0x%x]' % (nm, 'x' if size == 3 else 'w', rd, 'sp' if rn == 31 else 'x%d' % rn, off)
    if (i & 0x3B200C00) == 0x38200800:
        size = i >> 30; opc = (i >> 22) & 3; rn = (i >> 5) & 31; rm = (i >> 16) & 31
        nm = ('str' if opc == 0 else 'ldr') + ['b', 'h', '', ''][size]
        if opc: regs.pop(rd, None)
        return '%s %s%d, [x%d, x%d]' % (nm, 'x' if size == 3 else 'w', rd, rn, rm)
    if (i & 0x1F200000) == 0x0B000000 or (i & 0x1F200000) == 0x0A000000:
        ops = {0x0B: 'add', 0x4B: 'sub', 0x2B: 'adds', 0x6B: 'subs', 0x0A: 'and', 0x2A: 'orr', 0x4A: 'eor', 0x6A: 'ands'}
        op = ops.get((i >> 24) & 0x7F, 'alu')
        rn = (i >> 5) & 31; rm = (i >> 16) & 31; sh = (i >> 10) & 63; st = ['lsl', 'lsr', 'asr', 'ror'][(i >> 22) & 3]
        regs.pop(rd, None)
        return '%s %s%d, %s%d, %s%d%s' % (op, r, rd, r, rn, r, rm, (', %s #%d' % (st, sh)) if sh else '')
    if (i & 0x7F800000) == 0x53000000 or (i & 0x7F800000) == 0x13000000:
        regs.pop(rd, None)
        return '%sbfm %s%d, %s%d, #%d, #%d' % ('u' if i & 0x40000000 else 's', r, rd, r, (i >> 5) & 31, (i >> 16) & 63, (i >> 10) & 63)
    if (i & 0x1F200000) == 0x1B000000:
        regs.pop(rd, None)
        return 'madd/msub %s%d, %s%d, %s%d, %s%d' % (r, rd, r, (i >> 5) & 31, r, (i >> 16) & 31, r, (i >> 10) & 31)
    if (i & 0x3E000000) == 0x28000000:
        L = (i >> 22) & 1; rt2 = (i >> 10) & 31; rn = (i >> 5) & 31
        sc = 8 if i >> 31 else 4
        if L: regs.pop(rd, None); regs.pop(rt2, None)
        return '%s %s%d, %s%d, [%s, #%d]' % ('ldp' if L else 'stp', 'x' if sc == 8 else 'w', rd, 'x' if sc == 8 else 'w', rt2, 'sp' if rn == 31 else 'x%d' % rn, sext((i >> 15) & 0x7F, 7) * sc)
    if (i & 0x1FE00000) == 0x1A800000:
        regs.pop(rd, None)
        return 'csel/csinc %s%d' % (r, rd)
    if (i & 0x7FE0FC00) == 0x1AC00800 or (i & 0x7FE0FC00) == 0x1AC00C00:
        regs.pop(rd, None)
        return '%sdiv %s%d, %s%d, %s%d' % ('s' if i & 0x400 else 'u', r, rd, r, (i >> 5) & 31, r, (i >> 16) & 31)
    if (i & 0xFFFFFC1F) == 0xD61F0000: return 'br x%d' % ((i >> 5) & 31)
    if (i & 0x9F000000) == 0x0F000000 or (i & 0x9F000000) == 0x0E000000 or (i & 0x9F000000) == 0x4E000000 or (i & 0xBF000000) == 0x0E000000:
        return 'simd 0x%08x' % i
    if i == 0xD65F03C0: return 'ret'
    if (i & 0xFFFFFC1F) == 0xD63F0000: return 'blr x%d' % ((i >> 5) & 31)
    if (i & 0xFFC07FFF) == 0xA9807BFD or (i & 0xFFC07FFF) == 0xA9007BFD: return 'stp x29, x30, [sp...]'
    # generic: destination clobbered for data-processing / loads
    if (i & 0x0A000000) == 0x0A000000 or (i & 0x1C000000) == 0x10000000 or (i & 0x3A000000) == 0x38000000:
        regs.pop(rd, None)
    return '.word 0x%08x' % i

def fstart(e, va, limit=400):
    a = va
    for _ in range(limit):
        a -= 4
        i = e.insn(a)
        if i == 0xD65F03C0 or (i & 0xFC000000) == 0x14000000 and False:
            return a + 4
        if a in e.addr2name:
            return a
    return va - limit * 4

def show_call(e, va, window):
    st = max(fstart(e, va, window), va - window * 4)
    regs = {}
    lines = []
    a = st
    while a < va:
        lines.append('   %x: %s' % (a, decode(e, a, regs)))
        a += 4
    nm = decode(e, va, {})
    args = ' '.join('x%d=%s' % (k, hex(regs[k]) if k in regs else '?') for k in range(4))
    strs = [ '"%s"' % e.str_at(regs[k]) for k in range(8) if k in regs and e.str_at(regs[k])]
    return lines, '%x [%s]: %s  {%s} %s' % (va, e.owner(va), nm, args, ' '.join(strs))

_HEX_ADDR_RE = re.compile(r'(?:0[xX])?[0-9a-fA-F]+')

def _in_file(e, va):
    o = e.v2o(va)
    return o is not None and o + 4 <= len(e.b)

def _die(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)

def resolve_func_target(e, target):
    if target in e.sym2addr:
        addr = e.sym2addr[target]
        if not _in_file(e, addr):
            _die('elftool: %s: address 0x%x is outside the file' % (target, addr))
        return addr
    if _HEX_ADDR_RE.fullmatch(target):
        addr = int(target, 16)
        if _in_file(e, addr):
            return addr
        if target.lower().startswith('0x'):
            _die('elftool: %s: address is outside the file' % target)
        _die('elftool: %s: unknown function (and outside the file as a hex address)' % target)
    _die('elftool: %s: unknown function' % target)

def resolve_call_targets(e, spec):
    imported = set(e.plt.values()) | {x['name'] for x in e.syms if x['name'] and not x['shndx']}
    exported = set(e.sym2addr) | {x['name'] for x in e.syms if x['name'] and x['shndx'] and x['value']}
    tset = set()
    for target in spec.split(','):
        if target in exported or target in imported:
            tset.update(a for a, n in e.plt.items() if n == target)
            tset.update(a for n, a in e.funcs if n == target)
        elif _HEX_ADDR_RE.fullmatch(target):
            addr = int(target, 16)
            if _in_file(e, addr):
                tset.add(addr)
            elif target.lower().startswith('0x'):
                _die('elftool: %s: address is outside the file' % target)
            else:
                _die('elftool: %s: neither imported nor exported (and outside the file as a hex address)' % target)
        else:
            _die('elftool: %s: neither imported nor exported' % target)
    return tset

# Words needed after LIB, per command (in addition to LIB itself).
REQUIRED_WORDS = {'info': 0, 'strings': 0, 'calls': 1, 'xref': 1, 'func': 1}
WORD_NAMES = {'calls': 'a symbol', 'xref': 'a substring', 'func': 'an address or symbol'}

def _usage_die(msg):
    print('elftool: %s' % msg, file=sys.stderr)
    print(__doc__.strip(), file=sys.stderr)
    sys.exit(2)

def _check_library(path):
    try:
        with open(path, 'rb') as f:
            head = f.read(5)
    except OSError as ex:
        _die('elftool: %s: cannot read file: %s' % (path, ex.strerror or ex))
    if head[:4] != b'\x7fELF' or len(head) < 5 or head[4] != 2:
        _die('elftool: %s: not a 64-bit ELF file' % path)

def main():
    if len(sys.argv) < 2:
        _usage_die('no command given')
    cmd = sys.argv[1]
    if cmd not in REQUIRED_WORDS:
        _usage_die('unknown command %r' % cmd)
    if len(sys.argv) < 3:
        _usage_die('%s needs a library file' % cmd)
    if len(sys.argv) < 3 + REQUIRED_WORDS[cmd]:
        _usage_die('%s needs %s' % (cmd, WORD_NAMES[cmd]))
    path = sys.argv[2]
    _check_library(path)
    e = Elf(path)
    if cmd == 'info':
        print('NEEDED:', ' '.join(e.needed))
        print('PLT imports (%d):' % len(e.plt))
        print('  ' + ' '.join(sorted(set(e.plt.values()))))
        ex = sorted((x['value'], x['name']) for x in e.syms if x['shndx'] and x['value'])
        print('EXPORTS (%d):' % len(ex))
        for v, n in ex: print('  %x %s' % (v, n))
    elif cmd == 'strings':
        mn = int(sys.argv[3]) if len(sys.argv) > 3 else 5
        for sec in ('.rodata', '.data', '.rodata.str1.1', '.rodata.str1.8'):
            x = e.secs.get(sec)
            if not x: continue
            data = e.b[x['off']:x['off'] + x['size']]
            for m in re.finditer(rb'[\x20-\x7e\t\n]{%d,}' % mn, data):
                print('%x %s' % (x['addr'] + m.start(), m.group().decode().replace('\n', '\\n')))
    elif cmd == 'calls':
        tset = resolve_call_targets(e, sys.argv[3])
        window = int(sys.argv[4]) if len(sys.argv) > 4 else 24
        verbose = len(sys.argv) > 5
        lo, hi = e.text_range()
        a = lo
        while a < hi:
            i = e.insn(a)
            if (i & 0xFC000000) in (0x94000000, 0x14000000):
                t = a + (sext(i & 0x3FFFFFF, 26) << 2)
                if t in tset:
                    lines, head = show_call(e, a, window)
                    print(head)
                    if verbose:
                        print('\n'.join(lines[-window:]))
            a += 4
    elif cmd == 'xref':
        sub = sys.argv[3]
        window = int(sys.argv[4]) if len(sys.argv) > 4 else 0
        lo, hi = e.text_range()
        a = lo
        regs = {}
        while a < hi:
            i = e.insn(a)
            if (i & 0x9F000000) == 0x90000000:
                regs[i & 31] = adrp_val(i, a)
            elif (i & 0x7F800000) == 0x11000000 and ((i >> 5) & 31) in regs:
                v = regs[(i >> 5) & 31] + ((i >> 10) & 0xFFF)
                s = e.str_at(v)
                if s and sub in s:
                    print('%x [%s] "%s"' % (a, e.owner(a), s))
                    if window:
                        b = a
                        rr = {}
                        for _ in range(window):
                            b += 4
                            t = decode(e, b, rr)
                            if t.startswith('bl ') or t.startswith('blr'):
                                print('      %x: %s' % (b, t))
            a += 4
    elif cmd == 'func':
        a = resolve_func_target(e, sys.argv[3])
        n = int(sys.argv[4]) if len(sys.argv) > 4 else 60
        regs = {}
        for k in range(n):
            print('%x: %s' % (a + 4 * k, decode(e, a + 4 * k, regs)))

if __name__ == '__main__':
    main()
