# SPDX-License-Identifier: AGPL-3.0-or-later
"""Minimal FDT (dtb) -> dts-like text dumper. Usage: fdt.py file.dtb > out.dts"""
import struct, sys

FDT_MAGIC = b'\xd0\x0d\xfe\xed'
FDT_HEADER_SIZE = 40


def _fail(msg):
    sys.stderr.write(msg + '\n')
    raise SystemExit(1)


def main(path):
    try:
        with open(path, 'rb') as fp:
            b = fp.read()
    except OSError as exc:
        reason = exc.strerror or str(exc)
        _fail('%s: cannot read file (%s)' % (path, reason))

    if len(b) < 4:
        _fail('%s: truncated device tree (%d bytes, shorter than 4-byte magic)' % (path, len(b)))

    if b[:4] != FDT_MAGIC:
        _fail('%s: not a device tree (bad magic %s, expected d0 0d fe ed)' % (path, b[:4].hex(' ')))

    if len(b) < FDT_HEADER_SIZE:
        _fail('%s: truncated device tree header (%d bytes, need at least %d)' % (path, len(b), FDT_HEADER_SIZE))

    magic, total, off_struct, off_strings, off_rsv, ver, lcv, cpu, sz_str, sz_struct = struct.unpack_from('>10I', b, 0)
    if total < FDT_HEADER_SIZE:
        _fail('%s: invalid device tree header (totalsize %d < %d)' % (path, total, FDT_HEADER_SIZE))
    if len(b) < total:
        _fail('%s: truncated device tree (file is %d bytes, header totalsize is %d)' % (path, len(b), total))

    if off_struct > total or off_strings > total:
        _fail('%s: truncated or corrupt device tree (block offset exceeds totalsize %d)' % (path, total))
    struct_end = off_struct + sz_struct if sz_struct else total
    strings_end = off_strings + sz_str if sz_str else total
    if struct_end > total or strings_end > total:
        _fail('%s: truncated device tree (block extends beyond totalsize %d)' % (path, total))

    p = off_struct
    depth = 0
    out = []

    def cstr(o, limit):
        if o < 0 or o >= limit:
            _fail('%s: truncated device tree (string offset 0x%x out of bounds)' % (path, o))
        try:
            e = b.index(b'\0', o, limit)
        except ValueError:
            _fail('%s: truncated device tree (unterminated string at offset 0x%x)' % (path, o))
        return b[o:e].decode('latin1')

    while True:
        if p + 4 > struct_end:
            _fail('%s: truncated device tree (unexpected end of struct block at 0x%x)' % (path, p))
        tok = struct.unpack_from('>I', b, p)[0]; p += 4
        if tok == 1:
            name = cstr(p, struct_end); p += len(name) + 1; p = (p + 3) & ~3
            out.append('  ' * depth + (name or '/') + ' {')
            depth += 1
        elif tok == 2:
            if depth == 0:
                _fail('%s: corrupt device tree (unexpected end-node token at 0x%x)' % (path, p - 4))
            depth -= 1
            out.append('  ' * depth + '};')
        elif tok == 3:
            if p + 8 > struct_end:
                _fail('%s: truncated device tree (incomplete property header at 0x%x)' % (path, p))
            ln, no = struct.unpack_from('>II', b, p); p += 8
            if p + ln > struct_end:
                _fail('%s: truncated device tree (property value needs %d bytes at 0x%x)' % (path, ln, p))
            val = b[p:p + ln]; p += ln; p = (p + 3) & ~3
            name = cstr(off_strings + no, strings_end)
            out.append('  ' * depth + name + fmt(val) + ';')
        elif tok == 4:
            continue
        elif tok == 9:
            break
        else:
            _fail('%s: corrupt device tree (bad token 0x%x at 0x%x)' % (path, tok, p - 4))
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
    if len(sys.argv) != 2:
        sys.stderr.write('Usage: fdt.py <file.dtb>\n')
        raise SystemExit(2)
    main(sys.argv[1])
