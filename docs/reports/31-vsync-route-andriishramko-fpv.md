# Issue #31 — the compositor route vs `--fsync`: design note and verdict

Author: **andriishramko-fpv** (model and design done with Qwen on a Herdr PC)
Branch: `task/31-wave-model` → `collab/analog-low-latency`
Model: [`docs/latency/tools/wave31_model.py`](../latency/tools/wave31_model.py) — an independent PC model of
the rolling wave's two causes; it reproduces the issue's own figures (see §4 and the model's table).
Nothing here was run on the goggles. Every claim about AnalG3N, the writer or the panel cites its source.

## Summary (the short version)

- The compositor route **(c)** and `--fsync` **(b)** both remove the tear, because both put a **whole
  field** on the panel at a vsync boundary — the panel never scans a buffer that is being rewritten with
  the next field. The model shows 0 % torn refreshes for both, on either ring (§4).
- They differ in **delay** and in **risk**. In the model `(c)` is the slower route: it waits for the whole
  field before the compositor can present it, ≈ **+8.2 ms** over `--fsync` (20.76 ms against 12.57 ms mean
  field age at scan-out). `--fsync` pushes at row 109 and the scan stays ahead of the write, so it is the
  faster of the two tear-free routes.
- `(c)` is also the riskier route: it needs a library **injected into `dji_glasses`** that interposes
  `duss_hal_display_push_frame`, a restart of `dji_glasses`, and SELinux care. `--fsync` is a **writer-only
  flag** that already ships in v0.3 — no injection, no restart, no SELinux change.
- **Verdict: `--fsync` wins on both delay and risk.** The compositor route does not beat it on delay (it is
  slower in the model) and it is strictly more invasive. The compositor route is worth building only if we
  must coexist with the DJI compositor and its overlay UI (AnalG3N's case), or if a measurement on the
  goggles shows the compositor's present tick is faster than the modelled wait-for-whole-field (§5).

This matches the earlier decision in [`DISPLAY-ROUTE.md` §5](../latency/DISPLAY-ROUTE.md): *"moving the
picture into dji_glasses would gain nothing and feed it through a slower compositor tick."* The model now
puts a number on that "slower".

---

## 1. The two tear-free routes

### (b) `--fsync` — what v0.3 ships

The writer fills field *n* into a buffer the panel is **not** scanning, and pushes it once the write front
reaches row 109 (`pc_fsync_need`, the smallest front at which a push is safe for *any* later latch). The
panel keeps free-running at 100.079 Hz; the push is aligned to the next latch. No compositor is involved —
the picture goes straight to the VIDEO0 hardware plane. Source:
[`release/v0.3/source/writer/stream/plane/plane_core.h`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/release/v0.3/source/writer/stream/plane/plane_core.h)
lines 904-923 (`--fsync`, `pc_fsync_need`). The in-place writer it replaces is `pc_front_rows` /
`sdr_plane_out.c` lines 17-21 on `release/v0.1-alpha` (quoted in the issue).

### (c) the compositor route — how AnalG3N shows video

The daemon writes a canvas (AnalG3N: a 640×360 ARGB canvas). A **mod inside `dji_glasses`** blits that
canvas into the 1920×1080 frame-buffer dmabuf and pushes the frame again through
`duss_hal_display_push_frame`, which the mod **interposes** (`mod_display_hook.so`). The mod finds its
target by scanning `/proc/self/maps` for an exact `1920×1080×4` (8 294 400 B) dmabuf region and writes
strictly inside verified regions. The DJI compositor (`liblw_compositor.so`) then composites and presents;
it runs a `VsyncThread` (→ `activateComposing`) and a `PrivThread` (20 ms `event_wait` → `doComposing`).
Source: AnalG3N [`findings/mods-and-ui/display-compositor-and-ui.md`](https://github.com/0x796935/AnalG3N/blob/main/findings/mods-and-ui/display-compositor-and-ui.md)
§1-2 (clone `995f23b`), lines 11 (compositor threads) and 19 (surface compositing, dmabuf scan, repush,
interpose). Nobody has reported a wave on this path — it is whole-field at vsync, like `--fsync`.

The difference is **where the picture goes**: `--fsync` writes the VIDEO0 plane directly and bypasses
`dji_glasses`; the compositor route writes a canvas that `dji_glasses` blits and re-pushes through the DJI
compositor. That extra hop is what costs delay and what adds the risk.

---

## 2. What the compositor route hooks, and what it needs

If we built route (c) on Goggles 3 firmware 01.00.1400, it would need, in order:

1. **A mod injected into `dji_glasses`** that interposes `duss_hal_display_push_frame` (the AnalG3N
   `mod_display_hook.so` pattern). This is a library loaded **inside the DJI process**, not a separate
   daemon — the riskiest part, because a crash in it takes `dji_glasses` (and the stock digital video) down.
2. **The 1920×1080×4 dmabuf located at run time** by scanning `/proc/self/maps` (AnalG3N line 19). Writing
   outside a verified region corrupts memory, so the scan-and-verify step is mandatory, not optional.
3. **A restart of `dji_glasses`** to load the mod. Goggles Link already restarts `dji_glasses` in every
   session (`DISPLAY-ROUTE.md` §5), so this is not new — but the mod must survive it.
4. **SELinux care.** On a freshly switched-on pair the kernel is enforcing and a root shell can not see
   DJI's processes (the v0.3.1 fix in the 11 December journal). The mod runs inside `dji_glasses`' own
   context, so it does not need a new SELinux *policy*, but the start script must read the service state
   from init (`init.svc.dji_glasses`), not from the shell — the same fix v0.3.1 already made.

What it does **not** need: a kernel change, a `/vendor` write, or a firmware change. It stays inside the
rules of the #38 design (nothing installed that we can not undo without a PC).

---

## 3. How it is undone, how it fails safe, and the read-only checks first

**Undo.** Remove the mod and restart `dji_glasses` → stock digital video, no power cycle. This is the same
rollback the #38 design and the start script already use: the stock start is the fallback, confirmed by the
service property and by no maps of our files.

**Fail-safe.** Three layers, each ending in stock digital video:
- the mod fails to load, or the dmabuf scan finds no verified region → `dji_glasses` runs stock;
- the blit or the re-push fails → the last good frame stays, and the analog heartbeat goes stale;
- the heartbeat goes stale → the guard (from the #38 design) lifts the panel-mode hold by itself, so the
  panel returns to its stock timing. The route never holds the panel in a mode it can not restore.

**Read-only checks to run on our goggles first** (none of them writes anything):
1. `cat /proc/display/timing` — confirm the native 100.079 Hz mode and the VOP / plane layout the writer
   and the compositor route both depend on (`plane_core.h` `pc_parse_timing`).
2. `cat /proc/display/plane` — confirm the VIDEO0 plane (plane 4) and its blending state, the surface
   `--fsync` writes today and the compositor route would have to share.
3. Scan `dji_glasses`' `/proc/self/maps` for the `1920×1080×4` (8 294 400 B) dmabuf region — confirm the
   canvas target the mod would blit into actually exists on 01.00.1400.
4. `nm -D` / `objdump` on `libdji_display.so` — confirm `duss_hal_display_push_frame` is present and
   interposable (the symbol the mod hooks).
5. `getenforce` and a check that the start script can read `init.svc.dji_glasses` — confirm the SELinux
   state and the service-state path the v0.3.1 fix relies on.

Only after 1-5 pass would a mod be built, and it would be built behind the same armed interlock and
boot-counter guard as the #38 menu item.

---

## 4. The delay, from the model

[`wave31_model.py`](../latency/tools/wave31_model.py) simulates the capture ring (with and without the
4 ms foreign-DMA hole) against the three display routes on one timeline: panel 100.079 Hz scanning 1080
rows in 9.705 ms, NTSC fields at 59.94 Hz whose 240 rows are decoded over 15.25 ms, a synthetic pan, and
the bob placement from `plane_core.h`. Its table (6 s run):

| ring | route | old rows | torn | field age at scan-out (mean) |
|---|---|---|---|---|
| old | (a) in-place (v0.2) | 21.1 % | 40.5 % | 22.50 ms |
| old | (b) `--fsync` | 20.5 % | **0 %** | 26.72 ms |
| old | (c) compositor | 20.5 % | **0 %** | 34.91 ms |
| clean | (a) in-place (v0.2) | 0 % | 31.8 % | 8.35 ms |
| clean | (b) `--fsync` | **0 %** | **0 %** | 12.57 ms |
| clean | (c) compositor | **0 %** | **0 %** | 20.76 ms |

It reproduces the issue's own numbers: the old ring gives ≈ 23 % old rows (the wave, cause 1) and the
in-place writer tears on ≈ 30 % of refreshes on a clean stream (cause 2); the clean ring plus a whole-field
swap gives ≈ 0 % old rows, no tear, and ≈ +4.8 ms over the in-place writer (12.57 against 8.35 ms here).
The drift the model derives — 10.8 decoder rows per field, a row staying old ≈ 6 fields — matches the
journal's 10.7 and ≈ 6.

**Why (c) is the slower of the two tear-free routes.** `--fsync` pushes at row 109: the top of the field is
already in the buffer and the scan runs ahead of the write, so a row is shown soon after it is decoded. The
compositor route, as modelled, waits for the **whole** field before the compositor can present it — the
compositor presents whole frames — so every row waits for the last row of the field plus the present tick.
That is the ≈ +8.2 ms (20.76 against 12.57 ms) on a clean ring.

**The caveat that matters.** Route (c) is modelled as a push at field completion (`wait_complete`). The
real compositor tick is **not measured**: AnalG3N's notes give a `VsyncThread` and a `PrivThread` with a
20 ms `event_wait`, but not the present latency of our chain on 01.00.1400. If the compositor can present a
canvas that is still being filled (a partial frame at each vsync), route (c) would be faster than modelled
and could approach `--fsync`. That is the one number the model can not settle and the goggles must.

---

## 5. The verdict

**Does the compositor route beat `--fsync` on delay or on risk?**

- **On delay: no, not in the model.** `--fsync` is ≈ 8.2 ms faster on a clean ring (12.57 against 20.76 ms
  mean field age at scan-out), because it pushes at row 109 while the compositor route waits for the whole
  field. This rests on the `wait_complete` assumption; the one way route (c) could win on delay is a
  compositor that presents a partially-filled canvas, which is unmeasured (§4).
- **On risk: no, and it is not close.** `--fsync` is a writer-only flag that already ships in v0.3 — no
  library inside `dji_glasses`, no restart of a DJI process beyond what Goggles Link already does, no SELinux
  surface. Route (c) needs a mod injected into `dji_glasses` that interposes
  `duss_hal_display_push_frame`, a run-time dmabuf scan, and the SELinux/service-state care of §2. A crash
  in the mod takes the stock digital video down with it.

**So: keep `--fsync`.** The compositor route is worth building only if (i) we must coexist with the DJI
compositor and its overlay UI the way AnalG3N does, or (ii) a read-only-then-measured check on the goggles
shows the compositor's present tick is faster than the modelled wait-for-whole-field. Until then the
model gives the same answer as the earlier `DISPLAY-ROUTE.md` §5 decision, now with a number attached.

---

## What is proven, and what is a guess

**Proven (by the model, on a PC):** both whole-field routes remove the tear (0 % torn on either ring); the
old ring's hole is what leaves ≈ 21-23 % of rows old; `--fsync` is ≈ 4.8 ms slower than the in-place writer
and ≈ 8.2 ms faster than the modelled compositor route; the model reproduces the issue's figures.

**A guess / open (needs the goggles):** the compositor's real present latency on 01.00.1400 (the model
assumes a push at field completion); whether the compositor can present a partially-filled canvas; the
SELinux and mod-load details of running an interposing mod inside `dji_glasses` on a freshly-enforcing boot.
The read-only checks of §3 are the first step that could turn these into measurements.

## Sources

- AnalG3N `findings/mods-and-ui/display-compositor-and-ui.md` §1-2, clone `995f23b`: line 11 (compositor
  threads `VsyncThread` / `PrivThread` 20 ms), line 19 (dmabuf scan `1920×1080×4` = 8 294 400 B, blit,
  `odji_display_hook_repush`, `mod_display_hook.so` interposing `duss_hal_display_push_frame`).
- `release/v0.3/source/writer/stream/plane/plane_core.h` lines 904-923 (`--fsync`, `pc_fsync_need`);
  `release/v0.1-alpha/.../sdr_plane_out.c` lines 17-21 and `plane_core.h` `pc_front_rows` (the in-place
  writer, quoted in the issue).
- [`docs/latency/DISPLAY-ROUTE.md`](../latency/DISPLAY-ROUTE.md) §5 (the thin `dji_glasses` layer decision).
- [`docs/latency/tools/wave31_model.py`](../latency/tools/wave31_model.py) (this PR's independent model).
- The 11 December journal `docs/journal/2026-12-11-goggles3-clean-picture.md` (the two causes, the fix,
  the SELinux enforcing-boot fix).

Worked with Qwen 4 (local) on a Herdr PC.