# SPDX-License-Identifier: AGPL-3.0-or-later
# ap_elfinfo.py -- print entry, sections and chosen symbols of an ELF32 little-endian file (no pyelftools here).
# Usage: python3 -P ap_elfinfo.py file.elf [symbol ...]
import struct
import sys


def main():
    path = sys.argv[1]
    want = sys.argv[2:]
    d = open(path, 'rb').read()
    if d[:4] != b'\x7fELF' or d[4] != 1:
        sys.exit('not ELF32')
    (e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize, e_phentsize, e_phnum,
     e_shentsize, e_shnum, e_shstrndx) = struct.unpack_from('<HHIIIIIHHHHHH', d, 16)
    secs = []
    for i in range(e_shnum):
        secs.append(struct.unpack_from('<IIIIIIIIII', d, e_shoff + i * e_shentsize))
    shstr = secs[e_shstrndx]

    def nm(tab, off):
        s = tab[4] + off
        return d[s:d.index(b'\0', s)].decode()

    print('entry 0x%08x machine %d' % (e_entry, e_machine))
    symtab = strtab = None
    for s in secs:
        name = nm(shstr, s[0])
        if s[1] == 2:
            symtab = s
            strtab = secs[s[6]]
        if name in ('.text', '.bss', '.data', '.rodata'):
            print('%-8s addr 0x%08x size %6d (0x%x)' % (name, s[3], s[5], s[5]))
    if symtab and want:
        n = symtab[5] // 16
        found = {}
        for i in range(n):
            st_name, st_value, st_size, st_info, st_other, st_shndx = struct.unpack_from('<IIIBBH', d, symtab[4] + i * 16)
            nmx = nm(strtab, st_name)
            if nmx in want:
                found[nmx] = (st_value, st_size)
        for w in want:
            if w in found:
                print('sym %-20s 0x%08x size %d' % (w, found[w][0], found[w][1]))
            else:
                print('sym %-20s (not found)' % w)


main()
