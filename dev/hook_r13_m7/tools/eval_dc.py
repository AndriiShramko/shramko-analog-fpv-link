#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""eval_dc.py -- sync-tip error of D2 streams written by run_m7_test.sh (C kernel outputs c_<variant>_<file>_<lane>.bin).
Tips are found on the float discriminator of the mean-removed recording (the DSP review's f1.py rule: 16-sample
smoothed step below lo + 0.35 (median - lo) for 3.5-6 us); error = rms of (step - tip median) inside each tip, 0.6 us
cut at both ends, first two tips skipped (tracker start-up), in rad per 15.36 MS/s sample (D2 code x pi / 128).
Baselines: pair = the shipped kernel on the raw words (no DC removal); mean = the same kernel on the words with the
whole-file I/Q mean removed (a static DC correction, run_m7_test.sh writes c_mean_*). The dB columns are the rms
ratio against the baseline named in each column.
usage: eval_dc.py outdir data_dir"""
import numpy as np, sys
out, D = sys.argv[1], sys.argv[2]
fs = 15.36e6
def tips(d):
    s = np.convolve(d, np.ones(16) / 16, 'same'); lo = np.percentile(s, 2); hi = np.median(s); thr = lo + 0.35 * (hi - lo)
    b = s < thr; T = []; i = 0; n = len(b)
    while i < n:
        if b[i]:
            j = i
            while j < n and b[j]: j += 1
            if 3.5e-6 * fs <= j - i <= 6e-6 * fs: T.append((i, j))
            i = j
        else: i += 1
    return T
for f, lay, lane in (('s8_1', 1, 0), ('s8_6', 1, 0), ('s4_3', 1, 0), ('t_a0c', 2, 0), ('t_a0c', 2, 1)):
    v = np.fromfile('%s/%s.iq' % (D, f), dtype='<i2').astype(float).reshape(-1, 2 * lay)
    z = v[:, 2 * lane] + 1j * v[:, 2 * lane + 1]; z0 = z - z.mean()
    T = tips(np.angle(z0[1:] * np.conj(z0[:-1])))
    cut = int(0.6e-6 * fs) // 2 + 1
    def te(o):
        r = []
        for a, b in T[2:]:
            x = o[a // 2 + 1 + cut:b // 2 - cut].astype(float) * np.pi / 128; r.append(x - np.median(x))
        r = np.concatenate(r); return np.sqrt(np.mean(r ** 2))
    e = {k: te(np.fromfile('%s/c_%s_%s_%d.bin' % (out, k, f, lane), dtype=np.int8)) for k in ('pair', 'mean', 'hb', 'dc', 'both')}
    db = lambda a, b: 20 * np.log10(e[a] / e[b])
    print('%-6s lane %d tips %3d | raw pair %.4f | static mean %.4f (%+.2f dB vs raw) | tracker dc %.4f (%+.2f dB vs raw, '
          '%+.2f dB vs static mean) | hb %.4f (%+.2f dB vs raw pair) | hb+dc %.4f (%+.2f dB vs hb)'
          % (f, lane, len(T), e['pair'], e['mean'], db('pair', 'mean'), e['dc'], db('pair', 'dc'), db('mean', 'dc'),
             e['hb'], db('pair', 'hb'), e['both'], db('hb', 'both')))
