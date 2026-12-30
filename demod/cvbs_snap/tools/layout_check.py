# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check which pairing of the 4 int16 columns of a pair-mode (mask 0x0c) ring dump gives proper complex signals.

For each candidate pairing, per lane: rho = |mean(z^2)| / mean(|z|^2) after DC removal (0 = proper, 1 = real-valued),
spectral asymmetry (power above 0 Hz vs below), and the FM discriminator noise (median |d - smooth(d)|).
Usage: python -P layout_check.py file.iq [file.iq ...]
"""
import sys
import numpy as np

PAIRINGS = {
    "cur [0+j1],[2+j3]": ((0, 1), (2, 3)),
    "alt [0+j2],[1+j3]": ((0, 2), (1, 3)),
    "alt [0+j3],[1+j2]": ((0, 3), (1, 2)),
}

MIN_STEPS = 1 << 16  # 65536


def lane(x, a, b):
    z = x[:, a].astype(np.float64) + 1j * x[:, b].astype(np.float64)
    return z - z.mean()


def stats(z):
    rho = abs(np.mean(z * z)) / np.mean(np.abs(z) ** 2)
    n = 1 << 16
    seg = z[: (len(z) // n) * n].reshape(-1, n)
    P = np.mean(np.abs(np.fft.fft(seg * np.hanning(n), axis=1)) ** 2, axis=0)
    P = np.fft.fftshift(P)
    pos = P[n // 2 + 1:].sum()
    neg = P[: n // 2].sum()
    asym_db = 10 * np.log10(pos / neg)
    d = np.angle(z[1:] * np.conj(z[:-1]))
    k = np.ones(9) / 9
    sm = np.convolve(d, k, mode="same")
    hf = np.median(np.abs(d - sm))
    clicks = np.mean(np.abs(d) > 2.5) * 1000
    return rho, asym_db, hf, clicks


def main():
    if len(sys.argv) < 2:
        print("usage: python -P layout_check.py file.iq [file.iq ...]", file=sys.stderr)
        return 2
    code = 0
    for f in sys.argv[1:]:
        try:
            raw = np.fromfile(f, dtype="<i2")
        except OSError as exc:
            print("%s: cannot read file: %s" % (f, exc.strerror or str(exc)), file=sys.stderr)
            code = 1
            continue
        x = raw[: (len(raw) // 4) * 4].reshape(-1, 4)
        # skip the foreign DMA window [0x28000, 0xA0000) bytes = steps [0x5000, 0x14000)
        keep = np.ones(len(x), bool)
        keep[0x5000:0x14000] = False
        x = x[keep]
        live = np.abs(x).sum(axis=1) > 0
        x = x[live]
        if len(x) < MIN_STEPS:
            print("%s: recording too short: %d usable steps, need at least %d" % (f, len(x), MIN_STEPS), file=sys.stderr)
            code = 1
            continue
        print("==", f, "steps", len(x))
        C = np.corrcoef(x.T.astype(np.float64))
        print("   column corr:\n", np.array2string(C, precision=2))
        for name, (la, lb) in PAIRINGS.items():
            out = []
            for (a, b) in (la, lb):
                if x[:, a].std() < 1 or x[:, b].std() < 1:
                    out.append("empty")
                    continue
                r, s, h, c = stats(lane(x, a, b))
                out.append("rho=%.3f asym=%+.1fdB hf=%.3f clk=%.1f" % (r, s, h, c))
            print("  ", name, " | ".join(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
