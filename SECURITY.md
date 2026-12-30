# Security and privacy

Shramko Analog FPV Link is an independent, unofficial open-source project. It is not made, endorsed, sponsored
or supported by DJI. This text is not legal advice.

## Reporting a vulnerability

Email **zmei116@gmail.com** with **"SECURITY"** in the subject. Do not open a public issue for a vulnerability.
You will get an answer within a few days.

## Contribution safety (prompt injection and malicious code)

Because this project takes work from many people and their AI agents, every contribution is treated as untrusted
until it passes the gate in [SECURITY-REVIEW.md](SECURITY-REVIEW.md): an automated quarantine scan with no
secrets, then a safety-only security agent (no merge rights), then a separate code-review agent, then owner
merge. The scanner (`security/scan_contribution.py`) screens for prompt injection, hidden/bidi unicode, secrets,
device-bricking operations, unhashed prebuilt binaries, and destructive shell. Report anything it misses.

## What the tools in this repo do to your goggles

- `tools/recon/goggles_recon.py` is **read-only**. It enumerates hardware, drivers and `/dev`, and reads
  information over the temporary in-memory root that Shramko Goggles Link provides. It does **not** write to the
  device: no `/system`, no bootloader, no modem, no partition writes, no dm-verity change.
- An official release writes what its README lists. Other writes, and a firmware signature bypass if that is the only
  way, are for the maintainer's own test goggles only
  ([whose goggles are these?](AGENTS.md#whose-goggles-are-these)). The single hard rule is that the goggles stay
  bootable: every write needs an offline copy of the original, its SHA-256, and a written restore command first. See
  [docs/FEASIBILITY.md](docs/FEASIBILITY.md#where-this-project-stops).

Using any goggles modification can affect your DJI warranty or account; the risk is yours.

## Privacy

- Do not commit device-unique identifiers (goggles serials, MCU IDs) — strip them from logs and recon output
  before sharing.
- Do not commit secrets, tokens, or personal data. Run a secret scan before every push (the quarantine scanner
  does this).
- The recon tool writes its output locally (default under the project workspace); review it before attaching it
  to an issue.
