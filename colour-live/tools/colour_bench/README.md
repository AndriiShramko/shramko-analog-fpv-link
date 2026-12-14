# colour_bench: offline checks for the NEON colour path (issue #92, option 2)

PC-only tools for the chroma stage of the live colour decoder (`colour-live/`, PR #93). Nothing here talks to a device.

| File | What |
|---|---|
| `colour_kernel.c/.h` | The per-row chroma render on its own, in four variants: `ref` (the arithmetic of PR #93), `half` (PR #114, `CVS_HALF_CHROMA 1`), `fast` (the restructured version; NEON on aarch64 with `-DCK_NEON`) and `truth` (the same filter in double precision, used as the yardstick). |
| `bench.c` | Synthetic 75 % NTSC bars into the kernel variants: bytes off the double-precision truth, hue per bar, ns per row; `--one V` renders a single row (for instruction traces). Exit code 1 if `fast` is off the truth in more than 1 % of the Cb,Cr bytes, or anywhere by more than 1 code. |
| `live_check.c` | Drives the real decoder (`cvbs_stream.c` of PR #93, with or without `-DCVS_NEON=1`) with a full interlaced NTSC signal (equalising and broad pulses, 20 IRE burst, 75 % bars, VTX crystal off by `--ppm`, optional noise) and dumps the Cb,Cr bytes of every delivered row, so two builds can be compared byte for byte. |

## Build and run

```bash
# kernel bench, x86-64 (scalar variants only)
gcc -O2 -std=gnu11 -D_GNU_SOURCE -o bench bench.c colour_kernel.c -lm && ./bench --iters 50
```

```bash
# kernel bench, aarch64 with NEON, the daemon's compiler and flags (zig 0.17.1), run under qemu-user
python3 -m ziglang cc -target aarch64-linux-musl -mcpu=cortex_a53 -O3 -fno-stack-protector -static -DCK_NEON \
    -o bench_a64 bench.c colour_kernel.c -lm && qemu-aarch64 -cpu cortex-a55 ./bench_a64 --iters 1
```

```bash
# the real decoder, scalar and NEON builds, same input, compare (D = colour-live/source/daemon_c1/stream)
for nv in 0 1; do python3 -m ziglang cc -target aarch64-linux-musl -mcpu=cortex_a53 -O3 -fno-stack-protector -static \
    -I"$D" -DCVS_NEON=$nv -o live_n$nv live_check.c "$D/cvbs_stream.c" -lm; done
qemu-aarch64 -cpu cortex-a55 ./live_n0 --frames 8 --out uv0.bin
qemu-aarch64 -cpu cortex-a55 ./live_n1 --frames 8 --out uv1.bin
cmp -l uv0.bin uv1.bin | wc -l
```

`--chroma 0.5` (the default) keeps the bars inside 0..255 with PR #93's chroma gain on this generator's levels (the
gain was set on the PR's own signal, whose burst reads about 1.9 times higher); with `--chroma 1` the outer bars clip
and the hue numbers mean nothing.

Diagnostic switches of `colour_kernel.c`: `-DCK_ACC_POS` (running float pixel position, as PR #93), `-DCK_REF_LO`
(one-pixel LO recurrence) and `-DCK_REF_BOX` (running-sum boxcar) put one part back in the reference order. With all
three, the scalar `fast` render equals `ref` byte for byte; `-DCK_ACC_POS` alone accounts for almost all of the
difference, which is the running position's float drift (up to 0.005 samples, 0.4 degree of subcarrier).

## How the cycle numbers were taken

qemu timings are emulation, not the A55. Per-row cost on the A55 was estimated by recording the instructions actually
executed for one row (`qemu-aarch64 -one-insn-per-tb -d exec,nochain -dfilter <kernel range>`), turning the trace back
into assembly with `objdump` and running it through LLVM's Cortex-A55 pipeline model (`llvm-mca -mcpu=cortex-a55`).
That counts the real loop trip counts, unrolling and tails, but not cache misses or branch mispredictions. The number
that decides the issue is the one on the goggles (`colour_replay.sh`, dropped records and row age, see issue #92).
