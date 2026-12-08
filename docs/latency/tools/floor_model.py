# SPDX-License-Identifier: AGPL-3.0-or-later
"""Monte-Carlo latency floor model: LED event -> analog NTSC camera -> RF -> goggles -> OLED photon.

Everything is in milliseconds. Parameters come from:
  NTSC: field 16.6833 ms (59.94 Hz), line 63.556 us, ~242 active lines per field.
  Goggles panel (fdt.dtb /seeya_049wd0x/.../seeya_049_re): pclk 237.6 MHz, htotal 1920+120+51+44=2135,
     vtotal 1080+16+14+2=1112 -> 100.08 Hz, row time 8.986 us, active scan 9.705 ms.
  LCDC latch: /soc/lcdc@f3480000/vop_lcdc0 next-cfg-offset-to-vsync = 1000 (us) -> a flip must be in
     1 ms before vsync (assumed meaning).
Camera models: pixel latency c0 (sensor line readout -> CVBS line out) + exposure/2.
Measured quantity "g2g": LED on at random time -> 50 % light change at the photodiode row.
"pix": camera CVBS line out -> photon of that line (excludes the camera's sampling wait and c0).
"""
import numpy as np

rng = np.random.default_rng(1)
N = 200_000

FIELD = 1000.0 / 59.94          # 16.6833 ms
LINE = FIELD / 262.5            # 63.556 us
ACT0, ACT_N = 20, 242           # first active line in field, active lines per field
PANEL_T = 1000.0 / (237.6e6 / (2135 * 1112)) # 9.992 ms at 100.08 Hz
ROW = PANEL_T / 1112
VBP = (14 + 2) * ROW            # rows before first active row after vsync
LATCH = 1.0                     # next-cfg-offset-to-vsync


def camera(c0, expo, line_frac):
    """Return (t_event, t_line_out) arrays for a scene point at relative height line_frac (0 top .. 1 bottom)."""
    t0 = rng.uniform(0, 1000, N)                    # LED switch-on time
    l = ACT0 + line_frac * ACT_N                    # field line index of the point
    # readout instants of that line: k*FIELD + l*LINE; the line shows the LED at >=50 % when
    # readout - expo/2 >= t0  -> first k with k*FIELD + l*LINE - expo/2 >= t0
    k = np.ceil((t0 + expo / 2 - l * LINE) / FIELD)
    t_read = k * FIELD + l * LINE
    t_out = t_read + c0
    return t0, t_out, l


def display_unsynced_front(t_ready, row_frac, phase=None):
    """Line written straight into the buffer being scanned (tearing allowed), free-running 100 Hz."""
    if phase is None:
        phase = rng.uniform(0, PANEL_T, N)
    t_row0 = phase + VBP + row_frac * 1080 * ROW     # first scan time of that row
    k = np.ceil((t_ready - t_row0) / PANEL_T)
    return t_row0 + k * PANEL_T


def display_unsynced_flip(t_field_done, row_frac, phase=None):
    """Whole field finished, then flipped at the next vsync whose latch deadline (vsync-1 ms) is not passed."""
    if phase is None:
        phase = rng.uniform(0, PANEL_T, N)
    k = np.ceil((t_field_done + LATCH - phase) / PANEL_T)
    vs = phase + k * PANEL_T
    return vs + VBP + row_frac * 1080 * ROW


def run(name, c0, expo, P, mode, emission="rolling", row_frac=0.5, fps_disp=None):
    t0, t_out, l = camera(c0, expo, row_frac)
    t_ready = t_out + P                         # line decoded and in display memory
    if mode == "front":
        t_ph = display_unsynced_front(t_ready, row_frac)
        scan_end = None
    elif mode == "flip":
        # the field containing this line is complete at end of the field's active video
        fld_start = np.floor((t_out - c0) / FIELD) * FIELD
        t_done = fld_start + (ACT0 + ACT_N) * LINE + c0 + P
        t_ph = display_unsynced_flip(t_done, row_frac)
    elif mode == "genlock":
        # panel running at exactly the field rate, scan phase chosen so every row is shown
        # a fixed margin after it is ready: pixel latency = P + margin
        t_ph = t_ready + 0.3
    elif mode == "genlock100":
        # 100 Hz panel scan started each field at the latest moment that still never overtakes data:
        # panel scans the active rows in 9.7 ms, the field delivers them in ~15.4 ms, so the top rows wait.
        fld_start = np.floor((t_out - c0) / FIELD) * FIELD
        data_t_last = fld_start + (ACT0 + ACT_N) * LINE + c0 + P
        scan_start = data_t_last + 0.3 - 1080 * ROW
        t_ph = scan_start + row_frac * 1080 * ROW
        t_ph = np.maximum(t_ph, t_ready + 0.3)
    else:
        raise ValueError(mode)
    if emission == "global":
        # panel loads the whole frame, then all rows emit together at the end of the active scan
        k_scan_end = t_ph - row_frac * 1080 * ROW + 1080 * ROW
        t_ph = k_scan_end
    g2g = t_ph - t0
    pix = t_ph - t_out
    return name, g2g, pix


def show(res):
    name, g2g, pix = res
    q = lambda a: (a.min(), a.mean(), np.percentile(a, 99))
    a, b = q(g2g), q(pix)
    print("%-58s g2g min/avg/p99 %5.1f %5.1f %5.1f | pixel %5.1f %5.1f %5.1f" % (name, *a, *b))


if __name__ == "__main__":
    print("Floor model, photodiode at mid height, LED event at random phase (ms)")
    for c0, expo, cam in ((1.5, 1.0, "cam no-buffer c0=1.5 E=1"), (1.5 + FIELD, 1.0, "cam 1-field buffer")):
        print("--", cam)
        show(run("ideal CRT-like (P=0, genlock, rolling)", c0, expo, 0.0, "genlock"))
        show(run("stream P=1.0, genlock 59.94 Hz, rolling", c0, expo, 1.0, "genlock"))
        show(run("stream P=1.0, 100 Hz scan re-phased per field", c0, expo, 1.0, "genlock100"))
        show(run("stream P=1.0, free 100 Hz, front-buffer lines", c0, expo, 1.0, "front"))
        show(run("stream P=1.0, free 100 Hz, front-buffer, GLOBAL emis.", c0, expo, 1.0, "front", "global"))
        show(run("stream P=1.0, free 100 Hz, whole-field flip", c0, expo, 1.0, "flip"))
        show(run("stream P=3.0, free 100 Hz, whole-field flip", c0, expo, 3.0, "flip"))
    print()
    print("Row dependence (cam no-buffer, P=1, free 100 Hz front-buffer): top/mid/bottom")
    for rf in (0.05, 0.5, 0.95):
        show(run("  row_frac=%.2f" % rf, 1.5, 1.0, 1.0, "front", row_frac=rf))
    print("Row dependence (cam no-buffer, P=1, whole-field flip): top/mid/bottom")
    for rf in (0.05, 0.5, 0.95):
        show(run("  row_frac=%.2f" % rf, 1.5, 1.0, 1.0, "flip", row_frac=rf))
    print()
    print("240 fps frame-count bias check: mean of ceil-quantised latency vs true (ideal genlock chain)")
    name, g2g, pix = run("x", 1.5, 1.0, 1.0, "genlock")
    T = 1000 / 240.0
    ph = rng.uniform(0, T, N)
    q = (np.ceil((g2g + ph) / T) - np.ceil(ph / T)) * T
    print("  true mean %.2f  frame-count mean %.2f  (sd per sample %.2f)" % (g2g.mean(), q.mean(), q.std()))
