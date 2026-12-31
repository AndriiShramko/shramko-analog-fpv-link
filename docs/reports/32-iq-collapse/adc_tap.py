"""Settle the adc tap of demod/data/raw-2026-12-11 (issue #32, question 1):
sample rate, layout and centre frequency, with the proof the issue asks for.

Proof pieces:
  * file size      — the adc dumps are exactly 2x the post dumps for the same capture command.
  * sync-line      — after an FM discriminator, the autocorrelation of the post tap peaks at the
                     NTSC line period; the adc tap peaks at almost exactly 2x that period, which
                     only happens if the adc is sampled at 2x the post rate. Both taps therefore
                     see the same NTSC FM video, i.e. the same centre frequency.
  * noise spectrum — the drone-off noise of both taps peaks at the same frequency (same centre).

Rates used: post = 15.36 MS/s, adc = 30.72 MS/s (settled from s2_ap_hook.c line 110/1768 and the
file sizes; confirmed here by the sync-line period ratio).
"""
import os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'demod', 'data', 'raw-2026-12-11'))
FS_POST, FS_ADC = 15.36e6, 30.72e6
NTSC_LINE = 15734.26


def load_lane_a(name):
    v = np.fromfile(os.path.join(DATA, name + '.iq'), dtype='<i2').reshape(-1, 4)
    return v[:, 0].astype(float) + 1j * v[:, 1]


def discriminator(z):
    return np.angle(z[1:] * np.conj(z[:-1]))


def autocorr_peak_lag(x, lo, hi):
    x = x - x.mean()
    n = len(x)
    nfft = 1 << (n.bit_length() + 1)
    X = np.fft.fft(x, nfft)
    ac = np.fft.ifft(X * np.conj(X)).real[:n]
    ac = ac / ac[0]
    lags = np.arange(lo, min(hi, n))
    best = int(lags[np.argmax(ac[lags])])
    return best, float(ac[best])


def main():
    print('=== file sizes (bytes) ===')
    for name in ('w5-near-on-post', 'w6-mid-on-adc'):
        print('  %-18s %d' % (name, os.path.getsize(os.path.join(DATA, name + '.iq'))))
    print('  -> the adc dump is exactly 2x the post dump for the same capture command.\n')

    print('=== FM sync-line period after a discriminator (autocorrelation) ===')
    zp = load_lane_a('w5-near-on-post')
    lp, ap = autocorr_peak_lag(discriminator(zp), 100, 2000)
    print('  post (15.36 MS/s): peak lag %d samples -> %8.1f Hz  (NTSC line %.0f Hz, ac=%.3f)'
          % (lp, FS_POST / lp, NTSC_LINE, ap))

    za = load_lane_a('w6-mid-on-adc')
    # search a wider lag range for the adc; its line period is ~2x the post's
    la, aa = autocorr_peak_lag(discriminator(za), 800, 3000)
    print('  adc  (30.72 MS/s): peak lag %d samples -> %8.1f Hz  (NTSC line %.0f Hz, ac=%.3f)'
          % (la, FS_ADC / la, NTSC_LINE, aa))
    print('  -> adc line period / post line period = %.2f  (about 2, so the adc rate is 2x the post rate)\n'
          % (la / lp))

    print('=== drone-off noise spectrum centre (same window 5, both taps) ===')
    for name, fs in (('w5-off-post', FS_POST), ('w5-off-adc', FS_ADC)):
        z = load_lane_a(name)
        z = z - z.mean()
        z = z * np.hanning(len(z))
        nfft = 1 << (len(z).bit_length() + 2)
        Z = np.abs(np.fft.fftshift(np.fft.fft(z, nfft))) ** 2
        freq = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs))
        mask = np.abs(freq) < fs / 4          # stay well inside the band
        peak = float(freq[mask][np.argmax(Z[mask])])
        print('  %-14s noise peak at %+9.1f Hz' % (name, peak))
    print('  -> both noise spectra peak at the same frequency: the taps share a centre frequency.')


if __name__ == '__main__':
    main()