# SPDX-License-Identifier: AGPL-3.0-or-later
"""Convert one licensed, contiguous I/Q clip to decode_data's single layout."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np

RATE = 15_360_000
MAX_SAMPLES = 4_000_000  # Bound both the working set and the interpolated array.
RAW = {"cs8": "i1", "cs16": "<i2", "cf32": "<f4", "cfile": "<f4"}
SIGMF = {"ci8": "i1", "ci16_le": "<i2", "ci16_be": ">i2",
         "cf32_le": "<f4", "cf32_be": ">f4"}


def read_sigmf(path):
    if path.suffix != ".sigmf-data":
        raise ValueError("pass the .sigmf-data file with its matching .sigmf-meta")
    raw = path.with_suffix(".sigmf-meta").read_bytes()
    meta = json.loads(raw)
    if not isinstance(meta, dict) or not isinstance(meta.get("global"), dict):
        raise ValueError("missing SigMF global object")
    info = meta["global"]
    captures = meta.get("captures")
    if not (isinstance(captures, list) and len(captures) == 1
            and isinstance(captures[0], dict)):
        raise ValueError("expected one SigMF capture")
    capture = captures[0]
    if (info.get("core:num_channels", 1) != 1 or info.get("core:offset", 0)
            or info.get("core:trailing_bytes", 0) or "core:dataset" in info
            or capture.get("core:sample_start") != 0 or capture.get("core:header_bytes", 0)):
        raise ValueError("expected contiguous, headerless, single-channel SigMF starting at zero")
    datatype = info.get("core:datatype")
    if not isinstance(datatype, str) or datatype not in SIGMF:
        raise ValueError("unsupported SigMF datatype")
    return (datatype, info.get("core:sample_rate"), capture.get("core:frequency"),
            hashlib.sha256(raw).hexdigest())


def hz(value, name):
    if type(value) not in (int, float) or not 0 <= value <= 2**53 or int(value) != value:
        raise ValueError(f"missing or invalid {name} in whole Hz")
    return int(value)


def read_clip(path, dtype, start, count, up, down):
    width = 2 * np.dtype(dtype).itemsize
    if not path.is_file():
        raise ValueError("input must be a regular file")
    size, tail = divmod(path.stat().st_size, width)
    if tail:
        raise ValueError("incomplete I/Q pair")
    if count is None:
        count = size - start
    if start < 0 or count <= 0 or start + count > size:
        raise ValueError("empty or out-of-range sample selection")
    if count > MAX_SAMPLES or count * up > MAX_SAMPLES * down:
        raise ValueError(f"select a shorter clip (limit {MAX_SAMPLES} input and output samples)")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(start * width)
        values = np.fromfile(stream, dtype=dtype, count=count * 2)
    if values.size != count * 2 or not np.isfinite(values).all():
        raise ValueError("short read or non-finite I/Q")
    return values.astype(np.float64).view(np.complex128), digest


def convert(args):
    url = urlsplit(args.source)
    if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
        raise ValueError("supply a public source URL")
    licence = args.licence.strip()
    if licence.casefold() in ("", "unknown", "none", "n/a", "pending", "tbd", "unresolved",
                              "unspecified", "unclear", "noassertion", "unlicensed", "?"):
        raise ValueError("a confirmed recording licence is required")

    rate, center = args.rate_hz, args.center_hz
    datatype = args.format
    meta_hash = None
    if args.format == "sigmf":
        if rate is not None or center is not None:
            raise ValueError("SigMF supplies rate and center")
        datatype, rate, center, meta_hash = read_sigmf(args.input)
        dtype = SIGMF[datatype]
    else:
        dtype = RAW[datatype]
    rate = hz(rate, "sample rate")
    center = hz(center, "center frequency")
    offset = hz(args.channel_hz, "channel frequency") - center
    if 2 * abs(offset) >= rate:
        raise ValueError("need a positive rate and a channel strictly inside the sampled band")
    divisor = math.gcd(RATE, rate)
    up, down = RATE // divisor, rate // divisor
    if max(up, down) > 10_000:
        raise ValueError("exact resampling ratio needs an excessively long filter")

    # Keep help and argument validation available without the optional DSP dependency.
    import scipy
    from scipy.signal import resample_poly

    samples, digest = read_clip(args.input, dtype, args.start, args.count, up, down)
    if offset:
        samples *= np.exp((-2j * np.pi * offset / rate) * np.arange(samples.size))
    filtered = resample_poly(samples, up, down)
    components = filtered.view(np.float64)
    peak = np.max(np.abs(components))
    if not np.isfinite(peak) or peak == 0:
        raise ValueError("no finite, nonzero signal after resampling")
    scale = 2048.0 / peak
    output = np.rint(components * scale).clip(-2048, 2048).astype("<i2")

    metadata = {
        "source": args.source, "licence": licence, "sdr": args.sdr,
        "transmitter": args.transmitter, "camera": args.camera,
        "standard": args.standard, "channel_hz": args.channel_hz,
        "input": {"format": args.format, "datatype": datatype, "sha256": digest,
                  "rate_hz": rate, "center_hz": center, "start": args.start,
                  "samples": samples.size},
        "mix_hz": -offset, "up": up, "down": down, "scale": float(scale),
        "numpy": np.__version__, "scipy": scipy.__version__,
        "output": {"layout": "single", "datatype": "ci16_le", "rate_hz": RATE,
                   "samples": filtered.size, "sha256": hashlib.sha256(output).hexdigest()},
    }
    if meta_hash:
        metadata["input"]["metadata_sha256"] = meta_hash
    return output, metadata


def save(path, output, metadata):
    sidecar = path.with_suffix(".json")
    if path.suffix != ".iq":
        raise ValueError("output must end in .iq")
    # Exclusive creation protects originals and existing sidecars. Remove only
    # files we created if either write (including close) fails.
    created = []
    try:
        with path.open("xb") as stream:
            created.append(path)
            stream.write(output.tobytes())
        with sidecar.open("x", encoding="utf-8", newline="\n") as stream:
            created.append(sidecar)
            json.dump(metadata, stream, indent=2, allow_nan=False)
            stream.write("\n")
    except BaseException:
        for file in reversed(created):
            file.unlink(missing_ok=True)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path, help="new .iq file (also writes .json)")
    parser.add_argument("--format", choices=[*RAW, "sigmf"], required=True)
    parser.add_argument("--rate-hz", type=int, help="input samples/s (raw only)")
    parser.add_argument("--center-hz", type=int, help="receiver tuning (raw only)")
    parser.add_argument("--channel-hz", type=int, required=True, help="desired RF channel center")
    parser.add_argument("--start", type=int, default=0, help="first complex sample, zero-based")
    parser.add_argument("--count", type=int, help="complex samples to read (default: remainder)")
    parser.add_argument("--source", required=True, help="public recording URL")
    parser.add_argument("--licence", "--license", required=True, help="verified licence of the recording")
    parser.add_argument("--standard", required=True, choices=["NTSC", "PAL"])
    parser.add_argument("--sdr")
    parser.add_argument("--transmitter")
    parser.add_argument("--camera")
    args = parser.parse_args(argv)
    try:
        save(args.output, *convert(args))
    except ImportError as exc:
        parser.error(f"conversion requires a working scipy.signal installation: {exc}")
    except (OSError, ValueError, MemoryError, RecursionError) as exc:
        parser.error(str(exc) or "conversion failed")


if __name__ == "__main__":
    main()
