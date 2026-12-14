#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""m7_ref.py -- numpy reference of the ABS8-D2 opt-ins of the M7 hook (ap_abs8_kernel.h abs8f_d2x_block):
  HB: [-1 0 9 16 9 0 -1]/32 over the 15.36 MS/s int8 phase steps d, output at every even index i from
      d[i], d[i-2], d[i-3], d[i-4], d[i-6] (causal, history 0 at start), round half away from zero, clip +-127
      (the rule of the DSP review's rows.c --d2 hb --hb hb7i.txt).
  DC: causal gated I/Q DC tracker, per pair (two ring steps): the words are corrected by the current estimate and
      clamped to -2048..2047 before the ABS8 table; while the gate is open the estimate E (Q7) follows the RAW words, E += x - (E >> 7) (alpha 1/128);
      gate IIR M += (d0 + d1) - (M >> 3) (M ~ 16 x mean d), gate open for the next pair when M <= -392
      (one-sided, sync-tip side; -0.6 rad/sample: 0.6 x 16 x 128/pi = 391.15 codes); the corrected words use dc = clip(E >> 7, +-128) as of the pair before.
Usage: m7_ref.py in.iq out.bin hb(0|1) dc(0|1) [layout 1|2] [lane 0|1]
  layout 1 = single [I,Q] int16, 2 = pair [Ia,Qa,Ib,Qb]; the table is the exact atan2 definition of ap_abs8_kernel.h
  (lround(atan2(q + 0.5, i + 0.5) * 128 / pi), i, q = the int8 of bits 4..11 of I and Q)."""
import numpy as np, sys

def abs8_code(i8, q8):
    a = np.arctan2(q8 + 0.5, i8 + 0.5) * 128 / np.pi
    return int(np.floor(a + 0.5)) & 0xff

def s8(x):
    x &= 0xff
    return x - 256 if x > 127 else x

TAB = None
def code_of(I, Q):
    i8 = s8(I >> 4); q8 = s8(Q >> 4)
    return int(TAB[(q8 + 128) * 256 + (i8 + 128)])

def build_tab():
    global TAB
    q, i = np.meshgrid(np.arange(-128, 128), np.arange(-128, 128), indexing='ij')
    a = np.arctan2(q + 0.5, i + 0.5) * 128 / np.pi
    TAB = (np.floor(a + 0.5).astype(np.int64) & 0xff).reshape(-1)

def d2x(I, Q, hb, dc):
    if TAB is None: build_tab()
    n = len(I) & ~1
    out = np.empty(n // 2, np.int64)
    p = 0; h1 = h2 = h3 = h4 = h6 = 0
    ei = eq = 0; dci = dcq = 0; m = 0; g = 0
    for j in range(0, n, 2):
        i0, q0, i1, q1 = int(I[j]), int(Q[j]), int(I[j + 1]), int(Q[j + 1])
        if dc:                                  # corrected value clamped to 12 bits (SSAT16 #12)
            c12 = lambda x: max(-2048, min(2047, x))
            a = code_of(c12(i0 - dci), c12(q0 - dcq)); b = code_of(c12(i1 - dci), c12(q1 - dcq))
        else:
            a = code_of(i0, q0); b = code_of(i1, q1)
        d0 = s8(a - p); d1 = s8(b - a)
        if hb:
            acc = -d0 + 9 * h2 + 16 * h3 + 9 * h4 - h6
            y = (acc + 16) >> 5 if acc >= 0 else -((16 - acc) >> 5)
            y = max(-127, min(127, y))
            h6 = h4; h4 = h2; h3 = h1; h2 = d0; h1 = d1
        else:
            y = (d0 + d1) >> 1
        out[j >> 1] = y
        if dc:
            if g:
                ei += i0 - (ei >> 7); eq += q0 - (eq >> 7)
                ei += i1 - (ei >> 7); eq += q1 - (eq >> 7)
                dci = max(-128, min(128, ei >> 7)); dcq = max(-128, min(128, eq >> 7))
            m += (d0 + d1) - (m >> 3)
            g = 1 if m <= -392 else 0
        p = b
    return out

def hb_codes(d):
    """HB alone on a given int8 step stream d (the rows.c rule), vectorised."""
    dd = np.r_[np.zeros(6, np.int64), np.asarray(d, np.int64)]
    i = np.arange(0, len(d), 2) + 6
    acc = -dd[i] + 9 * dd[i - 2] + 16 * dd[i - 3] + 9 * dd[i - 4] - dd[i - 6]
    y = np.where(acc >= 0, (acc + 16) // 32, -((16 - acc) // 32))
    return np.clip(y, -127, 127)

if __name__ == '__main__':
    v = np.fromfile(sys.argv[1], dtype='<i2').astype(np.int64)
    layout = int(sys.argv[5]) if len(sys.argv) > 5 else 1
    lane = int(sys.argv[6]) if len(sys.argv) > 6 else 0
    v = v.reshape(-1, 2 * layout)[:, 2 * lane:2 * lane + 2]
    o = d2x(v[:, 0], v[:, 1], int(sys.argv[3]), int(sys.argv[4]))
    o.astype(np.int8).tofile(sys.argv[2])
