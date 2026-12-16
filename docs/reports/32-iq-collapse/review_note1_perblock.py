"""Review note 1 (maintainer, 11 Dec): the static I/Q-imbalance fit does not single out a stage.

This script engages that note with the dumps already in the repo (no new capture needed):

  1. confirms the degeneracy the maintainer found: a static ``z - k*conj(z)`` fit lands near
     circularity 0.78 / axis ~42 deg for *any* circular input, including Gaussian noise and the
     drone-off post tap, so the fit alone identifies nothing;
  2. measures the per-1024-step-block circularity and axis of the collapsed post tap. A fixed linear
     imbalance z-k*conj(z) has ONE circularity for the whole signal, but the real post tap's
     per-block circularity is median 0.97 with a wide spread (0.53-0.98) along a stable ~42.6 deg
     axis. So the collapse depth is block-varying, not a fixed linear imbalance - the structural fact
     behind the maintainer's "the stage is not identified yet";
  3. states what a same-moment post/adc pair (section 4 capture 1) would have to explain: the
     block-varying collapse depth tied to the hard-limited adc input.

Run:  python -X utf8 docs/reports/32-iq-collapse/review_note1_perblock.py
"""
import os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'demod', 'data', 'raw-2026-12-11'))
BLOCK = 1024


def load_lane_a(name):
    v = np.fromfile(os.path.join(DATA, name + '.iq'), dtype='<i2').reshape(-1, 4)
    return v[:, 0].astype(float) + 1j * v[:, 1]


def circularity(z):
    zc = z - z.mean()
    return abs(np.mean(zc ** 2)) / np.mean(np.abs(zc) ** 2)


def axis_deg(z):
    zc = z - z.mean()
    m = np.column_stack([zc.real, zc.imag]).T   # (2, N)
    w, v = np.linalg.eigh(m @ m.T / len(zc))    # (2, 2) covariance
    dom = v[:, np.argmax(w)]
    return float(np.degrees(np.arctan2(dom[1], dom[0])) % 180)


def fit_static(adc):
    """Best static y = e^{j*theta} (z - k*conj(z)) to circularity 0.778 / axis 41.8 (the post tap)."""
    tgt_c, tgt_a = 0.778, 41.8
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
    return best[1], best[2], best[3], best[4]


def per_block(z):
    n = (len(z) // BLOCK) * BLOCK
    circ, ax = [], []
    for i in range(0, n, BLOCK):
        b = z[i:i + BLOCK]
        circ.append(circularity(b))
        ax.append(axis_deg(b))
    return np.array(circ), np.array(ax)


def main():
    post = load_lane_a('w5-near-on-post')     # collapsed target (drone near, stock gain)
    offpost = load_lane_a('w5-off-post')      # drone off, same window
    adc = load_lane_a('w6-mid-on-adc')        # hard-limited, circular (drone on)

    print('=== 1. the static fit is degenerate (confirms the review) ===')
    rng = np.random.default_rng(0)
    noise = rng.normal(size=len(post)) + 1j * rng.normal(size=len(post))
    for label, sig in [('Gaussian noise', noise), ('drone-off w5-off-post', offpost),
                       ('hard-limited adc w6-mid-on', adc)]:
        th, k, c, a = fit_static(sig)
        print('  fit on %-26s -> k=%.2f theta=%3d  circ=%.3f axis=%.1f' % (label, k, th, c, a))
    print('  -> every circular input lands near circ 0.78 / axis ~42, so the static fit alone')
    print('     identifies no stage (the maintainer\'s point).')

    print('\n=== 2. the post tap block by block (the structural fact) ===')
    circ, ax = per_block(post)
    hi = circ >= 0.9
    print('  overall circularity       : %.3f' % circularity(post))
    print('  per-block circularity     : median %.3f  range %.3f-%.3f  (n=%d blocks)'
          % (np.median(circ), circ.min(), circ.max(), len(circ)))
    print('  per-block axis, circ>=0.9 : median %.1f  range %.1f-%.1f  spread %.1f  (n=%d)'
          % (np.median(ax[hi]), ax[hi].min(), ax[hi].max(), ax[hi].max() - ax[hi].min(), hi.sum()))
    print('  -> the static fit gives ONE uniform per-block circularity (0.78); the real post tap is')
    print('     median %.2f with a wide spread (%.2f-%.2f). A fixed linear imbalance z-k*conj(z) has'
          % (np.median(circ), circ.min(), circ.max()))
    print('     one circularity for the whole signal, so it reproduces neither the %.2f median nor the'
          % np.median(circ))
    print('     spread. The collapse is along a consistent axis (%.1f deg, spread %.1f on the'
          % (np.median(ax[hi]), ax[hi].max() - ax[hi].min()))
    print('     well-collapsed blocks) but with a block-VARYING depth - so the damage is not a static')
    print('     I/Q imbalance (the maintainer\'s point), it is a stage whose collapse depth follows the')
    print('     instantaneous signal, which a same-moment capture has to pin down.')

    print('\n=== 3. what a same-moment capture must explain ===')
    print('  a static I/Q imbalance gives a uniform per-block circularity; the real post tap does not')
    print('  (median %.2f, spread %.2f-%.2f, along a stable %.1f deg axis). Section-4 capture 1'
          % (np.median(circ), circ.min(), circ.max(), np.median(ax[hi])))
    print('  (post/adc pair, drone on, same instant) is what would tie the block-varying collapse depth')
    print('  to the hard-limited adc input and settle which stage makes it.')


if __name__ == '__main__':
    main()