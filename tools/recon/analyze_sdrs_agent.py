#!/usr/bin/env python3
"""Standard offline analysis of dji_sdrs_agent (aarch64 ELF, stripped).

Goal: locate the context of the `-c 0x2f` command and the CP command contract
(group/target/subcommand encoding used by dji_mb_ctrl).

Usage:
  python analyze_sdrs_agent.py <path-to-dji_sdrs_agent> [--dis N]

Runs a battery of re_xref.py queries (string xrefs + immediate xrefs for 0x2f,
0x2c, group 9, target 6) and prints disassembly of each function found.
"""
import subprocess, sys, os, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RE_XREF = os.path.normpath(os.path.join(HERE, "..", "..", "..",
                                        "refs", "Rosiv-analog-rx", "recon-out", "re_xref.py"))
# fallback: refs may live outside the repo clone
if not os.path.exists(RE_XREF):
    for cand in (
        r"E:\ANDRIEJ\AI-agents\DJI-analog\refs\Rosiv-analog-rx\recon-out\re_xref.py",
    ):
        if os.path.exists(cand):
            RE_XREF = cand
            break

def run(args):
    print(f"\n$ {' '.join(args)}")
    r = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    print(r.stdout.rstrip() or "(no output)")
    if r.stderr.strip():
        print("STDERR:", r.stderr.strip())

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    elf = sys.argv[1]
    dis_n = "800"
    if "--dis" in sys.argv:
        dis_n = sys.argv[sys.argv.index("--dis") + 1]

    print(f"=== re_xref on {elf} ===")
    # 1. strings hinting at the command contract
    for sub in ("0x2f", "diag", "-c", "sdrs", "mb_ctrl", "group", "subcmd", "target"):
        run([RE_XREF, elf, "str", sub])
    # 2. immediates: the probe command bytes
    run([RE_XREF, elf, "imm", "0x2f", "0x2c"])

if __name__ == "__main__":
    main()