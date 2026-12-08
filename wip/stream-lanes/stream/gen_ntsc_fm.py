#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# gen_ntsc_fm.py -- synthetic NTSC FM phase stream written directly as .ph records (stream_ph.h), with ground truth.
# Part of shramko-analog-fpv-link (lane A, 2026-12-08).
#
# Signal: luma-only NTSC at 15.36 MS/s as FM phase increments (rad/sample): sync tip -1.25, blanking -0.27,
# black -0.17, white +1.30 (the levels measured on the real VTX), quantised 127 codes == pi like the M7 output.
# Frame line n (decoder convention): n = 0 is the line whose 0H starts the first broad pulse of field 0.
#   field 0: pre-eq halves n 522..524, broad n 0..2, post-eq n 3..5, rows 0..239 = n 17..256
#   field 1: pre-eq halves (259,1)..(262,0), broad (262,1)..(265,0), post-eq (265,1)..(268,0), rows = n 280..519
# Pattern on every active row: 9 blocks = Gray code of (field*256 + row), MSB first (white/black), then a grey
# block and a black-to-white ramp. Decode a block at the pixel centre given by block_px() below.
# Impairments: --noise (rad rms), --clicks (per second, +-2pi spread over 2 samples), --gaps N (random 1-50 ms
# holes in sample_index), --vdel share (fields whose V interval is replaced by plain H lines), --ppm (source clock),
# --dc (carrier offset: a constant added to every phase increment, rad/sample).
# Receiver noise (no carrier: the phase increment of complex white noise) can stand before the video (--pre-noise s,
# goggles switched on before the drone) and in the middle (--mid-noise s, a loss of signal). After the middle noise
# the video comes from a new source (--ppm2, random line phase) or, with --same-src, the first source goes on; its
# carrier offset is --dc2 in both cases (a short --mid-noise with --same-src and --dc2 is a carrier step).
# Ground truth (text, one line per scan line): sync_pos n field_abs field row vdel gap. field_abs of the part after
# the middle noise is + 1000000 (segment 1). gap = 1 for lines that touch a gap or a segment boundary (excused).
import argparse
import struct
import numpy as np

FS = 15.36e6
FH = 15734.2657
PH_MAGIC = 0x31534850
CHUNK = 15360
TIP, BLANK, BLACK, WHITE = -1.25, -0.27, -0.17, 1.30
NL = 525
SEG = 1000000


def half_types(vdel_field0, vdel_field1):
    """type per (n, h): 0 normal-first-half (H pulse + video), 1 normal-second-half (video), 2 eq, 3 broad"""
    t = np.zeros((NL, 2), np.int8)
    t[:, 1] = 1
    def setv(halves, kind):
        for hh in halves:
            n, h = (hh // 2) % NL, hh % 2
            t[n, h] = kind
    f0 = (list(range(2 * 522, 2 * 525)), list(range(0, 6)), list(range(6, 12)))
    f1 = (list(range(519, 525)), list(range(525, 531)), list(range(531, 537)))
    for (pre, br, post), dele in ((f0, vdel_field0), (f1, vdel_field1)):
        if dele:
            continue
        setv(pre, 2); setv(br, 3); setv(post, 2)
    return t


def block_us():
    return 10.0, 52.0 / 12.0       # video starts 10.0 us after 0H, 12 blocks over 52 us


def synth(nsamp, L, t0, ttab, a, rng, dc):
    """nsamp samples of the source whose sample k is at source time k + t0 (int8 codes)"""
    b0, bw = block_us()
    us = FS / 1e6
    out = np.empty(nsamp, np.int8)
    BS = 1 << 20
    for s0 in range(0, nsamp, BS):
        s1 = min(nsamp, s0 + BS)
        k = np.arange(s0 - 4, s1 + 4, dtype=np.float64) + t0
        ln = np.floor(k / L).astype(np.int64)          # absolute line since frame 0 line 0
        u = k - ln * L                                  # samples into the line
        n = ln % NL
        frame = ln // NL
        h = (u >= L / 2).astype(np.int64)
        uh = u - h * (L / 2)
        typ = np.empty(len(k), np.int8)
        for fr in np.unique(frame):
            m = frame == fr
            typ[m] = ttab(int(fr))[n[m], h[m]]
        v = np.full(len(k), BLANK)
        uu = u / us                                     # us into the line
        # normal lines: H pulse 4.7 us; video on active rows
        m0 = typ == 0
        v[m0 & (uh / us < 4.7)] = TIP
        field = np.where(n >= 263, 1, 0)
        row = np.where(field == 1, n - 280, n - 17)
        act = (row >= 0) & (row < 240) & ((typ == 0) | (typ == 1))
        blk = np.floor((uu - b0) / bw).astype(np.int64)
        inv = act & (uu >= b0) & (uu < b0 + 12 * bw)
        code = field * 256 + row
        gray = code ^ (code >> 1)
        bit = (gray >> np.clip(8 - blk, 0, 8)) & 1
        val = np.where(blk <= 8, np.where(bit == 1, WHITE, BLACK),
                       np.where(blk == 9, 0.5 * (WHITE + BLACK), BLACK + (WHITE - BLACK) * ((uu - b0 - 10 * bw) / (2 * bw))))
        v[inv] = val[inv]
        # eq / broad
        m2 = typ == 2
        v[m2 & (uh / us < 2.3)] = TIP
        m3 = typ == 3
        v[m3 & (uh / us < 27.1)] = TIP
        # band limit (binomial 5 taps ~ 0.2 us rise)
        vf = np.convolve(v, np.array([1, 4, 6, 4, 1]) / 16.0, mode='same')[4:-4]
        if dc != 0.0:
            vf = vf + dc
        if a.noise > 0:
            vf = vf + rng.normal(0, a.noise, len(vf))
        if a.clicks > 0:
            nc = rng.poisson(a.clicks * (s1 - s0) / FS)
            pos = rng.integers(0, len(vf) - 1, nc)
            sg = rng.choice([-1.0, 1.0], nc)
            vf[pos] += sg * np.pi
            vf[pos + 1] += sg * np.pi
        if a.clicks > 0 or dc != 0.0:
            vf = (vf + np.pi) % (2 * np.pi) - np.pi
        out[s0:s1] = np.clip(np.round(vf * 127 / np.pi), -127, 127).astype(np.int8)
    return out


def noise_codes(n, rng):
    """receiver noise without a carrier: phase increment of complex white noise, quantised like the M7 output"""
    out = np.empty(n, np.int8)
    for s0 in range(0, n, 1 << 20):
        m = min(1 << 20, n - s0)
        z = rng.normal(size=m + 1) + 1j * rng.normal(size=m + 1)
        out[s0:s0 + m] = np.clip(np.round(np.angle(z[1:] * np.conj(z[:-1])) * 127 / np.pi), -127, 127).astype(np.int8)
    return out


def truth_lines(L, t0, nsamp, off, vdel, nf, seg):
    first = int(np.ceil(t0 / L))
    last = int(np.floor((t0 + nsamp) / L))
    lns = np.arange(first, last)
    sp = lns * L - t0 + off
    n = lns % NL
    fabs = 2 * (lns // NL) + (n >= 263)
    field = (n >= 263).astype(int)
    row = np.where(field == 1, n - 280, n - 17)
    row = np.where((row >= 0) & (row < 240), row, -1)
    vd = vdel[np.clip(fabs, 0, nf - 1)].astype(int)
    return sp, n, fabs + seg * SEG, field, row, vd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--fields', type=int, default=130)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--noise', type=float, default=0.0)
    ap.add_argument('--clicks', type=float, default=0.0)
    ap.add_argument('--gaps', type=int, default=0)
    ap.add_argument('--vdel', type=float, default=0.0)
    ap.add_argument('--ppm', type=float, default=30.0)
    ap.add_argument('--start', type=float, default=-1.0, help='start offset in lines (default random)')
    ap.add_argument('--dc', type=float, default=0.0, help='carrier offset of the (first) source, rad/sample')
    ap.add_argument('--pre-noise', type=float, default=0.0, help='seconds of receiver noise before the video')
    ap.add_argument('--mid-noise', type=float, default=0.0, help='seconds of receiver noise after half the fields')
    ap.add_argument('--same-src', action='store_true', help='after the middle noise the first source goes on')
    ap.add_argument('--ppm2', type=float, default=-40.0)
    ap.add_argument('--dc2', type=float, default=0.0)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)

    L = FS / (FH * (1.0 + a.ppm * 1e-6))          # samples per line
    t0 = a.start * L if a.start >= 0 else rng.uniform(0, NL * L)
    nfields_total = a.fields + 2
    nsamp = int(a.fields * NL / 2 * L)
    # fields with deleted V (absolute field index = 2*frame + field)
    nf = nfields_total + 2 + (int(a.mid_noise * FS / (NL * L / 2)) + 4 if a.mid_noise > 0 else 0)
    vdel = np.zeros(nf, bool)
    if a.vdel > 0:
        k = int(round(a.vdel * nf))
        vdel[rng.choice(nf, k, replace=False)] = True
    types = {}

    def ttab(frame):
        key = (bool(vdel[min(2 * frame, nf - 1)]), bool(vdel[min(2 * frame + 1, nf - 1)]))
        if key not in types:
            types[key] = half_types(*key)
        return types[key]

    pre = int(a.pre_noise * FS)
    mid = int(a.mid_noise * FS)
    nA = nsamp // 2 if mid else nsamp
    parts, truths, bounds = [], [], []
    if pre:
        parts.append(noise_codes(pre, rng))
        bounds.append(pre)
    parts.append(synth(nA, L, t0, ttab, a, rng, a.dc))
    truths.append(truth_lines(L, t0, nA, pre, vdel, nf, 0))
    if mid:
        nB = nsamp - nA
        parts.append(noise_codes(mid, rng))
        bounds += [pre + nA, pre + nA + mid]
        if a.same_src:
            LB, t0B = L, t0 + nA + mid
        else:
            LB = FS / (FH * (1.0 + a.ppm2 * 1e-6))
            t0B = rng.uniform(0, NL * LB)
        parts.append(synth(nB, LB, t0B, ttab, a, rng, a.dc2))
        truths.append(truth_lines(LB, t0B, nB, pre + nA + mid, vdel, nf, 1))
    out = np.concatenate(parts)
    ntot = len(out)

    # gaps: random holes of 1-50 ms, well apart
    keep = np.ones(ntot, bool)
    gaps = []
    if a.gaps:
        span = ntot // (a.gaps + 1)
        for g in range(a.gaps):
            ln_ = int(rng.uniform(1e-3, 50e-3) * FS)
            st = int((g + 1) * span + rng.uniform(-0.2, 0.2) * span)
            keep[st:st + ln_] = False
            gaps.append((st, ln_))

    # records
    with open(a.out, 'wb') as f:
        seq = 0
        idx = np.flatnonzero(np.diff(np.concatenate(([0], keep.astype(np.int8), [0]))) != 0)
        runs = idx.reshape(-1, 2)                       # [start, end) of kept runs
        for ri, (rs, re) in enumerate(runs):
            for c0 in range(rs, re, CHUNK):
                c1 = min(re, c0 + CHUNK)
                flags = 0x01 if (ri > 0 and c0 == rs) else 0
                hdr = struct.pack('<IIQIBBHIHH', PH_MAGIC, seq, c0, c1 - c0, 0, flags, 127, 0, 0xffff, 0xffff)
                f.write(hdr)
                f.write(out[c0:c1].tobytes())
                seq += 1

    # ground truth per scan line
    sp, n, fabs, field, row, vd = (np.concatenate(c) for c in zip(*truths))
    gap = np.zeros(len(sp), int)
    for st, ln_ in gaps:
        gap |= ((sp + 1.1 * L > st) & (sp - 0.1 * L < st + ln_)).astype(int)
    for b in bounds:
        gap |= ((sp + 1.1 * L > b) & (sp - 0.1 * L < b)).astype(int)
    with open(a.out + '.truth', 'w') as f:
        f.write('# L=%.6f t0=%.3f fields=%d noise=%g clicks=%g vdel=%g gaps=%s dc=%g pre_noise=%d mid_noise=%d '
                'same_src=%d dc2=%g\n' % (L, t0, a.fields, a.noise, a.clicks, a.vdel, ';'.join('%d+%d' % g for g in gaps),
                                          a.dc, pre, mid, int(a.same_src), a.dc2))
        for i in range(len(sp)):
            f.write('%.3f %d %d %d %d %d %d\n' % (sp[i], n[i], fabs[i], field[i], row[i], vd[i], gap[i]))
    print('samples %d records %d L=%.4f t0=%.1f vdel_fields=%d gaps=%s pre=%d mid=%d' % (ntot, seq, L, t0, int(vdel.sum()),
                                                                                      gaps, pre, mid))


if __name__ == '__main__':
    main()
