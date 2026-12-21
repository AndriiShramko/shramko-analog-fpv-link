# v0.4 source: what is upstream, what we changed, how it is built

## Upstream, pinned

`tinkerglass-analog/` is a copy of the tinkglass analog mod (view and radio hook) plus the four SDK headers and
`files_lock.h` it includes. The view/ and hook/ trees are from https://github.com/tinkerglass-org/tinkerglass-mod-analog at tag `v0.8.1`
(commit `5f036ad2474ec0f4dcc39ba19ee7df42abdf3329`, 21.12.2026); the sdk/ headers and `files_lock.h` are unchanged
from the platform repo (https://github.com/tinkerglass-org/tinkerglass) at
`f5042f0e659ed44044d432cf1161fec74ce1bbb6`. The view/ and hook/ trees were copied byte-for-byte from the v0.8.1 tag;
`.gitattributes` keeps them LF.

## Our changes (all of them: `tinkerglass-shramko.patch`, 4 files, +33 lines)

Every change is behind `#ifdef SHRAMKO_STANDALONE`; without that define the files build as upstream.

| File | Change | Why |
|---|---|---|
| `sdk/tg_contract.h` | `TG_PATH_*` roots moved to `/data/local/tmp/shramko-v04/...` | Volatile only: no tinkerglass data folders on the goggles; our stop removes the one folder |
| `view/screen.c` | `lease_take()`/`lease_give()` become no-ops | The display lease is a tinkerglass hub protocol; without the hub there is nobody to ask, and our goggles lock already makes us the only user |
| `view/load.c` | two trailing `scan:allow device-safety` comments on the `bootarea.img` mentions | The quarantine scanner flags the loader's intentional firmware-image references as REVIEW; the comments confirm them |
| `view/view.c` | verb `version` (prints the attribution) | Called by `analog_v04.sh` |

Not changed: the radio hook, its sentinel check (it refuses unless the radio's start slot and band table hold the
stock words), the image loader, the decoder, the scan, the writer.

## GUI hide (`gui_hide/shramko_gui.c`, a separate library, not in the patch)

DJI's home screen is opaque and covers the video plane, and only the process that owns a display plane may change its
blending. `libshramko_gui.so` is adapted from tinkerglass `device/core/display/display.c` at the same commit
(AGPL-3.0-or-later, Copyright (c) 2026 Zuim): the entry detour of `duss_hal_display_push_frame`, the GUI plane
capture and global alpha 0. `analog_v04.sh` preloads it into a `dji_glasses` that it starts for the session; the stop
path starts the stock service again. It writes only under `/data/local/tmp/shramko-v04/run`.

## Build (`build_v04.sh`)

- Android NDK r27d (`Pkg.Revision 27.3.13750724`), Windows host. Zip SHA-256
  `82094f53e66a76b6a9ec4fc35a5076091a92de3b91d13c5d4a7cfdb226304c59` (SHA-1 `56607cbccd3642d4a1991f6bb3114a00f884f426`
  as published on the NDK downloads wiki).
- `analog_view`: clang `--target=aarch64-linux-android28`, `-O2` (`-O3` for the decoder units as upstream), PIE,
  RELRO/now, stack protector, `_FORTIFY_SOURCE=2`, `--build-id=none`, stripped, build paths mapped away. The script
  refuses a result with a dependency other than libc/libdl/libm, with text relocations, or with a build path inside.
- `radio_hook.bin`: clang `--target=armv7em-none-eabi -mcpu=cortex-m7 -mthumb`, `-Werror`, `ld.lld -T hook.ld`,
  `llvm-objcopy -O binary`; must be at most 24576 bytes (the hook slot); it is 24160.
- `libshramko_gui.so`: the same clang and target, shared library, stripped; the script refuses it without the
  `duss_hal_display_push_frame` export.
- Two builds in a row give the same bytes. SHA-256 in `../SHA256SUMS.txt` and pinned in `../analog_v04.sh`.

## PC check (`replay/replay_ph.c`)

Feeds our PHS1 phase recordings to the unmodified decoder (`fm_cvbs_demod.c`, `settings.c` with defaults) and writes
the fields as PPM. Build with any C11 compiler, e.g. `python -m ziglang cc -O2 -std=gnu11 -DCVBS_OUT_YUV -I
tinkerglass-analog/view -o replay_ph replay/replay_ph.c tinkerglass-analog/view/fm_cvbs_demod.c
tinkerglass-analog/view/settings.c`. Results are in the v0.4 pull request.
