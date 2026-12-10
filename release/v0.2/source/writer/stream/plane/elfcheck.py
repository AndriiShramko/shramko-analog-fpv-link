# SPDX-License-Identifier: AGPL-3.0-or-later
# elfcheck.py -- checks that an aarch64 executable is loadable by bionic's /system/bin/linker64.
# Part of shramko-analog-fpv-link (lane C).
# usage: python3 -P elfcheck.py <exe> <stub libc.so> [<stub libdl.so> ...]
# Checks: ET_DYN PIE for EM_AARCH64; PT_INTERP=/system/bin/linker64; PT_PHDR; no PT_TLS; no W+X segment;
# non-executable stack; DT_NEEDED only stub sonames; DT_HASH or DT_GNU_HASH; no DT_TEXTREL/DF_TEXTREL; no DT_RELR;
# no DT_VERNEED; relocations only RELATIVE/GLOB_DAT/JUMP_SLOT/ABS64 (no COPY, TLS, IRELATIVE); every undefined
# dynamic symbol exported by a stub; no STT_TLS symbols; entry in an executable PT_LOAD; Android ident note.
import struct
import sys

PT_LOAD, PT_DYNAMIC, PT_INTERP, PT_NOTE, PT_PHDR, PT_TLS = 1, 2, 3, 4, 6, 7
PT_GNU_STACK = 0x6474E551
DT = dict(NEEDED=1, PLTRELSZ=2, HASH=4, STRTAB=5, SYMTAB=6, RELA=7, RELASZ=8, STRSZ=10, SONAME=14, RPATH=15,
          REL=17, TEXTREL=22, JMPREL=23, FLAGS=30, RUNPATH=29, RELR=36, GNU_HASH=0x6FFFFEF5, VERNEED=0x6FFFFFFE,
          ANDROID_RELR=0x6FFFE000, ANDROID_RELA=0x60000011, FLAGS_1=0x6FFFFFFB, DEBUG=21)
RELOC_OK = {257: "ABS64", 1025: "GLOB_DAT", 1026: "JUMP_SLOT", 1027: "RELATIVE"}


class Elf:
    def __init__(self, path):
        self.b = open(path, "rb").read()
        b = self.b
        if b[:4] != b"\x7fELF" or b[4] != 2 or b[5] != 1:
            raise SystemExit(f"{path}: not ELF64 LE")
        (self.type, self.machine, _, self.entry, self.phoff, self.shoff, _, _, self.phentsize, self.phnum,
         self.shentsize, self.shnum, self.shstrndx) = struct.unpack_from("<HHIQQQIHHHHHH", b, 16)
        self.ph = [struct.unpack_from("<IIQQQQQQ", b, self.phoff + i * self.phentsize) for i in range(self.phnum)]
        self.sh = [struct.unpack_from("<IIQQQQIIQQ", b, self.shoff + i * self.shentsize) for i in range(self.shnum)]

    def v2o(self, va):
        for (t, fl, off, vaddr, pa, fsz, msz, al) in self.ph:
            if t == PT_LOAD and vaddr <= va < vaddr + fsz:
                return off + va - vaddr
        raise ValueError(hex(va))

    def cstr(self, off):
        return self.b[off:self.b.index(b"\0", off)].decode()

    def dynsyms(self):
        out = []
        for (name, t, fl, addr, off, size, link, info, al, ent) in self.sh:
            if t == 11:  # SHT_DYNSYM
                stroff = self.sh[link][4]
                for i in range(1, size // ent):
                    st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from("<IBBHQQ", self.b, off + i * ent)
                    out.append((self.cstr(stroff + st_name), st_info >> 4, st_info & 15, st_shndx))
        return out

    def dynamic(self):
        for (t, fl, off, vaddr, pa, fsz, msz, al) in self.ph:
            if t == PT_DYNAMIC:
                ents = []
                for i in range(fsz // 16):
                    tag, val = struct.unpack_from("<qQ", self.b, off + 16 * i)
                    if tag == 0:
                        break
                    ents.append((tag, val))
                return ents
        return []


def main():
    exe = Elf(sys.argv[1])
    stub_exports, stub_sonames = set(), set()
    for p in sys.argv[2:]:
        s = Elf(p)
        d = dict(s.dynamic())
        stub_sonames.add(s.cstr(s.v2o(d[DT["STRTAB"]]) + d[DT["SONAME"]]))
        stub_exports |= {n for (n, bind, typ, shndx) in s.dynsyms() if shndx != 0 and n}
    fails, notes = [], []

    def need(c, msg):
        (notes if c else fails).append(msg)

    need(exe.type == 3, f"e_type ET_DYN (PIE) [{exe.type}]")
    need(exe.machine == 183, f"e_machine EM_AARCH64 [{exe.machine}]")
    types = [p[0] for p in exe.ph]
    interp = [exe.b[p[2]:p[2] + p[5]].rstrip(b"\0").decode() for p in exe.ph if p[0] == PT_INTERP]
    need(interp == ["/system/bin/linker64"], f"PT_INTERP {interp}")
    need(PT_PHDR in types, "PT_PHDR present")
    need(PT_TLS not in types, "no PT_TLS")
    wx = [p for p in exe.ph if p[0] == PT_LOAD and (p[1] & 3) == 3]
    need(not wx, f"no W+X PT_LOAD ({len([p for p in exe.ph if p[0] == PT_LOAD])} PT_LOAD)")
    gs = [p for p in exe.ph if p[0] == PT_GNU_STACK]
    need(bool(gs) and not (gs[0][1] & 1), "PT_GNU_STACK non-executable")
    ent_ok = any(p[0] == PT_LOAD and (p[1] & 1) and p[3] <= exe.entry < p[3] + p[6] for p in exe.ph)
    need(ent_ok, f"entry 0x{exe.entry:x} in an executable PT_LOAD")
    note = any(p[0] == PT_NOTE and b"Android\0" in exe.b[p[2]:p[2] + p[5]] for p in exe.ph)
    need(note, ".note.android.ident (Android API note) present")

    dyn = exe.dynamic()
    d = {}
    for tag, val in dyn:
        d.setdefault(tag, []).append(val)
    strtab = exe.v2o(d[DT["STRTAB"]][0])
    needed = [exe.cstr(strtab + v) for v in d.get(DT["NEEDED"], [])]
    need(set(needed) <= stub_sonames and needed, f"DT_NEEDED {needed}")
    need(DT["HASH"] in d or DT["GNU_HASH"] in d,
         f"hash tables: {'DT_HASH ' if DT['HASH'] in d else ''}{'DT_GNU_HASH' if DT['GNU_HASH'] in d else ''}")
    need(DT["TEXTREL"] not in d and not (d.get(DT["FLAGS"], [0])[0] & 4), "no DT_TEXTREL / DF_TEXTREL")
    need(DT["RELR"] not in d and DT["ANDROID_RELR"] not in d and DT["ANDROID_RELA"] not in d, "no RELR/packed relocs")
    need(DT["VERNEED"] not in d, "no DT_VERNEED (unversioned imports bind to bionic default versions)")
    need(DT["REL"] not in d, "RELA only")
    need(DT["RPATH"] not in d and DT["RUNPATH"] not in d, "no RPATH/RUNPATH")

    counts = {}
    for (rtag, stag) in ((DT["RELA"], DT["RELASZ"]), (DT["JMPREL"], DT["PLTRELSZ"])):
        if rtag in d:
            off, sz = exe.v2o(d[rtag][0]), d[stag][0]
            for i in range(sz // 24):
                r_off, r_info, r_add = struct.unpack_from("<QQq", exe.b, off + 24 * i)
                t = r_info & 0xFFFFFFFF
                counts[RELOC_OK.get(t, f"BAD{t}")] = counts.get(RELOC_OK.get(t, f"BAD{t}"), 0) + 1
    need(all(not k.startswith("BAD") for k in counts), f"relocations {counts}")

    syms = exe.dynsyms()
    und = sorted(n for (n, bind, typ, shndx) in syms if shndx == 0 and n)
    unres = [n for n in und if n not in stub_exports]
    need(not unres, f"{len(und)} undefined dynamic symbols, unresolved by stubs: {unres}")
    tls = [n for (n, bind, typ, shndx) in syms if typ == 6]
    need(not tls, f"no STT_TLS symbols {tls}")

    for m in notes:
        print("  ok   ", m)
    for m in fails:
        print("  FAIL ", m)
    print(f"ELFCHECK {'OK' if not fails else 'FAIL'} {sys.argv[1]} ({len(exe.b)} bytes, imports: {' '.join(und)})")
    sys.exit(1 if fails else 0)


main()
