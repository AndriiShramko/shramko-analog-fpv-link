# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for docs/latency/tools/fdt.py using synthetic device trees."""

from pathlib import Path
import struct
import subprocess
import sys

REPO = Path(__file__).resolve().parent.parent
FDT_PY = REPO / "docs" / "latency" / "tools" / "fdt.py"

FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE = 1
FDT_END_NODE = 2
FDT_PROP = 3
FDT_END = 9


def _align4(data: bytes) -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + b"\x00" * (4 - rem)


def _build_synthetic_dtb() -> tuple[bytes, int]:
    """Build a tiny valid DTB with one string property and one numeric property.

    Returns (dtb_bytes, mid_prop_offset) where mid_prop_offset cuts inside a
    property's value payload.
    """
    strings = b"compatible\x00reg\x00"
    off_compatible = 0
    off_reg = strings.index(b"reg\x00")

    struct_parts = bytearray()
    # Root node "/"
    struct_parts += struct.pack(">I", FDT_BEGIN_NODE)
    struct_parts += _align4(b"\x00")

    # Text property: compatible = "demo,board";
    compat_val = b"demo,board\x00"
    struct_parts += struct.pack(">III", FDT_PROP, len(compat_val), off_compatible)
    mid_prop_in_struct = len(struct_parts) + 4  # inside "demo,board\0"
    struct_parts += _align4(compat_val)

    # Numeric property: reg = <0x1000 0x200>;
    reg_val = struct.pack(">II", 0x1000, 0x200)
    struct_parts += struct.pack(">III", FDT_PROP, len(reg_val), off_reg)
    struct_parts += _align4(reg_val)

    # End root node and end structure block
    struct_parts += struct.pack(">II", FDT_END_NODE, FDT_END)

    header_size = 40
    mem_rsvmap = struct.pack(">QQ", 0, 0)  # 16-byte terminator entry
    off_mem_rsvmap = header_size
    off_dt_struct = off_mem_rsvmap + len(mem_rsvmap)
    off_dt_strings = off_dt_struct + len(struct_parts)
    totalsize = off_dt_strings + len(strings)

    header = struct.pack(
        ">10I",
        FDT_MAGIC,
        totalsize,
        off_dt_struct,
        off_dt_strings,
        off_mem_rsvmap,
        17,  # version
        16,  # last_comp_version
        0,   # boot_cpuid_phys
        len(strings),
        len(struct_parts),
    )
    dtb = header + mem_rsvmap + bytes(struct_parts) + strings
    return dtb, off_dt_struct + mid_prop_in_struct


def _run_fdt(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(FDT_PY), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_valid_synthetic_dtb_output(tmp_path: Path):
    dtb, _ = _build_synthetic_dtb()
    p = tmp_path / "tiny.dtb"
    p.write_bytes(dtb)

    res = _run_fdt(str(p))
    assert res.returncode == 0
    assert res.stderr == ""
    assert res.stdout == (
        "/ {\n"
        '  compatible = "demo,board";\n'
        "  reg = <0x1000 0x200>;\n"
        "};\n"
    )


def test_truncated_dtb_at_various_offsets(tmp_path: Path):
    dtb, mid_prop_offset = _build_synthetic_dtb()
    # Empty, <4B, magic-only, mid-header, header-only, mid-property, 1B short
    cut_points = [0, 2, 4, 20, 40, mid_prop_offset, len(dtb) - 1]
    for cut in cut_points:
        p = tmp_path / f"cut_{cut}.dtb"
        p.write_bytes(dtb[:cut])
        res = _run_fdt(str(p))
        assert res.returncode != 0, f"expected non-zero exit at cut={cut}"
        assert res.stdout == "", f"expected empty stdout at cut={cut}"
        lines = [ln for ln in res.stderr.splitlines() if ln.strip()]
        assert len(lines) == 1, f"expected 1 stderr line at cut={cut}, got {res.stderr!r}"
        assert p.name in lines[0]


def test_truncated_with_forged_totalsize_mid_property(tmp_path: Path):
    dtb, mid_prop_offset = _build_synthetic_dtb()
    cut = bytearray(dtb[:mid_prop_offset])
    # Patch the header so that parsing reaches the truncated property payload itself:
    # totalsize (4) matches the short file, off_dt_strings (12) lies inside it, and
    # size_dt_strings (32) and size_dt_struct (36) are "not given".
    struct.pack_into(">I", cut, 4, len(cut))
    struct.pack_into(">I", cut, 12, 40)
    struct.pack_into(">II", cut, 32, 0, 0)
    p = tmp_path / "forged_cut.dtb"
    p.write_bytes(bytes(cut))

    res = _run_fdt(str(p))
    assert res.returncode != 0
    assert res.stdout == ""
    lines = [ln for ln in res.stderr.splitlines() if ln.strip()]
    assert len(lines) == 1
    assert p.name in lines[0]
    assert "property value" in lines[0]


def test_non_dtb_file_reports_wrong_type(tmp_path: Path):
    for name, content in [
        ("notes.txt", b"not a device tree at all\n" * 4),
        ("fake.elf", b"\x7fELF" + b"\x00" * 64),
    ]:
        p = tmp_path / name
        p.write_bytes(content)
        res = _run_fdt(str(p))
        assert res.returncode != 0
        assert res.stdout == ""
        lines = [ln for ln in res.stderr.splitlines() if ln.strip()]
        assert len(lines) == 1
        assert name in lines[0]
        assert "not a device tree" in lines[0]


def test_missing_file_reports_single_line_error(tmp_path: Path):
    missing = tmp_path / "does_not_exist.dtb"
    res = _run_fdt(str(missing))
    assert res.returncode != 0
    assert res.stdout == ""
    lines = [ln for ln in res.stderr.splitlines() if ln.strip()]
    assert len(lines) == 1
    assert "does_not_exist.dtb" in lines[0]


def test_no_arguments_prints_usage_and_exits_nonzero():
    res = _run_fdt()
    assert res.returncode != 0
    assert res.stdout == ""
    lines = [ln for ln in res.stderr.splitlines() if ln.strip()]
    assert len(lines) == 1
    assert "usage" in lines[0].lower()
