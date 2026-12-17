# Vendored: AnalG3N FM/CVBS demodulator (`fm_cvbs_demod.c`, `fm_cvbs_demod.h`)

These two files are vendored **unmodified** from
[AnalG3N](https://codeberg.org/yi5/AnalG3N) (GitHub mirror
<https://github.com/0x796935/AnalG3N>), upstream path `sdr/fm_cvbs_demod.{c,h}`, at the version
the local clone carried on 2026-12-12 (its README reports **v9.2.0**).

- **Upstream licence:** GPL-3.0-or-later. AnalG3N is an independent GPL-3.0 fork of
  [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI); the original Sparrow2 radio research and the
  `odji-mods` loader architecture belong to LAP87, and the AnalG3N demodulator itself belongs to
  the yi5 / AnalG3N authors.
- **Why vendored:** the M1 cross-validation in
  `docs/latency/ECOSYSTEM-DEEPDIVE-1211.md` runs AnalG3N's decoder over *our* recorded I/Q
  (`demod/data/s8_*.iq`) next to ours, so a regression in either decoder shows up as a picture
  difference. The two decoders share the FM-S8 contract — the baseband is a phase increment with
  **127 codes == pi radians** (their `fm_s8_ap.h`; our `demod/stream/stream_ph.h`
  `PH_CODES_PER_PI`).
- **Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
  into an AGPL-3.0-or-later project is a clean one-way combination (the combined work stays under
  AGPL-3.0-or-later); the vendored files keep their GPL-3.0-or-later licence and are not modified.
- **Host build:** `fm_cvbs_demod.c` is self-contained C99 (its own `fast_atan2f`, zero libm) with
  the NEON paths behind `__ARM_NEON` / `__aarch64__`, so it compiles for the host with the scalar
  fallbacks. Nothing was changed to build or run it here — see `../../xval_fm_cvbs.c`.

Do not edit these files in place. To update them, re-copy from upstream and note the new version
here.