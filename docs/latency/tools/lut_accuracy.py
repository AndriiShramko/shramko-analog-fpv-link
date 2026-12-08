# SPDX-License-Identifier: AGPL-3.0-or-later
"""Accuracy of discriminator options vs exact atan2 (codes: 127 == pi).
A: current fm_s8_ap.h (256-entry atan(min/max) LUT + UDIV), re-implemented bit-exact.
B: proposed CLZ-normalised 64x64 quadrant LUT (no divide), as in m7_kernels.c disc_q().
C: int8 (dot, cross) after per-chunk shift, atan2 on the E3T via a 256x256 LUT.
Signal: constant-envelope FM-like samples, 12-bit amplitude ~1500, random phase steps up to +-2.5 rad,
summed MRC style over 2 antennas x 2 lags (like new_mrc_d2).
"""
import sys
import numpy as np

rng = np.random.default_rng(1)
N = 400000
K = 127.0 / np.pi

# --- A: bit-exact port of odji_fm_s8_phase on (dot, cross) ---
lut256 = np.round(np.arctan(np.arange(256) / 256.0) * K).astype(np.int64)  # gen_atan_lut style


def disc_a(dot, crs):
    ad = np.abs(dot); ac = np.abs(crs)
    mx = np.maximum(ad, ac); mn = np.minimum(ad, ac)
    out = np.zeros_like(dot)
    nz = mx > 0
    while True:
        big = mx >= (1 << 24)
        if not big.any():
            break
        mx = np.where(big, mx >> 1, mx); mn = np.where(big, mn >> 1, mn)
    r = np.where(nz, ((mn << 8) + (mx >> 1)) // np.maximum(mx, 1), 0)
    r = np.minimum(r, 255)
    ang = lut256[r]
    ang = np.where(ac > ad, 0x40 - ang, ang)
    ang = np.where(dot < 0, 0x7F - ang, ang)
    out = np.where(crs < 0, -ang, ang)
    return np.where(nz, out, 0)


# --- B: 64x64 quadrant LUT indexed by CLZ-normalised |dot|,|cross| ---
ii, jj = np.meshgrid(np.arange(64), np.arange(64), indexing="ij")  # ii = ad>>s, jj = ac>>s
lut64 = np.round(np.arctan2(jj + 0.5, ii + 0.5) * K).astype(np.int64)


def clz32(x):
    x = x.astype(np.uint64)
    n = np.full(x.shape, 32, dtype=np.int64)
    nzm = x > 0
    n[nzm] = 31 - np.floor(np.log2(x[nzm].astype(np.float64))).astype(np.int64)
    return n


def disc_b(dot, crs):
    ad = np.abs(dot); ac = np.abs(crs)
    sh = 26 - clz32(ad | ac | 1)
    sh = np.clip(sh, 0, 31)
    ang = lut64[ad >> sh, ac >> sh]
    ang = np.where(dot < 0, 127 - ang, ang)
    return np.where(crs < 0, -ang, ang)


# --- C: int8 dot/cross with a per-chunk shift, then exact-rounded 256x256 LUT on the E3T ---
def disc_c(dot, crs, chunk=4096):
    out = np.empty_like(dot)
    prev_sh = 16
    for s in range(0, len(dot), chunk):
        d = dot[s:s + chunk]; c = crs[s:s + chunk]
        d8 = np.clip(d >> prev_sh, -128, 127); c8 = np.clip(c >> prev_sh, -128, 127)
        out[s:s + chunk] = np.round(np.arctan2(c8, d8) * K).astype(np.int64)
        m = int(max(np.abs(d).max(), np.abs(c).max()))
        prev_sh = max(0, m.bit_length() - 7)  # AGC for the next chunk (causal)
    return out


def make(amp, snr_db):
    ph_step = rng.uniform(-2.5, 2.5, N)
    ph = np.cumsum(ph_step)
    s = amp * np.exp(1j * ph)
    sig = []
    for _ in range(2):  # two antennas, same phase, independent noise
        n = (rng.standard_normal(N) + 1j * rng.standard_normal(N)) * amp / np.sqrt(2) * 10 ** (-snr_db / 20)
        x = s + n
        sig.append(np.clip(np.round(x.real), -2048, 2047).astype(np.int64)
                   + 1j * np.clip(np.round(x.imag), -2048, 2047).astype(np.int64))
    a, b = sig
    # MRC + 2:1: sum of lag-1 products over 2 antennas x 2 lags (same as new_mrc_d2)
    pa = a[0:-2:2]; a0 = a[1:-1:2]; a1 = a[2::2]
    pb = b[0:-2:2]; b0 = b[1:-1:2]; b1 = b[2::2]
    z = a0 * np.conj(pa) + b0 * np.conj(pb) + a1 * np.conj(a0) + b1 * np.conj(b0)
    dot = np.round(z.real).astype(np.int64); crs = np.round(z.imag).astype(np.int64)
    return dot, crs


for amp, snr in ((1500, 40), (1500, 15), (300, 40), (40, 30)):
    dot, crs = make(amp, snr)
    ref = np.arctan2(crs, dot) * K
    for name, f in (("A cur LUT+UDIV", disc_a), ("B 64x64 CLZ LUT", disc_b), ("C int8 dot/crs->E3T", disc_c)):
        e = f(dot, crs) - ref
        e = (e + 127) % 254 - 127
        print(f"amp={amp:5d} snr={snr:2d}dB  {name:22s} rms={np.sqrt(np.mean(e*e)):.3f} max={np.abs(e).max():.3f} codes")
sys.stdout.flush()
