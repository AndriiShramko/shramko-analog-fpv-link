#!/usr/bin/env python3
"""Offline strings/grep scan over the pulled Sparrow2 firmware images.

Read-only: opens files, never writes to the device. Produces a markdown report
listing unique matched strings per image, which is what we need to decide
whether the analog RX path is reachable by command or locked in firmware.

Usage:
    python scan_images.py <dir_with_images> [-o report.md]
"""

import argparse
import collections
import hashlib
import math
import os
import re
import sys

# Captured from the goggles on 2026-12-07 (GGL-P2, branch recon/phase1-goggles3).
EXPECTED_SHA256 = {
    "cp.img": "93586b518f44e16e69361c3454df8fc86b79f9e670dee4fdaf9eeb1d9054cb33",
    "l1c.img": "668ccb3d25386beb6d2f7d71df0ef9cd978086a9aa21cf6805555c2b338bf3f2",
    "dsp.img": "44862532af144af8f71dbec0dc5482df9752b1feab8777dd62df242db3b5069d",
    "ipc.bin": "48062f16d7ca416c9c3b3364d9da5955ee8f2d73bf8b133e7de474281f4b57e5",
    "bootarea.img": "dea39f592c13af365c4ead309160e62e9894519a24adac298848a0ec90c91b46",
    "ap.img": "b619c7aa83859201b436f5cc47304a77616cea8e35afc9dc5007d38b7a85469b",
    "rf_nvram.bin": "c9e59a112d25eec6e965bc53bc5dfc3c37bbfd9f846ffaf36311679a8e0788d7",
    # GGL-P3 extra pull (2026-12-07): the remaining /vendor/modem_firmware/sparrow2 files.
    "amt.bin": "4eb9af2c8bfed30e7ebccfe398649d488bf88a4a134220db052fc8b254db4639",
    "cp_nvram.bin": "04993c92ed3cc537bfa85856b765b85285c3da59858757a1e6aa94428039fdc9",
    "pwr.bin": "e23b9980a5d4d701f27af627fd0d0f70ada996b2a3be92fef27b938fbe357a7b",
    "scp.img": "c979d4669689d5b6f175c88d6244ff0851f39afbb341f5be0c40340c2687dcd9",
    "share_info.bin": "15b4f6d6b296a86d11fd906db0e6147a093d20349a5708b46affc785b020400f",
}

# Done-when #2 keyword set, plus terms we learned matter from the live console.
PATTERNS = [
    r"analog", r"NTSC", r"PAL", r"channel", r"freq", r"5658", r"5917",
    r"tune", r"rf_mode", r"capture", r"LOCAL_CMD", r"raceband", r"band",
    r"vtx", r"video", r"58[0-9][0-9]", r"5[67][0-9][0-9]", r"sdr",
    r"iq", r"adc", r"demod", r"FM",
]
COMPILED = [(p, re.compile(p, re.IGNORECASE)) for p in PATTERNS]

PRINTABLE = re.compile(rb"[\x20-\x7e]{4,}")
MAX_HITS_PER_PATTERN = 40


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def entropy_and_header(path):
    with open(path, "rb") as fh:
        data = fh.read()
    head = data[:8].hex()
    if not data:
        return head, 0.0
    counts = collections.Counter(data)
    ent = -sum((c / len(data)) * math.log2(c / len(data)) for c in counts.values())
    return head, ent


def strings_of(path):
    with open(path, "rb") as fh:
        data = fh.read()
    return [s.decode("ascii") for s in PRINTABLE.findall(data)]


def scan(path):
    hits = {p: [] for p, _ in COMPILED}
    for s in strings_of(path):
        for name, rx in COMPILED:
            if rx.search(s) and len(hits[name]) < MAX_HITS_PER_PATTERN:
                if s not in hits[name]:
                    hits[name].append(s)
    return hits


def one_line(text):
    """Show line breaks as escapes, so a message stays on one line."""
    return "".join(repr(c)[1:-1] if c.splitlines() != [c] else c for c in text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image_dir")
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()

    names = sorted(n for n in EXPECTED_SHA256
                   if os.path.isfile(os.path.join(args.image_dir, n)))
    if not names:
        if not os.path.isdir(args.image_dir):
            print(one_line("error: no such folder: %s" % args.image_dir), file=sys.stderr)
        else:
            print(one_line("error: no known Sparrow2 image files in folder: %s" % args.image_dir),
                  file=sys.stderr)
        sys.exit(2)
    missing = sorted(set(EXPECTED_SHA256) - set(names))

    out = open(args.out, "w", encoding="utf-8") if args.out else sys.stdout
    out.write("# Sparrow2 images: offline strings scan\n\n")
    out.write("Source dir: `%s`\n\n## Integrity\n\n" % args.image_dir)
    out.write("| file | sha256 | matches GGL-P2 |\n|---|---|---|\n")
    for n in names:
        digest = sha256_file(os.path.join(args.image_dir, n))
        ok = "yes" if digest == EXPECTED_SHA256[n] else "NO"
        out.write("| %s | %s | %s |\n" % (n, digest, ok))
    for n in missing:
        out.write("| %s | *absent* | - |\n" % n)

    out.write("\n## Encryption / entropy\n\n")
    out.write("Shannon entropy near 8.0 means the blob is encrypted or compressed, so a plaintext\n")
    out.write("strings/grep for `analog|NTSC|PAL|channel|freq|tune|rf_mode` can never hit it. The\n")
    out.write("`IM*H` magic (0x494d2a48) is DJI's image-container header.\n\n")
    out.write("| file | header (8 bytes) | entropy | verdict |\n|---|---|---|---|\n")
    for n in names:
        head, ent = entropy_and_header(os.path.join(args.image_dir, n))
        if ent >= 7.9:
            verdict = "encrypted/compressed — no plaintext"
        elif ent >= 6.0:
            verdict = "mixed / partly structured"
        else:
            verdict = "plaintext-readable"
        out.write("| %s | %s | %.3f | %s |\n" % (n, head, ent, verdict))

    out.write("\n## Keyword hits\n\n")
    for n in names:
        hits = scan(os.path.join(args.image_dir, n))
        total = sum(len(v) for v in hits.values())
        out.write("### %s — %d matched strings\n\n" % (n, total))
        for name, _ in COMPILED:
            if hits[name]:
                out.write("- **%s** (%d)\n" % (name, len(hits[name])))
                for s in hits[name]:
                    out.write("  - `%s`\n" % s.replace("|", "\\|"))
        out.write("\n")

    if args.out:
        out.close()
        print("report written: %s" % args.out)


if __name__ == "__main__":
    main()
