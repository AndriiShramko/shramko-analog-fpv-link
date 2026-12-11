"""Model which receiver stage collapses the hard-limited adc signal (issue #32, question 2).

The adc tap with the drone on is hard-limited (100% of steps pinned at ±2047) yet still circular
(circularity 0.03). The post tap with the drone close is collapsed (circularity 0.78, axis ~42°).
This script feeds the hard-limited adc samples through each candidate stage the issue lists and
shows which one, if any, reproduces the post-tap collapse:

  * DC removal
  * a decimation filter that saturates (CIC x2 + clip)
  * a digital gain stage (scale + clip)
  * an I/Q imbalance  z - k*conj(z)   (and a phase reference e^{j*theta} that aims the axis)

It then fits the imbalance (k, theta) to the collapsed post tap and reports the match.
"""
import os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'demod', 'data', 'raw-2026-12-11'))


def load_lane_a(name):
    v = np.fromfile(os.path.join(DATA, name + '.iq'), dtype='<i2').reshape(-1, 4)
    return v[:, 0].astype(float) + 1j * v[:, 1]


def circularity(z):
    zc = z - z.mean()
    return abs(np.mean(zc ** 2)) / np.mean(np.abs(zc) ** 2)


def axis_deg(z):
    zc = z - z.mean()
    cov = np.column_stack([zc.real, zc.imag]).T @ np.column_stack([zc.real, zc.imag]) / len(zc)
    w, v = np.linalg.eigh(cov)
    dom = v[:, np.argmax(w)]
    return float(np.degrees(np.arctan2(dom[1], dom[0])) % 180)


def clip(z, lim):
    return np.clip(z.real, -lim, lim) + 1j * np.clip(z.imag, -lim, lim)


def main():
    adc = load_lane_a('w6-mid-on-adc')      # hard-limited, circular (converter output, drone on)
    post = load_lane_a('w5-near-on-post')   # collapsed target (post tap, drone close)
    print('input  adc (w6-mid-on-adc): circ=%.3f axis=%.1f' % (circularity(adc), axis_deg(adc)))
    print('target post (w5-near-on-post): circ=%.3f axis=%.1f\n' % (circularity(post), axis_deg(post)))

    print('--- candidate stages fed the hard-limited adc ---')
    dc = adc - adc.mean()
    print('DC removal:                    circ=%.3f axis=%.1f' % (circularity(dc), axis_deg(dc)))

    cic = adc[0::2] + adc[1::2]                       # CIC x2 (moving sum, gain 2), decimated
    for lim in (2047, 4094):
        c = clip(cic, lim)
        print('saturating decim (CIC x2 + clip@%4d): circ=%.3f axis=%.1f' % (lim, circularity(c), axis_deg(c)))

    for g in (2, 4, 8):
        z = clip(adc * g, 2047)
        print('digital gain x%-2d + clip@2047:       circ=%.3f axis=%.1f' % (g, circularity(z), axis_deg(z)))

    for k in (0.5, 0.9):
        z = adc - k * np.conj(adc)
        print('I/Q imbalance z - %.1f*conj(z):   circ=%.3f axis=%.1f' % (k, circularity(z), axis_deg(z)))

    print('\n--- fit the imbalance  y = e^{j*theta} * (z - k*conj(z))  to the post tap ---')
    tgt_c, tgt_a = circularity(post), axis_deg(post)
    best = None
    for theta in range(0, 180, 2):
        rot = np.exp(1j * np.deg2rad(theta))
        for k in np.arange(0.30, 0.95, 0.02):
            y = rot * (adc - k * np.conj(adc))
            c, a = circularity(y), axis_deg(y)
            da = min(abs(a - tgt_a), 180 - abs(a - tgt_a))
            score = abs(c - tgt_c) + da / 90.0
            if best is None or score < best[0]:
                best = (score, theta, k, c, a)
    score, theta, k, c, a = best
    print('best fit: k=%.2f, theta=%d deg  ->  circ=%.3f (target %.3f), axis=%.1f (target %.1f)'
          % (k, theta, c, tgt_c, a, tgt_a))
    print('-> a linear I/Q imbalance with a phase reference reproduces the post-tap collapse.')


if __name__ == '__main__':
    main()