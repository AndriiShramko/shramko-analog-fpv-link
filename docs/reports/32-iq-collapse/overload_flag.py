"""The cheap per-1ms integer overload flag for issue #32 (question 3).

The flag watches the converter (the adc tap), not a later stage: the post tap hides the clipping
(the post-filter scales the signal down and collapses it), while the adc tap shows it plainly.

Flag: over a 1ms window, count adc steps with |I| >= 2047 or |Q| >= 2047; raise the flag when the
count reaches 25% of the window. Integer compares and one accumulator only.

This script runs the count over every 1ms window of all eight dumps and shows the separation.
"""
import os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'demod', 'data', 'raw-2026-12-11'))

# adc files run at 30.72 MS/s (30720 steps/ms); post files at 15.36 MS/s (15360 steps/ms).
FILES = [('w6-mid-on-adc', 30720, 'on'), ('w6-off-adc', 30720, 'off'), ('w5-off-adc', 30720, 'off'),
         ('w5-near-on-post', 15360, 'on'), ('w7-near-on-post', 15360, 'on'),
         ('w5-off-post', 15360, 'off'), ('w7-off-post', 15360, 'off'), ('w5-off-post-bw5', 15360, 'off')]
FS = 2047
THRESHOLD_PCT = 25


def load_lane_a(name):
    v = np.fromfile(os.path.join(DATA, name + '.iq'), dtype='<i2').reshape(-1, 4)
    return v[:, 0], v[:, 1]


def main():
    print('overload flag: count steps with |I|>=%d or |Q|>=%d per 1ms, flag at >=%d%%\n'
          % (FS, FS, THRESHOLD_PCT))
    print('%-18s %5s %s' % ('file', 'drone', 'per-1ms clipped % (flag?)'))
    for name, rate, drone in FILES:
        i, q = load_lane_a(name)
        clipped = (np.abs(i) >= FS) | (np.abs(q) >= FS)
        nwin = len(i) // rate
        pcts = [100.0 * clipped[w * rate:(w + 1) * rate].sum() / rate for w in range(nwin)]
        flags = ['ON ' if p >= THRESHOLD_PCT else 'off' for p in pcts]
        print('%-18s %5s  %s' % (name, drone,
              '  '.join('%5.1f%% %s' % (p, f) for p, f in zip(pcts, flags))))
    print('\nThe converter (adc) files separate cleanly: 100% clipped with the drone on, 0% with it')
    print('off. The post files never reach the rails — which is why the flag must watch the')
    print('converter, not the post tap.')


if __name__ == '__main__':
    main()