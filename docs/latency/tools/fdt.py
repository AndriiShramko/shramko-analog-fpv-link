# SPDX-License-Identifier: AGPL-3.0-or-later
"""Minimal FDT (dtb) -> dts-like text dumper. Usage: fdt.py file.dtb > out.dts"""
import struct, sys

def main(path):
    b = open(path, 'rb').read()
    magic, total, off_struct, off_strings, off_rsv, ver, lcv, cpu, sz_str, sz_struct = struct.unpack_from('>10I', b, 0)
    assert magic == 0xd00dfeed, hex(magic)
    p = off_struct
    depth = 0
    out = []
    def cstr(o):
        e = b.index(b'\0', o)
        return b[o:e].decode('latin1')
    while True:
        tok = struct.unpack_from('>I', b, p)[0]; p += 4
        if tok == 1:
            name = cstr(p); p += len(name) + 1; p = (p + 3) & ~3
            out.append('  ' * depth + (name or '/') + ' {')
            depth += 1
        elif tok == 2:
            depth -= 1
            out.append('  ' * depth + '};')
        elif tok == 3:
            ln, no = struct.unpack_from('>II', b, p); p += 8
            val = b[p:p + ln]; p += ln; p = (p + 3) & ~3
            name = cstr(off_strings + no)
            out.append('  ' * depth + name + fmt(val) + ';')
        elif tok == 4:
            continue
        elif tok == 9:
            break
        else:
            raise SystemExit('bad token %x at %x' % (tok, p))
    print('\n'.join(out))

def fmt(v):
    if not v: return ''
    if v[-1] == 0 and len(v) > 1 and all(32 <= c < 127 or c == 0 for c in v) and b'\0\0' not in v[:-1] and v[0] != 0:
        return ' = ' + ', '.join('"%s"' % s.decode() for s in v[:-1].split(b'\0'))
    if len(v) % 4 == 0:
        cells = struct.unpack('>%dI' % (len(v) // 4), v)
        if len(cells) <= 600:
            return ' = <' + ' '.join('0x%x' % c for c in cells) + '>'
        return ' = <' + ' '.join('0x%x' % c for c in cells[:64]) + ' ...(%d cells)>' % len(cells)
    return ' = [' + v[:64].hex(' ') + (' ...(%d bytes)' % len(v) if len(v) > 64 else '') + ']'

if __name__ == '__main__':
    main(sys.argv[1])
