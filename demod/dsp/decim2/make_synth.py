#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# make_synth.py -- synthetic 30.72 MS/s NTSC FM I/Q and the decimation comparison for issue #18.
# Part of shramko-analog-fpv-link. Runs on a PC only; writes the generated .iq files to a temp folder
# (the repo .gitignore blocks *.iq outside demod/data on purpose) and runs the C decoder on them.
#
# The signal: luma-only NTSC, the line layout of gen_ntsc_fm.py on wip/stream-lanes-handoff (H pulse 4.7 us at
# the sync tip, blanking porch, 12 Gray-code video blocks + a ramp over 52 us, equalizing/broad pulses in the V
# interval), FM phase increments at the levels measured on the real VTX scaled to 30.72 MS/s (the 15.36 levels
# -1.25/-0.27/-0.17/+1.30 rad/sample halved, the frequency is the same), band-limited like the reference
# (5-tap binomial), then additive complex noise to a target C/N. Length: 167936 samples, the same as b5_0c.iq.
#
# The candidates (mirrors of demod/dsp/decim2/decim2.c): pick-one, pair average, 7/11/15-tap half-band Q15,
# and the two-sample discriminator (its int8 codes are integrated back to I/Q so cvbs_snap can decode them).
#
# usage: python -X utf8 -I demod/dsp/decim2/make_synth.py [--decode-data PATH] [--keep DIR]
import argparse
import os
import subprocess
import tempfile

import numpy as np

FS = 30.72e6
FH = 15734.2657
NL = 525
TIP, BLANK, BLACK, WHITE = -0.625, -0.135, -0.085, 0.65   # rad/sample at 30.72 MS/s (the 15.36 levels halved)
NSAMP = 167936                                             # the same length as demod/data/b5_0c.iq
HB = {
    7: np.array([-278, 0, 8031, 16384, 8031, 0, -278], np.int64),
    11: np.array([167, 0, -1383, 0, 9514, 16384, 9514, 0, -1383, 0, 167], np.int64),
    15: np.array([-119, 0, 528, 0, -2233, 0, 9955, 16384, 9955, 0, -2233, 0, 528, 0, -119], np.int64),
}


def ntsc_phase_increments(n, seed=1):
    """Phase increments (rad/sample at FS) of a luma NTSC run, the gen_ntsc_fm.py layout at 30.72 MS/s.
    The window starts at the pre-equalizing half-lines (line 522) so a 167936-sample run always contains a
    whole V interval, like the real b5_0c capture does."""
    rng = np.random.default_rng(seed)
    L = FS / FH
    t0 = 522.0 * L
    k = np.arange(n, dtype=np.float64) + t0
    ln = np.floor(k / L).astype(np.int64)
    u = k - ln * L
    n_line = ln % NL
    frame = ln // NL
    h = (u >= L / 2).astype(np.int64)
    uh = u - h * (L / 2)
    us = FS / 1e6
    # V interval: pre-eq (2.3 us pulses) on lines 522-524 and 259-262, broad (27.1 us) on 0-2 and 262-265,
    # post-eq on 3-5 and 265-268 -- every frame, as in the reference's half_types
    pre = ((n_line >= 522) & (n_line <= 524)) | ((n_line >= 259) & (n_line <= 262))
    broad = ((n_line >= 0) & (n_line <= 2)) | ((n_line >= 262) & (n_line <= 265))
    post = ((n_line >= 3) & (n_line <= 5)) | ((n_line >= 265) & (n_line <= 268))
    vinterval = pre | broad | post
    v = np.full(n, BLANK)
    v[(h == 0) & (~vinterval) & (uh / us < 4.7)] = TIP        # H pulse, first half of a normal line only
    field = np.where(n_line >= 263, 1, 0)
    row = np.where(field == 1, n_line - 280, n_line - 17)
    act = (row >= 0) & (row < 240)
    uu = u / us
    b0, bw = 10.0, 52.0 / 12.0
    blk = np.floor((uu - b0) / bw).astype(np.int64)
    inv = act & (uu >= b0) & (uu < b0 + 12 * bw)
    code = field * 256 + row
    gray = code ^ (code >> 1)
    bit = (gray >> np.clip(8 - blk, 0, 8)) & 1
    val = np.where(blk <= 8, np.where(bit == 1, WHITE, BLACK),
                   np.where(blk == 9, 0.5 * (WHITE + BLACK),
                            BLACK + (WHITE - BLACK) * ((uu - b0 - 10 * bw) / (2 * bw))))
    v[inv] = val[inv]
    v[pre & (uh / us < 2.3)] = TIP                            # equalizing pulses
    v[post & (uh / us < 2.3)] = TIP
    v[broad & (uh / us < 27.1)] = TIP                         # broad pulses
    v = np.convolve(v, np.array([1, 4, 6, 4, 1]) / 16.0, mode='same')   # the reference's band limit
    return v


def synth_iq(n, cn_db, amp, seed=1):
    """Complex I/Q of the FM signal at FS with additive noise to a target C/N, int16 (12-bit range)."""
    v = ntsc_phase_increments(n, seed)
    phase = np.cumsum(v)
    rng = np.random.default_rng(seed + 1000)
    sigma = amp / np.sqrt(2.0 * 10.0 ** (cn_db / 10.0))
    z = amp * np.exp(1j * phase) + sigma * (rng.normal(size=n) + 1j * rng.normal(size=n))
    return np.round(z.real).astype(np.int16), np.round(z.imag).astype(np.int16)


# ---- the candidates, mirrors of decim2.c ----

def avg2_iq(si, sq):
    si_s = si.astype(np.int64)[0::2] + si.astype(np.int64)[1::2]
    sq_s = sq.astype(np.int64)[0::2] + sq.astype(np.int64)[1::2]
    ri = np.where(si_s >= 0, (si_s + 1) // 2, (si_s - 1) // 2)   # round half away from zero
    rq = np.where(sq_s >= 0, (sq_s + 1) // 2, (sq_s - 1) // 2)
    return ri.astype(np.int16), rq.astype(np.int16)


def halfband_iq(zi, zq, nt):
    h = HB[nt]
    c = (len(h) - 1) // 2
    n = len(zi)
    m = n // 2
    out = np.empty(2 * m, np.int16)
    for comp, z in ((0, zi), (1, zq)):
        zp = np.concatenate([np.zeros(c, np.int64), z.astype(np.int64), np.zeros(c, np.int64)])
        acc = np.zeros(n, np.int64)
        for j in range(len(h)):
            acc += h[j] * zp[j:j + n]
        ae = acc[0:2 * m:2]                                   # the decimated outputs, at 2k like decim2.c
        y = np.where(ae >= 0, (ae + 16384) >> 15, -(((-ae) + 16384) >> 15))
        out[comp::2] = np.clip(y, -32768, 32767).astype(np.int16)
    return out[0::2], out[1::2]


def disc2_codes(zi, zq, cpp=127):
    """arg(z[2k+2] * conj(z[2k])) quantised, the decim2.c disc2 (even samples only, like in[4k]/in[4k+4]);
    numpy angle stands in for the CORDIC."""
    z = zi.astype(np.float64) + 1j * zq.astype(np.float64)
    ze = z[0::2]
    prod = ze[1:] * np.conj(ze[:-1])
    code = np.round(np.angle(prod) * cpp / np.pi).astype(np.int64)
    return np.clip(code, -127, 127)


def disc2_iq(codes, amp):
    """Integrate the int8 phase stream back to I/Q so cvbs_snap can decode it."""
    phase = np.cumsum(codes.astype(np.float64) * np.pi / 127.0)
    z = amp * np.exp(1j * phase)
    return np.round(z.real).astype(np.int16), np.round(z.imag).astype(np.int16)


def write_iq(path, zi, zq):
    v = np.empty(2 * len(zi), np.int16)
    v[0::2] = zi
    v[1::2] = zq
    v.tofile(path)


def read_pgm(path):
    with open(path, 'rb') as f:
        data = f.read()
    parts = data.split(b'\n', 3)
    w, h = parts[1].split()
    return np.frombuffer(parts[3], np.uint8).reshape(int(h), int(w)).astype(np.float64)


def psnr(a, b):
    mse = np.mean((a - b) ** 2)
    if mse <= 1e-12:
        return 99.0
    return 10.0 * np.log10(255.0 ** 2 / mse)


def dec_disc(zi, zq):
    z = zi.astype(np.float64) + 1j * zq.astype(np.float64)
    return np.angle(z[1:] * np.conj(z[:-1]))


def noise_band_share(d, fs=15.36e6, lo=0.0, hi=4.2e6):
    """Share (dB) of a discriminator output's AC power that sits in [lo, hi] Hz."""
    d = d - np.mean(d)
    f = np.fft.rfftfreq(len(d), 1 / fs)
    p = np.abs(np.fft.rfft(d)) ** 2
    band = (f >= lo) & (f <= hi)
    return 10.0 * np.log10((p[band].sum() + 1e-12) / (p.sum() + 1e-12))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--decode-data', default='decode_data')
    ap.add_argument('--keep', default='')
    ap.add_argument('--repo', default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
    a = ap.parse_args()
    repo = a.repo
    tmp = a.keep or tempfile.mkdtemp(prefix='decim2_')
    os.makedirs(tmp, exist_ok=True)
    dd = os.path.join(repo, a.decode_data) if not os.path.isabs(a.decode_data) else a.decode_data

    # ---- the real recording: b5_0c lane 1 ----
    v = np.fromfile(os.path.join(repo, 'demod', 'data', 'b5_0c.iq'), dtype='<i2').reshape(-1, 4)
    ri, rq = v[:, 2].astype(np.float64), v[:, 3].astype(np.float64)   # lane 1 = [Ib, Qb]
    rms = float(np.sqrt(np.mean(ri ** 2 + rq ** 2) / 2))
    z = ri + 1j * rq
    rho = float(abs(np.sum(z ** 2)) / np.sum(np.abs(z) ** 2))
    dr = dec_disc(ri.astype(np.int16), rq.astype(np.int16))
    clicks = int(np.sum(np.abs(np.diff(dr)) > 1.0))
    print('b5_0c lane 1 (real, 30.72 MS/s): rms %.0f  rho %.4f  disc rms %.3f rad  clicks>1rad %d/%d'
          % (rms, rho, float(np.sqrt(np.mean(dr ** 2))), clicks, len(dr)))

    amp = int(round(rms * np.sqrt(2)))   # match the real rms with a constant-envelope signal
    print('synthetic amplitude matched to the real rms: %d' % amp)

    signals = [('b5_0c_lane1', ri.astype(np.int16), rq.astype(np.int16))]
    for cn in (30, 20, 14):
        si, sq = synth_iq(NSAMP, cn, amp)
        signals.append(('synth_%ddB' % cn, si, sq))

    rows = []
    for name, si, sq in signals:
        full = os.path.join(tmp, name + '_full.iq')
        write_iq(full, si, sq)
        base_pgm = os.path.join(tmp, name + '_full.pgm')
        r = subprocess.run([dd, base_pgm, full, 'single'], env={**os.environ, 'FS_AUTO': '1'},
                           capture_output=True, text=True)
        base_line = [l for l in r.stdout.splitlines() if 'lines=' in l][0]
        base_lines = int(base_line.split('lines=')[1].split()[0])
        base_img = read_pgm(base_pgm)
        print('%s: full-rate decode lines=%d' % (name, base_lines))

        cand = {'pick1': (si[::2], sq[::2]), 'avg2': avg2_iq(si, sq)}
        for nt in (7, 11, 15):
            cand['hb%d' % nt] = halfband_iq(si, sq, nt)
        cand['disc2'] = disc2_iq(disc2_codes(si, sq), amp)

        for tag, (ci, cq) in cand.items():
            path = os.path.join(tmp, '%s_%s.iq' % (name, tag))
            write_iq(path, ci, cq)
            pgm = os.path.join(tmp, '%s_%s.pgm' % (name, tag))
            r = subprocess.run([dd, pgm, path, 'single'], env={**os.environ, 'FS_AUTO': '1'},
                               capture_output=True, text=True)
            line = [l for l in r.stdout.splitlines() if 'lines=' in l]
            lines = int(line[0].split('lines=')[1].split()[0]) if line else -1
            img = read_pgm(pgm)
            p = psnr(img, base_img) if img.shape == base_img.shape else -1.0
            nb = noise_band_share(dec_disc(ci, cq))
            rows.append((name, tag, base_lines, lines, p, nb))
            print('  %-6s lines=%3d  psnr_vs_full=%6.2f dB  noise_share_0-4.2MHz=%6.2f dB'
                  % (tag, lines, p, nb))

    print('\n# summary: signal, candidate, full-rate lines, decimated lines, psnr vs full-rate decode,')
    print('#          noise share in 0-4.2 MHz of the discriminator output (dB rel)')
    for name, tag, bl, lines, p, nb in rows:
        print('%-13s %-6s full=%3d dec=%3d psnr=%6.2f noise=%6.2f' % (name, tag, bl, lines, p, nb))


if __name__ == '__main__':
    main()