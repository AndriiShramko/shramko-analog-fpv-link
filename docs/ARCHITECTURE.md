# Architecture (intended)

This is the shape of the system we are working toward. It depends on Phase 1's result (see
[ROADMAP.md](ROADMAP.md)); nothing here modifies the goggles' firmware.

## The question that decides the architecture

```
                 analog drone (5.8 GHz FM video, NTSC)
                              │  RF
                              ▼
                   [ something receives + digitizes ]
                              │  I/Q samples
                              ▼
                   [ FM demod + NTSC decode -> picture ]
                              │  YUV
                              ▼
                     DJI Goggles 3 display
```

The only open question is the **"something receives + digitizes"** box. It can be:

- **A. the goggles' own radio**, IF Phase 1 finds an authorized raw-I/Q channel out of the Sparrow2 modem. Then
  the demod runs on the goggles' CPU and the picture goes to the display via the existing receiver. True
  software-only. (Current evidence: no such channel is known; see FEASIBILITY.md.)
- **B. an external USB analog receiver** (the documented fallback). Then the demod/capture runs on the PC and the
  picture is fed to the goggles through the Shramko Goggles Link bridge. Needs one small piece of hardware; needs
  no device modification.

Either way the **FM/NTSC demodulator** (`demod/`) is the same core, and the **display side reuses Shramko
Goggles Link**. That is why Phase 2 (the demodulator) is worth building before Phase 1 is even finished.

## Components

| Component | Where it runs | State |
|---|---|---|
| Read-only recon (`tools/recon/`) | goggles (read-only, via temp root) | Phase 1 |
| FM/NTSC demodulator (`demod/`) | CPU (PC now; goggles CPU if path A opens) | Phase 2 |
| Display bridge | reused from `shramko-goggles-link` | existing |
| Quarantine scanner (`security/`) | CI | done |

## Ground rules

No writes to `/system` or the bootloader. Modem writes and a firmware-signature bypass are for the maintainer's own test goggles only ([whose goggles are these?](../AGENTS.md#whose-goggles-are-these)), when the goal needs them, and only with an offline copy of the original, its SHA-256, and a written restore command. No prebuilt binaries run on a device.
See AGENTS.md and SECURITY.md.
