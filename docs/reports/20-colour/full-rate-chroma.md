# Full-rate chroma (the "Q3" option) — feasibility and decision surface

Follow-up to [`d2-live-feasibility.md`](d2-live-feasibility.md). That report recovered live colour
at the 7.68 MS/s pair-averaged (D2) rate with an empirical saturation gain (`CVS_D2_CHROMA_GAIN =
1.77`), leaving one residual it attributed to a near-Nyquist hue error. This report answers the
open "Q3" question — **keep the chroma band at full rate (15.36 MS/s)** — and corrects what the
residual actually is.

All numbers are measured end-to-end on the **live C daemon** (not the Python reference): the stock
aarch64 daemon under `qemu-aarch64`, replaying synthetic NTSC 75 % colour bars, per-bar `Cb,Cr`
read off the decoder-native UV plane (`bars_uv`). No device. Independently reproduced by an
adversarial second pass (own builds, own resampler, own parse).

## The residual is saturation, not hue

Sweeping the decoder's sample rate with **no empirical gain** (the `≥10 MS/s` path multiplies chroma
by `1.0`; the D2 gain forced to `1.0` below 10), worst per-bar hue error vs the 15.36 float
reference, and saturation normalised so 15.36 = 1.00:

| FS (MS/s) | hue max | saturation | every bar clean? |
|---|---|---|---|
| 15.36 (full) | 0.0° | 1.000 | ✅ reference |
| 15.00 | 1.2° | 0.99 | ✅ |
| 14.50 | 0.9° | 0.98 | ✅ |
| 14.00 | 1.0° | 0.96 | ✅ |
| **13.50** | 0.6° | **0.955** | ✅ **minimum clean** |
| 13.00 | 0.8° | 0.917 | ❌ |
| 12.80 | 0.6° | 0.931 | ❌ |
| 11.52 | 0.4° | 0.86 | ❌ |
| 10.24 | 0.8° | 0.79 | ❌ |
| 9.60 | 0.5° | 0.73 | ❌ |
| 8.64 | 0.5° | 0.65 | ❌ |
| 7.68 (resampled) | 0.5° | 0.56 | ❌ |
| 7.68 (native D2 pair-average) | 0.6° | 0.56 | ❌ |

"Clean" = hue < 2° **and** normalised saturation ∈ [0.95, 1.07] on all six chroma bars.

**Key finding: hue is never the limiter.** Worst per-bar hue error stays **≤ 1.2° at every rate down
to 7.68 MS/s** (0.6° at the native D2 rate). The `~3°` the D2 report named does not appear in
steady-state per-bar averaging — the burst-locked phase reference keeps hue correct at every locked
rate. The binding criterion is **saturation**, which falls monotonically as FS drops (the fixed
`±½`-subcarrier comb + 7-tap boxcar attenuate the subcarrier more as `fsc/Nyquist` rises). With no
gain, saturation returns to within 5 % of the full-rate reference only at **≈ 13.5 MS/s**.

> **Minimum clean rate = 13.5 MS/s** — but this sits exactly on the 0.95 saturation cutoff (magenta =
> 0.950/0.955 across the two passes). Under a marginally stricter rule it moves to 14.0 MS/s. The
> *conclusion* — saturation, not hue, is binding, and only full rate is natively clean — is robust
> regardless of where the threshold is drawn.

### Nyquist algebra, for context

`fsc(NTSC) = 315/88 = 3.579545 MHz`. The fold (image at `FS − fsc` mirroring onto `fsc`) clears when
the whole chroma band clears Nyquist: `FS/2 ≥ fsc + B` with `B ≈ 0.6 MHz` ⟹ **`FS ≥ 8.359 MHz`**.
That threshold governs *hue/fold* only. It is **not** the clean rate: at 8.36 MHz saturation without
gain is ≈ 0.65. Saturation is the stricter requirement, and it needs ≈ 13.5 MS/s.

## What crosses the wire, and why the fix is transmit-side

`fmk_decim2` (strict 2:1 pair average, `docs/latency/prior-art/kernel/fm_mrc_lut.h`) runs on the
**producer** (M7 AP kernel), before the link. In D2 mode only the 7.68 MS/s stream crosses the wire;
the full-rate 15.36 samples are **never available to the daemon**. A 2→1 average is irreversible, and
receiver-only reconstruction is impossible (both proven in the D2 report: a real-tap anti-image FIR
has `|H(fsc)| = |H(fs−fsc)|` → 0 dB image rejection; the FIR inverse needs ~7.6× broadband gain and
collapses to a scalar). **So full-rate, fold-free chroma genuinely requires the transmit side to stop
decimating** — it cannot be fixed in the decoder alone.

## Wire-rate cost

| Scheme | wire | vs D2 | clears it? | representable today? |
|---|---|---|---|---|
| **full-rate-both @ 15.36** | 15.36 MB/s | **+100 %** | ✅ | ✅ only scheme supported as-is |
| reduced-decim @ ~13.5 (honest floor) | 13.5 MB/s | +76 % | ✅ | ❌ needs fractional resampler + new rate field + `PH_MAGIC` bump |
| reduced-decim @ 8.36 (fold algebra) | 8.36 MB/s | +8.8 % | hue only | ❌ same, and fails saturation without gain |
| split-band (luma D2 + chroma full) | 15.36 MB/s | +100 % | ✅ | ❌ not representable — single real composite, no IQ/2nd channel |

The wire carries one signed int8 FM phase-increment per ring step for a **single real composite**
(luma+chroma already summed on the subcarrier); rate is encoded as exactly two states via the
`PH_HF_DECIM2` flag (`fs_base` or `fs_base/2`), with **no fs field** in the header. So an intermediate
rate is a producer + protocol project, and split-band has no representation. The only scheme that is
both clean and shippable in the current format is **full-rate-both at 15.36 MS/s**.

## Implementation

**Receiver (daemon, computer side): no code change for full-rate-both.** Full-rate 15.36 records
(`PH_HF_DECIM2` clear) are already decoded honestly by the committed default build: `dstr_record`
derives `fs = fs_base = 15.36`, the default gate `≥10 MS/s` is live, and the default `c_gain` carries
no D2 factor. Measured sat = 1.000, hue 0°. This is literally the `b2e7928a` stock binary
(rebuilt and hash-verified twice in this work). The D2 colour bit (`CVS_D2_COLOUR`) is orthogonal: at
`≥10 MS/s` its gain factor is `1.0f`, so the full-rate path is numerically identical whether or not it
is compiled.

> A one-line opt-in measurement knob (`CVS_FR_FS_BASE`, default undefined → build byte-identical) was
> used to clock the daemon at the intermediate sweep rates. It is a stopgap for measurement, not a
> production per-record rate, and is **not** committed with this report.

**Transmit (device, goggles M7 producer): out of scope for this offline pass, must be done on the
device.** The change is: stop calling `fmk_decim2` for the chroma path, select `bw=4` (15.36 MS/s),
clear `PH_HF_DECIM2`, write full-count records. The *absence* of the flag is already the rate signal —
no new header field for full-rate-both. The decimation is driven by the `CMD_IQ_STREAM_PH` command
parameters (`a2=bw`, flags), which are **runtime** fields, so full-rate is plausibly achievable by
issuing the stream command with `a2=4` and `DECIM2` cleared — reversible instantly with `a2=3`, and
**possibly with no device write at all**. This is a hypothesis from the command structure, to be
checked on the goggles; a device write is required only if the producer kernel ignores `a2` and
hardcodes the 2:1 decimation.

**Device-safety (only if a write turns out necessary).** Least-persistent first: try the runtime
command before any write. If a `/vendor` producer binary must change, capture the original bytes
off-device + SHA-256 + restore command in the same session first; on `e3t_zv902` (userdebug /
test-keys, `/vendor` has no dm-verity) the file is replaced and restored byte-for-byte, with the
inactive boot slot and an off-device stock image as fallbacks. Never touch `cali` / `env` / NVRAM or
the bootloader for this. Build device binaries from source; `SHA256SUMS.txt` entry required.

## Decision surface

- **Full-rate-both @ 15.36** — the honest, clean answer: saturation 1.000, hue 0°, **no empirical
  gain**, receiver = committed default build unchanged, transmit = probably a runtime command. Cost:
  **+100 % sustained wire rate** (7.68 → 15.36 MB/s) and doubled M7 pack/USB burden per ~1 ms subframe.
- **Shipped D2 + 1.77 gain** — cheapest wire (7.68 MB/s), saturation ≈ 0.98, hue correct, but leans on
  an empirical fudge for a loss the ACC cannot see. Correct colour, dishonest mechanism.
- **Reduced-decim @ ~13.5–14** — would cut the premium toward +76 % (or +8.8 % at the unreachable
  8.36 MHz algebra) but is a producer + protocol project (fractional resampler, explicit rate field,
  `PH_MAGIC` bump). Not first.

**Open question for the device/link side:** does the 5.8 GHz replacement link **and** the M7
encode/USB path have ~100 % sustained-throughput headroom at ~1 ms/subframe within the end-to-end
latency budget (no added buffering/backpressure)? If yes, full-rate-both is clean with zero decoder
risk — ship the stock daemon, flip the producer to `bw=4`. If the link is bandwidth-limited, then —
and only then — fund the reduced-decimation producer+protocol work targeting the measured **≈ 13.5–14
MS/s** floor (saturation-bound), not the 8.36 MHz fold threshold.

## Reproduce

```
cd colour-live/source/daemon_c1
A53=(-target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin \
     -nostdlib -static -fno-stack-protector -Wall -Wextra)
# stock daemon (no -D) -> b2e7928a, already decodes 15.36 chroma with no gain
python3 -m ziglang cc "${A53[@]}" -s -o daemon \
    s2_sdr_daemon.c fm_cvbs_demod.c analog_routes.c cvbs_snap.c stream/cvbs_stream.c
# full-rate bars -> replay -> per-bar Cb,Cr (expect sat 1.000, hue ~0, grey ramp stays grey)
gen_bars_ph out.ph --full --cbars
qemu-aarch64 ./daemon --replay out.ph --shm rows.shm --colour 1
bars_uv rows.shm
```
