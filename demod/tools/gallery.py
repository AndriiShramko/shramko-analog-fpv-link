#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gallery.py — decode every recording in demod/data into 4:3 PNGs and an HTML gallery.

Issue #51: turns the five real I/Q snapshots in `demod/data/` (plus the combined
`s8_1.iq + s8_6.iq` full field) into ordinary 640x480 grayscale PNG pictures and
a self-contained `index.html` page showing the decoder's numbers under each picture.

Usage:
    python -X utf8 demod/tools/gallery.py <output-folder>
"""

import argparse
from dataclasses import dataclass, asdict
import html
import importlib.util
import json
import os
from pathlib import Path
from typing import List, Optional, Tuple
import struct
import sys
import zlib

import numpy as np

try:
    from PIL import Image
except ImportError:  # pragma: no cover - stdlib fallback is exercised if Pillow is absent
    Image = None


REPO_ROOT = Path(__file__).resolve().parents[2]
DEMOD_DIR = REPO_ROOT / "demod"
DEFAULT_DATA_DIR = DEMOD_DIR / "data"

KNOWN_FORMATS = {
    "s8_1.iq": "single",
    "s8_6.iq": "single",
    "s4_3.iq": "single",
    "t_a0c.iq": "pair",
    "b5_0c.iq": "pair",
}

PREFERRED_ORDER = ["s8_1.iq", "s8_6.iq", "s4_3.iq", "t_a0c.iq", "b5_0c.iq"]
PAIR_LANES = ("0", "1", "mrc", "div")


def _load_fm_ntsc():
    spec = importlib.util.spec_from_file_location("fm_ntsc", str(DEMOD_DIR / "fm_ntsc.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@dataclass
class GalleryEntry:
    id: str
    title: str
    files: List[str]
    format: str
    lane: str
    png: str
    width: int
    height: int
    lines_written: int
    lines_rejected: int
    rows_filled: int
    total_rows: int
    clicks_pm: int
    sample_rate_hz: int
    line_samples: float
    n_h: int
    n_eq: int
    n_broad: int
    vsync_found: bool


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def _encode_png_gray_stdlib(pixels: np.ndarray) -> bytes:
    h, w = pixels.shape
    raw = b"".join(b"\x00" + pixels[y].tobytes() for y in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    idat = zlib.compress(raw, level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def save_png_4x3(path: Path, luma: np.ndarray) -> Tuple[int, int]:
    """Stretch a 640x240 luma field to 4:3 (640x480) and write an 8-bit grayscale PNG."""
    h, w = luma.shape
    target_h = (w * 3) // 4
    arr = np.asarray(luma, dtype=np.uint8)
    if Image is not None:
        img = Image.fromarray(arr, mode="L")
        if h != target_h:
            resampling = getattr(Image, "Resampling", Image)
            img = img.resize((w, target_h), resampling.BILINEAR)
        img.save(path, format="PNG")
        return w, target_h

    if h != target_h:
        repeat_y = max(1, target_h // h)
        arr = np.repeat(arr, repeat_y, axis=0)
        if arr.shape[0] != target_h:
            idx = np.linspace(0, arr.shape[0] - 1, target_h).astype(np.intp)
            arr = arr[idx]
    path.write_bytes(_encode_png_gray_stdlib(arr))
    return w, target_h


def _infer_format(path: Path) -> str:
    if path.name in KNOWN_FORMATS:
        return KNOWN_FORMATS[path.name]
    if "_0c" in path.stem:
        return "pair"
    return "single"


def _discover_recordings(data_dir: Path) -> List[Path]:
    found = {p.name: p for p in data_dir.glob("*.iq") if p.is_file()}
    ordered: List[Path] = []
    for name in PREFERRED_ORDER:
        if name in found:
            ordered.append(found.pop(name))
    for name in sorted(found):
        ordered.append(found[name])
    return ordered


def _lane_code(fm, lane_name: str) -> int:
    return {
        "0": 0,
        "1": 1,
        "mrc": fm.LANE_MRC,
        "div": fm.LANE_DIV,
    }[lane_name]


def _decode_job(fm, data_dir: Path, files: List[str], fmt: str, lane_name: str, out_dir: Path, slug: str, title: str) -> GalleryEntry:
    st = fm.SnapDecoder()
    stride = 4 if fmt == "pair" else 2
    lane = _lane_code(fm, lane_name) if fmt == "pair" else 0
    lines_written = 0
    lines_rejected = 0
    clicks_pm = 0
    n_h = 0
    n_eq = 0
    n_broad = 0
    for fname in files:
        iq = fm._read_iq(str(data_dir / fname))
        steps = iq.size // stride
        st.decode_i16(iq, steps, stride, lane, 0)
        lines_written += int(st.lines_written)
        lines_rejected += int(st.lines_rejected)
        clicks_pm = max(clicks_pm, int(st.clicks_pm))
        n_h += int(st.n_h)
        n_eq += int(st.n_eq)
        n_broad += int(st.n_broad)

    luma = st.luma[:st.out_h, :]
    png_name = f"{slug}.png"
    w, h = save_png_4x3(out_dir / png_name, luma)
    rows_filled = int(np.count_nonzero(st.row_seq[:st.out_h]))

    return GalleryEntry(
        id=slug,
        title=title,
        files=files,
        format=fmt,
        lane=lane_name,
        png=png_name,
        width=w,
        height=h,
        lines_written=lines_written,
        lines_rejected=lines_rejected,
        rows_filled=rows_filled,
        total_rows=int(st.out_h),
        clicks_pm=clicks_pm,
        sample_rate_hz=int(st.fs),
        line_samples=round(float(st.line_samples), 2),
        n_h=n_h,
        n_eq=n_eq,
        n_broad=n_broad,
        vsync_found=bool(n_broad > 0),
    )


def _format_rate(hz: int) -> str:
    return f"{hz / 1_000_000:.2f} MS/s"


def render_html(entries: List[GalleryEntry]) -> str:
    cards: List[str] = []
    for e in entries:
        files_text = " + ".join(e.files)
        lane_label = f"lane {e.lane}" if e.format == "pair" else "single antenna"
        vsync_text = "yes" if e.vsync_found else "no"
        no_picture_html = ""
        if e.rows_filled == 0:
            no_picture_html = (
                '\n          <p class="no-picture">No picture: the decoder found no usable line in this recording.</p>'
            )
        cards.append(
            f"""      <article class="card">
        <a href="{html.escape(e.png)}" target="_blank" rel="noreferrer">
          <img src="{html.escape(e.png)}" width="{e.width}" height="{e.height}" alt="{html.escape(e.title)}" loading="lazy" />
        </a>
        <div class="meta">
          <h2>{html.escape(e.title)}</h2>
          <p class="sub">{html.escape(files_text)} &middot; {html.escape(lane_label)}</p>
          <dl class="stats">
            <div><dt>Lines</dt><dd>{e.lines_written} written / {e.lines_rejected} rejected ({e.rows_filled}/{e.total_rows} rows)</dd></div>
            <div><dt>FM clicks</dt><dd>{e.clicks_pm} &permil; ({e.clicks_pm}/1000)</dd></div>
            <div><dt>Sample rate</dt><dd>{_format_rate(e.sample_rate_hz)} ({e.sample_rate_hz:,} Hz)</dd></div>
            <div><dt>Pulses (H / EQ / BR)</dt><dd>{e.n_h} / {e.n_eq} / {e.n_broad} &middot; V-sync: {vsync_text}</dd></div>
          </dl>{no_picture_html}
        </div>
      </article>"""
        )

    cards_html = "\n".join(cards)
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Shramko Analog FPV Link — Decoded IQ Gallery</title>
    <style>
      :root {{ color-scheme: dark; }}
      body {{
        margin: 0;
        padding: 24px;
        background: #0b0e14;
        color: #e6edf3;
        font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      }}
      header {{
        max-width: 1280px;
        margin: 0 auto 24px auto;
        border-bottom: 1px solid #222938;
        padding-bottom: 16px;
      }}
      h1 {{ margin: 0 0 6px 0; font-size: 1.5rem; }}
      header p {{ margin: 0; color: #9aa6b2; font-size: 0.95rem; }}
      .grid {{
        max-width: 1280px;
        margin: 0 auto;
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
        gap: 20px;
      }}
      .card {{
        background: #131823;
        border: 1px solid #222938;
        border-radius: 8px;
        overflow: hidden;
      }}
      .card img {{
        display: block;
        width: 100%;
        height: auto;
        background: #000;
      }}
      .meta {{ padding: 14px 16px; }}
      .no-picture {{ margin: 12px 0 0 0; padding: 6px 8px; background: #3a1212; border-left: 3px solid #d9534f; color: #ffd7d5; font-size: 0.85rem; }}
      .meta h2 {{ margin: 0 0 4px 0; font-size: 1.05rem; }}
      .sub {{ margin: 0 0 12px 0; color: #9aa6b2; font-size: 0.85rem; }}
      .stats {{
        margin: 0;
        display: grid;
        gap: 6px;
        font-size: 0.85rem;
      }}
      .stats div {{
        display: flex;
        justify-content: space-between;
        gap: 12px;
        border-top: 1px solid #1c2332;
        padding-top: 6px;
      }}
      .stats dt {{ color: #9aa6b2; }}
      .stats dd {{ margin: 0; text-align: right; font-variant-numeric: tabular-nums; }}
    </style>
  </head>
  <body>
    <header>
      <h1>Shramko Analog FPV Link — Decoded IQ Gallery</h1>
      <p>Decoded with <code>demod/fm_ntsc.py</code> from recorded captures in <code>demod/data/</code>, stretched to 4:3 (640&times;480).</p>
    </header>
    <main class="grid">
{cards_html}
    </main>
  </body>
</html>
"""


def build_gallery(data_dir: Path, out_dir: Path) -> List[GalleryEntry]:
    fm = _load_fm_ntsc()
    out_dir.mkdir(parents=True, exist_ok=True)
    recordings = _discover_recordings(data_dir)
    usable = []
    for rec in recordings:
        if rec.stat().st_size == 0:
            print(f"Skipping empty recording: {rec.name}", file=sys.stderr)
        else:
            usable.append(rec)
    if recordings and not usable:
        raise FileNotFoundError(
            f"No non-empty .iq files found in {data_dir}"
        )
    recordings = usable
    if not recordings:
        raise FileNotFoundError(f"No .iq files found in {data_dir}")

    entries: List[GalleryEntry] = []

    names = {p.name for p in recordings}
    if "s8_1.iq" in names and "s8_6.iq" in names:
        entries.append(
            _decode_job(
                fm,
                data_dir,
                ["s8_1.iq", "s8_6.iq"],
                "single",
                "single",
                out_dir,
                "s8_1_plus_s8_6_combined",
                "s8_1 + s8_6 (combined full field)",
            )
        )

    for rec in recordings:
        fmt = _infer_format(rec)
        stem = rec.stem
        if fmt == "pair":
            for lane_name in PAIR_LANES:
                entries.append(
                    _decode_job(
                        fm,
                        data_dir,
                        [rec.name],
                        "pair",
                        lane_name,
                        out_dir,
                        f"{stem}_lane_{lane_name}",
                        f"{stem} (lane {lane_name})",
                    )
                )
        else:
            entries.append(
                _decode_job(
                    fm,
                    data_dir,
                    [rec.name],
                    "single",
                    "single",
                    out_dir,
                    stem,
                    stem,
                )
            )

    (out_dir / "index.html").write_text(render_html(entries), encoding="utf-8")
    (out_dir / "gallery.json").write_text(
        json.dumps([asdict(e) for e in entries], indent=2),
        encoding="utf-8",
    )
    return entries


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Decode all demod/data/*.iq recordings into 4:3 PNGs and an index.html gallery."
    )
    ap.add_argument(
        "out_dir",
        type=Path,
        help="Output folder outside the git repository where PNGs and index.html will be written.",
    )
    ap.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Folder containing .iq recordings (default: demod/data).",
    )
    ap.add_argument(
        "--allow-in-repo",
        action="store_true",
        help="Allow writing output inside the repository tree (not recommended for git cleanliness).",
    )
    args = ap.parse_args(argv)

    if args.out_dir.exists() and not args.out_dir.is_dir():
        print(
            f"error: output path is a file, not a directory: {args.out_dir}",
            file=sys.stderr,
        )
        return 2

    if not args.allow_in_repo and _is_inside(args.out_dir, REPO_ROOT):
        print(
            f"Refusing to write inside git repository ({REPO_ROOT}); "
            "pass a folder outside git (or --allow-in-repo).",
            file=sys.stderr,
        )
        return 2

    try:
        entries = build_gallery(args.data_dir, args.out_dir)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for e in entries:
        print(
            f"{e.png}: lines={e.lines_written} rej={e.lines_rejected} "
            f"rows={e.rows_filled}/{e.total_rows} clicks={e.clicks_pm}/1000 fs={e.sample_rate_hz}"
        )
    print(f"Wrote {len(entries)} PNGs and {args.out_dir / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
