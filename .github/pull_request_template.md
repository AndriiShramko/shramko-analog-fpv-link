<!-- Thank you for contributing. Fill this in so the review (automated + human + agent) is fast. -->

## What this changes

<!-- One or two sentences. Link the issue: "Closes #N". -->

## How it was checked

- [ ] Ran the local checks: `python -X utf8 -I security/scan_contribution.py --all` is clean (no BLOCK).
- [ ] Unit tests / self-tests pass (say which).
- [ ] If anything was tested on hardware: which goggles, firmware, OS, SDR/receiver, and **what I actually saw**.

## Safety checklist (required)

- [ ] I did **not** add code that writes to the goggles' `/system`, bootloader, or modem/`/vendor/modem_firmware`.
- [ ] I did **not** add code to bypass or patch any firmware signature / secure-boot / dm-verity check.
- [ ] I did **not** commit prebuilt binaries to run on a device (build from source; hashes go in a `SHA256SUMS.txt`).
- [ ] No secrets, tokens, device serials, or personal data in the diff.
- [ ] I am not changing an agent-steering file (`AGENTS.md`, `CLAUDE.md`, `.github/`, ...); if I am, this PR contains only that change.

## AI agent used (optional)

<!-- Which agent/model helped (e.g. Claude Code / Opus). It does not change how we review; it helps us read the change. -->

---

By submitting you agree your contribution is licensed under the project's license (inbound = outbound) and you certify the DCO 1.1 — sign commits with `git commit -s`.
