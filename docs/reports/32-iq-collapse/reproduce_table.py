"""Reproduce the README table for demod/data/raw-2026-12-11 (issue #32).

Reads each dump's lane a as int16 LE (8 bytes per step [I_a, Q_a, I_b, Q_b], only lane a is
written with antenna mask 0x04) and recomputes, for every file:
  rms                — root-mean-square of |z| after removing the mean (the README's rms column)
  clip share         — percent of steps with I or Q pinned at the ±2047 converter rails
  circularity        — |mean(z^2)| / mean(|z|^2) after removing the mean (whole file)
  per-1024 median/p90 — the same circularity over 1024-step blocks

The expected numbers from the README are embedded and checked, so this script is self-verifying:
run it and it prints OK next to every row that matches.
"""
import os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'demod', 'data', 'raw-2026-12-11'))

# demod/data/raw-2026-12-11/README.md "First numbers" table: (rms, clip%, circularity, med, p90)
EXPECTED = {
    'w5-near-on-post': (1881, 0.016, 0.778, 0.95, 0.96),
    'w7-near-on-post': (1888, 0.062, 0.801, 0.97, 0.99),
    'w5-off-post':     (67,   0.0,   0.021, 0.05, 0.10),
    'w7-off-post':     (83,   0.0,   0.240, 0.06, 0.18),
    'w5-off-post-bw5': (68,   0.0,   0.016, 0.05, 0.11),
    'w6-mid-on-adc':   (2569, 100.0, 0.034, 0.08, 0.37),
    'w6-off-adc':      (93,   0.0,   0.231, 0.17, 0.39),
    'w5-off-adc':      (94,   0.0,   0.287, 0.15, 0.38),
}


def load_lane_a(name):
    v = np.fromfile(os.path.join(DATA, name + '.iq'), dtype='<i2').reshape(-1, 4)
    return v[:, 0], v[:, 1]


def circularity(zc):
    return abs(np.mean(zc ** 2)) / np.mean(np.abs(zc) ** 2)


def main():
    print('%-18s %6s %8s %6s %5s %5s    README (rms clip%% circ med p90)' %
          ('file', 'rms', 'clip%', 'circ', 'med', 'p90'))
    all_ok = True
    for name, exp in EXPECTED.items():
        i, q = load_lane_a(name)
        z = i.astype(float) + 1j * q.astype(float)
        zc = z - z.mean()
        rms = float(np.sqrt(np.mean(np.abs(zc) ** 2)))
        clip = 100.0 * float(np.mean((np.abs(i) >= 2047) | (np.abs(q) >= 2047)))
        circ = float(circularity(zc))
        nblk = (len(zc) // 1024) * 1024
        blocks = [circularity(zc[k:k + 1024]) for k in range(0, nblk, 1024)]
        med = float(np.median(blocks))
        p90 = float(np.percentile(blocks, 90))
        er, ec, ecu, emed, ep90 = exp
        ok = (abs(rms - er) <= 2 and abs(clip - ec) <= 0.05 and abs(circ - ecu) <= 0.01
              and abs(med - emed) <= 0.02 and abs(p90 - ep90) <= 0.02)
        all_ok = all_ok and ok
        print('%-18s %6.0f %8.3f %6.3f %5.2f %5.2f    [%d %g %g %g %g] %s' %
              (name, rms, clip, circ, med, p90, er, ec, ecu, emed, ep90, 'OK' if ok else 'DIFF'))
    print()
    print('Every number matches the README table.' if all_ok
          else 'Some rows differ from the README — see DIFF above.')


if __name__ == '__main__':
    main()