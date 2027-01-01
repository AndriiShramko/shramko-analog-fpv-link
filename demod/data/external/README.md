# External analog FPV recordings

Use `convert.py` on a local copy of a licensed recording. Keep captures outside the checkout.
For [#24](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/24), add the source link, attribution, licence, hashes,
conversion command, JSON and decoder measurements for each new recording. If the recording rights are unclear, stop before conversion.

## Recordings

| Recording and source | Licence | SHA-256 (decoder input unless labelled) | Rate (MS/s, decoder input) | Samples/line | Lines written / rejected | Clicks per 1,000 | V-sync |
|---|---|---|---:|---:|---:|---:|---|
| [hx_5840.iq](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/d6c287adb81a5b5808cf298a2048cacbd8132606/demod/data/hx_5840.iq), 5840 MHz, reference already contributed in [#147](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/147) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [Mashchenko, Zenodo 19870020](https://doi.org/10.5281/zenodo.19870020) | `9073978b47e5d5ed993b802ce82435b94a5fb60a4a96f34d9c44128073fb82f1` | 15.36 | 976.17 | 137 / 0 | 0 | yes |
| [PySDR NTSC](#pysdr-ntsc-at-5925-mhz), 5925 MHz, original `cf32` at 10 MS/s, USRP B200 and small all-in-one unit (specific model unknown), as reported by Marc Lichtman | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [Marc Lichtman, PySDR](https://pysdr.org) | Original `8c2333aeadfa5e137d1cc6eea932a193979756e7af8ce41046ada3142481b581`<br>Decoder input `c938723afee9fbf7419bca4340f98bb2672a7bf10b04c9b0a8990e08301dde64` | 15.36 | 976.19 | 240 / 0 | 0 | yes |

The #147 reference adds no new transmitter/camera setup. It is an [earlier conversion](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/d6c287adb81a5b5808cf298a2048cacbd8132606/demod/data/README.md)
(clip cut, resampled from 20 MS/s by 96/125 and rescaled; starting sample and gain unknown), so its source-to-output reproduction is unverified.

## Check the decoder

Run from the repository root on a little-endian host with a C compiler. Save the files in a new directory outside the checkout,
set `clips` to it, and compare each SHA-256 with the table. For `hx_5840.iq`:

```sh
clips=../fpv-clips
shasum -a 256 "$clips/hx_5840.iq"
cc -O2 -I demod/cvbs_snap -o "$clips/decode_data" demod/data/decode_data.c demod/cvbs_snap/cvbs_snap.c
unset FS_AUTO
"$clips/decode_data" "$clips/hx.pgm" "$clips/hx_5840.iq" single
```

At `8b59b69666e59a143d36271e1b1d0e1d0369cbcb` with Apple Clang 21.0.0 this reports `H=159 EQ=6 BR=6 vref=1` and 137/240 filled rows.
The PGM shows luminance only. One run processes at most the first 262,144 samples and needs at least 20,000.

## PySDR NTSC at 5925 MHz

Recording by **Marc Lichtman**, [PySDR](https://pysdr.org). We use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
under [his permission for this recording in PySDR #194](https://github.com/777arc/PySDR/issues/194#issuecomment-8228075490).
The CC BY 4.0 permission applies specifically to this recording, while the PySDR repository uses CC BY-NC-SA 4.0.
Marc [reports](https://github.com/777arc/PySDR/issues/194#issuecomment-8228075490) that he recorded a small all-in-one unit with a USRP B200 and does not know its specific
model. He did not identify the camera sensor. The 10 MS/s sample rate and 5925 MHz tuning come from PySDR's
[FPV video chapter](https://github.com/777arc/PySDR/blob/23157e57f4e3253d33a43e6bc0ee941b56fb61d5/content/fpv_video.rst) and its example code (the filename's `5925Hz` means 5925 MHz).

Save the [original file](https://github.com/777arc/PySDR/blob/23157e57f4e3253d33a43e6bc0ee941b56fb61d5/figure-generating-scripts/ntsc_remy_10MHz_5925Hz_500ksamples_cf32.iq)
in `$clips`. Build the decoder as above and install the converter's requirements (below). The [metadata](pysdr.json) was generated with
Python 3.11.4, NumPy 2.4.6 and SciPy 1.17.1. Run from the repository root with fresh output names.

```sh
input=ntsc_remy_10MHz_5925Hz_500ksamples_cf32.iq
echo "8c2333aeadfa5e137d1cc6eea932a193979756e7af8ce41046ada3142481b581  $clips/$input" | shasum -a 256 -c -
python3 -X utf8 -I demod/data/external/convert.py "$clips/$input" "$clips/pysdr.iq" \
  --format cf32 --rate-hz 10000000 --center-hz 5925000000 --channel-hz 5925000000 \
  --start 0 --count 500000 --standard NTSC --sdr 'USRP B200' \
  --transmitter 'Small all-in-one unit, specific model unknown (reported by Marc Lichtman)' \
  --source "https://github.com/777arc/PySDR/blob/23157e57f4e3253d33a43e6bc0ee941b56fb61d5/figure-generating-scripts/$input" \
  --licence "CC BY 4.0 under Marc Lichtman's permission (https://github.com/777arc/PySDR/issues/194#issuecomment-8228075490). Credit Marc Lichtman, https://pysdr.org"
shasum -a 256 "$clips/pysdr.iq"
cmp "$clips/pysdr.json" demod/data/external/pysdr.json
unset FS_AUTO
"$clips/decode_data" "$clips/pysdr.pgm" "$clips/pysdr.iq" single
```

Each window is decoded by a fresh process:

```sh
for i in 0 1 2; do
  dd if="$clips/pysdr.iq" of="$clips/w$i.iq" bs=1048576 skip="$i" count=1
  "$clips/decode_data" "$clips/w$i.pgm" "$clips/w$i.iq" single
done
cmp "$clips/pysdr.pgm" "$clips/w0.pgm"
```

| Start sample | Samples processed | H / EQ / broad | Rows filled | Rejected | Clicks per 1,000 | V-sync |
|---:|---:|---:|---:|---:|---:|---|
| 0 | 262,144 | 259 / 12 / 6 | 240/240 | 0 | 0 | yes |
| 262,144 | 262,144 | 260 / 12 / 6 | 240/240 | 0 | 0 | yes |
| 524,288 | 243,712 | 241 / 12 / 6 | 226/240 | 0 | 0 | yes |

The decoder is from `97829ad1`. The PGM shows luminance only. The shorter last window leaves rows 10-23 (zero-based) unwritten.

**Limits.** The original is 500,000 complex samples (50 ms) at 10 MS/s: enough to test NTSC sync and luminance, too short to assess
sustained lock. Resampling to 15.36 MS/s cannot recover signal outside the original ±5 MHz. The recording's hardware full scale is unknown.

## Convert a recording

Python 3.11 or newer with NumPy and SciPy in a virtual environment (`python3 -m pip install numpy scipy`).
Tests use synthetic signals: `python3 -X utf8 -I tests/test_external_convert.py -v`.

Set `source_url` and `licence` from the recordist's published terms for the file. The program requires them and rejects common
placeholders; it cannot verify rights. Use a stable public URL without credentials. Supply `--sdr`, `--transmitter` and `--camera`
when known (omitted hardware is recorded as JSON null). Choose `--standard PAL` or `NTSC` from the source.

Example: 20 MS/s raw, tuned to 5839 MHz with video centred on 5840 MHz. Replace the parameters with the real recording details.

```sh
python3 -X utf8 -I demod/data/external/convert.py "$clips/input.cs8" "$clips/cut.iq" \
  --format cs8 --rate-hz 20000000 --center-hz 5839000000 --channel-hz 5840000000 \
  --start 0 --count 340000 --standard NTSC --source "$source_url" --licence "$licence"
"$clips/decode_data" "$clips/cut.pgm" "$clips/cut.iq" single
```

- Raw input is headerless interleaved I then Q. Use `cs8` (signed bytes), `cs16` (signed 16-bit LE)
  or `cf32` / `cfile` (32-bit LE floats per component). Specify whole Hz. For centered data use the same
  frequency for center and channel. The channel must be strictly inside the sampled band.
- For `--format sigmf`, give the `.sigmf-data` file with matching `.sigmf-meta`. Omit `--rate-hz` and
  `--center-hz`. The reader takes `core:sample_rate` and `core:frequency` from a single contiguous capture
  starting at zero. Supported types are `ci8`, `ci16_le`, `ci16_be`, `cf32_le` and `cf32_be`.
  Use one channel, no headers, offsets, detached datasets or trailing bytes.
- `--start` (default 0) and `--count` (default remainder) count complex input samples.
  Each clip starts at mixer phase zero. Both selected input and output are limited to 4,000,000 samples.
  Choose a shorter window for larger files. Filter edges use zero padding.
- SciPy's `resample_poly` uses the reduced 15,360,000/input-rate ratio (each term at most 10,000).
  The output length rounds up. Upsampling cannot restore missing bandwidth.
  A single gain maps the largest absolute I or Q component after filtering to 2048.
  Components round to nearest even and stay within ±2048. Output is [single](../README.md), signed
  little-endian int16 I then Q, no header.
- `cut.json` records provenance, SHA-256 of the entire input file and optional SigMF metadata, the selected
  range, mixer frequency, ratio, scale, library versions and output SHA-256. The converter refuses to
  overwrite either file. Keep the command and version information for repeatability.

### Before you rely on the output

- Keep the input recording and its SigMF metadata unchanged during conversion. The converter hashes the recording and then reads the selected samples.
- An existing SigMF `core:sha512` value is not validated against the data.
- The URL and licence checks only catch obvious gaps. They do not replace your own checks of provenance, rights and private content
  (including tokens in a URL).
- If the process is killed abruptly while writing, partial output may remain. Retry with a fresh output name and remove only files you know that run created.
