# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for docs/latency/tools/elftool.py func and calls commands (issue #317)."""

from pathlib import Path
import struct
import subprocess
import sys

import pytest


REPO = Path(__file__).resolve().parents[1]
ELFTOOL = REPO / "docs" / "latency" / "tools" / "elftool.py"

# Virtual addresses inside the synthetic ELF64 (aarch64) shared library.
# The PT_LOAD segment maps file offset 0x0000..0x1200 at vaddr 0x0000..0x1200,
# so 0xADD sits inside the file as zero padding, reproducing the real bug where
# `func LIB add` decodes zeros at 0xADD instead of the exported `add` function.
TEXT_VA = 0x1000
START_VA = 0x1000
ADD_VA = 0x1010
FEED_VA = 0x1018
PLT_VA = 0x1040
GOT_VA = 0x1100

RET_INSN = 0xD65F03C0
NOP_INSN = 0xD503201F
BR_X17_INSN = 0xD61F0220


def _bl(pc: int, target: int) -> int:
    return 0x94000000 | (((target - pc) >> 2) & 0x03FFFFFF)


def _movz_x0(imm16: int) -> int:
    return 0xD2800000 | ((imm16 & 0xFFFF) << 5)


def _plt_stub(plt_va: int, got_slot: int) -> bytes:
    page_delta = ((got_slot & ~0xFFF) - (plt_va & ~0xFFF)) >> 12
    immlo = page_delta & 3
    immhi = (page_delta >> 2) & 0x7FFFF
    adrp_x16 = 0x90000010 | (immlo << 29) | (immhi << 5)
    ldr_x17 = 0xF9400211 | ((((got_slot & 0xFFF) // 8) & 0xFFF) << 10)
    return struct.pack("<IIII", adrp_x16, ldr_x17, BR_X17_INSN, NOP_INSN)


def _make_strtab(names: list[str]) -> tuple[bytes, dict[str, int]]:
    buf = bytearray(b"\x00")
    offsets = {"": 0}
    for name in names:
        offsets[name] = len(buf)
        buf.extend(name.encode("ascii") + b"\x00")
    return bytes(buf), offsets


def _build_tiny_elf(path: Path) -> Path:
    """Build a minimal ELF64 AArch64 library using struct (no compiler needed)."""
    # .text: start (0x1000), add (0x1010), feed (0x1018)
    text = struct.pack(
        "<IIIIIIII",
        _bl(START_VA, ADD_VA),      # 0x1000: bl add
        _bl(START_VA + 4, FEED_VA), # 0x1004: bl feed
        _bl(START_VA + 8, PLT_VA),  # 0x1008: bl ext_imp@plt
        RET_INSN,                   # 0x100c: ret
        _movz_x0(0x11),             # 0x1010: add -> movz x0, #0x11
        RET_INSN,                   # 0x1014: ret
        _movz_x0(0x22),             # 0x1018: feed -> movz x0, #0x22
        RET_INSN,                   # 0x101c: ret
    )
    plt = _plt_stub(PLT_VA, GOT_VA)

    dynstr, dyn_off = _make_strtab(["start", "fade", "add", "feed", "ext_imp", "unused_imp"])
    # ELF64 Sym: st_name (I), st_info (B), st_other (B), st_shndx (H), st_value (Q), st_size (Q)
    # STB_GLOBAL (1) << 4 | STT_FUNC (2) == 0x12
    # Section index 1 is .text; 0 is SHN_UNDEF.
    dynsym = b"".join([
        struct.pack("<IBBHQQ", 0, 0, 0, 0, 0, 0),
        struct.pack("<IBBHQQ", dyn_off["start"], 0x12, 0, 1, START_VA, 16),
        struct.pack("<IBBHQQ", dyn_off["fade"], 0x12, 0, 1, ADD_VA, 8),  # second name of add
        struct.pack("<IBBHQQ", dyn_off["add"], 0x12, 0, 1, ADD_VA, 8),
        struct.pack("<IBBHQQ", dyn_off["feed"], 0x12, 0, 1, FEED_VA, 8),
        struct.pack("<IBBHQQ", dyn_off["ext_imp"], 0x12, 0, 0, 0, 0),
        struct.pack("<IBBHQQ", dyn_off["unused_imp"], 0x12, 0, 0, 0, 0),
    ])
    # .rela.plt entry pointing GOT_VA to dynsym index 5 (ext_imp)
    rela_plt = struct.pack("<QQq", GOT_VA, (5 << 32) | 1026, 0)

    shstrtab, sh_off = _make_strtab(
        [".text", ".plt", ".dynsym", ".dynstr", ".rela.plt", ".shstrtab"]
    )

    # Place sections inside a 0x1400-byte PT_LOAD image so 0xADD is valid zero padding.
    dynsym_off = 0x1120
    dynstr_off = 0x1200
    rela_off = 0x1280
    shstr_off = 0x12C0
    shoff = 0x1300
    total_size = shoff + 7 * 64

    buf = bytearray(total_size)
    buf[TEXT_VA : TEXT_VA + len(text)] = text
    buf[PLT_VA : PLT_VA + len(plt)] = plt
    buf[dynsym_off : dynsym_off + len(dynsym)] = dynsym
    buf[dynstr_off : dynstr_off + len(dynstr)] = dynstr
    buf[rela_off : rela_off + len(rela_plt)] = rela_plt
    buf[shstr_off : shstr_off + len(shstrtab)] = shstrtab

    # ELF64 header (64 bytes)
    e_ident = b"\x7fELF" + bytes([2, 1, 1]) + b"\x00" * 9
    ehdr = e_ident + struct.pack(
        "<HHIQQQIHHHHHH",
        3,       # ET_DYN
        183,     # EM_AARCH64
        1,       # EV_CURRENT
        0,       # e_entry
        64,      # e_phoff
        shoff,   # e_shoff
        0,       # e_flags
        64,      # e_ehsize
        56,      # e_phentsize
        1,       # e_phnum
        64,      # e_shentsize
        7,       # e_shnum
        6,       # e_shstrndx (.shstrtab)
    )
    buf[0:64] = ehdr

    # One PT_LOAD program header covering 0x0000..total_size
    phdr = struct.pack(
        "<IIQQQQQQ",
        1,           # PT_LOAD
        5,           # PF_R | PF_X
        0,           # p_offset
        0,           # p_vaddr
        0,           # p_paddr
        total_size,  # p_filesz
        total_size,  # p_memsz
        0x1000,      # p_align
    )
    buf[64 : 64 + 56] = phdr

    # Section headers (7 * 64 bytes)
    def shdr(name: str, sh_type: int, flags: int, addr: int, off: int, size: int, link: int = 0, entsize: int = 0) -> bytes:
        return struct.pack(
            "<IIQQQQIIQQ",
            sh_off[name],
            sh_type,
            flags,
            addr,
            off,
            size,
            link,
            0,
            8,
            entsize,
        )

    shdrs = b"".join([
        b"\x00" * 64,
        shdr(".text", 1, 6, TEXT_VA, TEXT_VA, len(text)),
        shdr(".plt", 1, 6, PLT_VA, PLT_VA, len(plt)),
        shdr(".dynsym", 11, 2, dynsym_off, dynsym_off, len(dynsym), link=4, entsize=24),
        shdr(".dynstr", 3, 2, dynstr_off, dynstr_off, len(dynstr)),
        shdr(".rela.plt", 4, 2, rela_off, rela_off, len(rela_plt), link=3, entsize=24),
        shdr(".shstrtab", 3, 0, 0, shstr_off, len(shstrtab)),
    ])
    buf[shoff : shoff + len(shdrs)] = shdrs

    path.write_bytes(bytes(buf))
    return path


@pytest.fixture(scope="module")
def tiny_lib(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _build_tiny_elf(tmp_path_factory.mktemp("elftool") / "libtiny.so")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(ELFTOOL), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_func_resolves_hex_like_function_names_before_addresses(tiny_lib: Path) -> None:
    add_res = _run("func", str(tiny_lib), "add", "2")
    assert add_res.returncode == 0, add_res.stderr
    assert add_res.stdout.splitlines() == [
        "1010: movz x0, #0x11  ; =0x11",
        "1014: ret",
    ]

    feed_res = _run("func", str(tiny_lib), "feed", "2")
    assert feed_res.returncode == 0, feed_res.stderr
    assert feed_res.stdout.splitlines() == [
        "1018: movz x0, #0x22  ; =0x22",
        "101c: ret",
    ]

    start_res = _run("func", str(tiny_lib), "start", "4")
    assert start_res.returncode == 0, start_res.stderr
    assert start_res.stdout.splitlines() == [
        "1000: bl add",
        "1004: bl feed",
        "1008: bl ext_imp",
        "100c: ret",
    ]


def test_two_names_at_one_address_are_both_found(tiny_lib: Path) -> None:
    # fade and add share 0x1010; C++ libraries often export one constructor under two names.
    func_res = _run("func", str(tiny_lib), "fade", "2")
    assert func_res.returncode == 0, func_res.stderr
    assert func_res.stdout.splitlines() == ["1010: movz x0, #0x11  ; =0x11", "1014: ret"]

    calls_res = _run("calls", str(tiny_lib), "fade")
    assert calls_res.returncode == 0, calls_res.stderr
    assert calls_res.stdout == _run("calls", str(tiny_lib), "add").stdout
    assert len(calls_res.stdout.splitlines()) == 1


def test_func_accepts_hex_address_with_and_without_0x(tiny_lib: Path) -> None:
    with_prefix = _run("func", str(tiny_lib), "0x1010", "2")
    without_prefix = _run("func", str(tiny_lib), "1010", "2")
    assert with_prefix.returncode == 0, with_prefix.stderr
    assert without_prefix.returncode == 0, without_prefix.stderr
    expected = [
        "1010: movz x0, #0x11  ; =0x11",
        "1014: ret",
    ]
    assert with_prefix.stdout.splitlines() == expected
    assert without_prefix.stdout.splitlines() == expected

    raw_add_addr = _run("func", str(tiny_lib), "0xadd", "1")
    assert raw_add_addr.returncode == 0, raw_add_addr.stderr
    assert raw_add_addr.stdout.splitlines() == ["add: .word 0x00000000"]


@pytest.mark.parametrize("target", ["missing_fn", "decade", "0x999999", "999999"])
def test_func_unknown_name_or_out_of_file_address_exits_nonzero(
    tiny_lib: Path, target: str
) -> None:
    res = _run("func", str(tiny_lib), target, "2")
    assert res.returncode != 0
    assert res.stdout == ""
    lines = res.stderr.strip().splitlines()
    assert len(lines) == 1
    assert target in lines[0]
    assert "Traceback" not in res.stderr


def test_calls_resolves_exported_imported_and_hex_addresses(tiny_lib: Path) -> None:
    for target, expected_callee in [
        ("add", "bl add"),
        ("feed", "bl feed"),
        ("ext_imp", "bl ext_imp"),
        ("0x1010", "bl add"),
        ("1010", "bl add"),
    ]:
        res = _run("calls", str(tiny_lib), target)
        assert res.returncode == 0, res.stderr
        assert expected_callee in res.stdout
        assert "start+" in res.stdout

    unused = _run("calls", str(tiny_lib), "unused_imp")
    assert unused.returncode == 0, unused.stderr
    assert unused.stdout == ""
    assert unused.stderr == ""


@pytest.mark.parametrize(
    ("target", "expect_import_export_note"),
    [
        ("missing_fn", True),
        ("decade", True),
        ("add,missing_fn", True),
        ("0x999999", False),
    ],
)
def test_calls_unknown_name_or_out_of_file_address_exits_nonzero(
    tiny_lib: Path, target: str, expect_import_export_note: bool
) -> None:
    res = _run("calls", str(tiny_lib), target)
    assert res.returncode != 0
    assert res.stdout == ""
    lines = res.stderr.strip().splitlines()
    assert len(lines) == 1
    bad = target.split(",")[-1]
    assert bad in lines[0]
    if expect_import_export_note:
        assert "neither imported nor exported" in lines[0]
