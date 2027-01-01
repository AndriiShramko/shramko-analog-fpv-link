# SPDX-License-Identifier: AGPL-3.0-or-later
"""Synthetic I/Q only. Run directly with Python or under pytest."""
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import numpy as np

if __name__ != "__main__" and importlib.util.find_spec("scipy") is None:
    raise unittest.SkipTest("external conversion tests require SciPy")

TOOL = Path(__file__).resolve().parents[1] / "demod/data/external/convert.py"
SPEC = importlib.util.spec_from_file_location("external_convert", TOOL)
convert = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(convert)


class Conversion(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "synthetic.sigmf-data"
        self.source.write_bytes(bytes([1, 2, 3, 4]))
        self.target = Path(folder.name) / "test.iq"
        self.sidecar = self.target.with_suffix(".json")
        self.meta = self.source.with_suffix(".sigmf-meta")
        self.common = [str(self.source), str(self.target), "--source", "https://example.org/synthetic",
                       "--standard", "NTSC", "--channel-hz", "5840000000"]
        self.raw = ["--format", "cs8", "--rate-hz", "15360000", "--center-hz", "5840000000"]
        self.licence = ["--licence", "CC0-1.0"]
        self.args = self.common + self.raw + self.licence

    def run_ok(self, *extra):
        convert.main([*self.args, *extra])
        result = self.target.read_bytes()
        info = json.loads(self.sidecar.read_text(encoding="utf-8"))
        self.assertEqual(info["input"]["sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(info["output"]["sha256"], hashlib.sha256(result).hexdigest())
        self.assertEqual(info["output"]["layout"], "single")
        self.assertEqual(info["output"]["rate_hz"], 15_360_000)
        self.assertEqual(info["output"]["samples"] * 4, len(result))
        values = np.frombuffer(result, "<i2").astype(float)
        self.assertEqual(np.max(np.abs(values)), 2048)
        self.target.unlink()
        self.sidecar.unlink()
        return values[::2] + 1j * values[1::2], info

    def refused(self, *extra):
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as caught:
            convert.main([*self.args, *extra])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("error:", err.getvalue())
        self.assertFalse(self.target.exists())
        self.assertFalse(self.sidecar.exists())

    def test_layout_scale_metadata_and_selection(self):
        for fmt, dtype in (("cs8", "i1"), ("cs16", "<i2"), ("cf32", "<f4"), ("cfile", "<f4")):
            with self.subTest(fmt=fmt):
                np.array([99, 99, -8, 4, 2, -1, 55, 55], dtype=dtype).tofile(self.source)
                z, m = self.run_ok("--format", fmt, "--start", "1", "--count", "2",
                                   "--sdr", "test", "--camera", "pattern", "--standard", "PAL")
                np.testing.assert_array_equal(z, [-2048 + 1024j, 512 - 256j])
                self.assertEqual(m["scale"], 256)
                self.assertEqual(m["source"], "https://example.org/synthetic")
                self.assertEqual(m["licence"], "CC0-1.0")
                self.assertEqual((m["sdr"], m["camera"], m["transmitter"]), ("test", "pattern", None))
                self.assertEqual((m["standard"], m["channel_hz"]), ("PAL", 5840000000))
                self.assertEqual((m["input"]["start"], m["input"]["samples"]), (1, 2))

    def test_shift_both_signs_and_rate(self):
        for rate, up, down in ((20_000_000, 96, 125), (10_000_000, 192, 125)):
            for offset in (-1_000_000, 1_000_000):
                with self.subTest(rate=rate, offset=offset):
                    t = np.arange(10_001) / rate
                    tone = np.exp(2j * np.pi * t * offset)
                    tone.astype("<c8").tofile(self.source)
                    args = ("--format", "cf32", "--rate-hz", str(rate),
                            "--center-hz", str(5840000000 - offset))
                    dc, meta = self.run_ok(*args)
                    self.assertEqual((meta["up"], meta["down"], meta["mix_hz"]), (up, down, -offset))
                    self.assertEqual(dc.size, (len(t) * up + down - 1) // down)
                    np.testing.assert_allclose(dc[64:-64], dc[64:-64].real.mean(), atol=3)
                    # A second tone must keep its signed frequency at the new rate.
                    (tone * np.exp(-2j * np.pi * t * 500_000)).astype("<c8").tofile(self.source)
                    z, _ = self.run_ok(*args)
                    phase = np.angle(np.vdot(z[64:-65], z[65:-64]))
                    self.assertAlmostEqual(phase * 15_360_000 / (2 * np.pi), -500_000, delta=2)

    def test_sigmf(self):
        self.args = self.common + ["--format", "sigmf"] + self.licence
        capture = {"core:sample_start": 0, "core:frequency": 5840000000}
        info = {"core:sample_rate": 15360000.0}
        for fmt, dtype in (("ci8", "i1"), ("ci16_le", "<i2"), ("ci16_be", ">i2"),
                           ("cf32_le", "<f4"), ("cf32_be", ">f4")):
            info["core:datatype"] = fmt
            self.meta.write_text(json.dumps({"global": info, "captures": [capture]}))
            np.array([-2, 1, 1, -2], dtype=dtype).tofile(self.source)
            z, m = self.run_ok()
            np.testing.assert_array_equal(z, [-2048 + 1024j, 1024 - 2048j])
            self.assertEqual(m["input"]["metadata_sha256"], hashlib.sha256(self.meta.read_bytes()).hexdigest())
        self.refused("--rate-hz", "15360000")
        for bad in ([], {}, {"global": info, "captures": [capture, capture]},
                    {"global": dict(info, **{"core:num_channels": 2}), "captures": [capture]},
                    {"global": dict(info, **{"core:datatype": "ru8"}), "captures": [capture]},
                    {"global": info, "captures": [{"core:sample_start": 0}]},
                    {"global": info, "captures": [dict(capture, **{"core:header_bytes": 4})]}):
            self.meta.write_text(json.dumps(bad))
            self.refused()
        self.meta.write_text("{")
        self.refused()
        self.meta.unlink()
        self.refused()

    def test_required_licence(self):
        self.args = self.common + self.raw
        self.refused()
        for value in (" ", "Unknown", "pending", "N/A", "NOASSERTION"):
            self.refused("--licence", value)

    def test_bad_arguments_and_data(self):
        for option, value in (("--format", "u8"), ("--source", "local"), ("--rate-hz", "0"),
                              ("--rate-hz", "19999999"), ("--start", "-1"), ("--count", "0"),
                              ("--count", "3"), ("--channel-hz", "5847680000")):
            with self.subTest(option=option, value=value):
                self.refused(option, value)
        for data in (b"", b"\x01", bytes(6)):
            self.source.write_bytes(data)
            self.refused()
        for value in (np.nan, np.inf, -np.inf):
            np.array([1, value], dtype="<f4").tofile(self.source)
            self.refused("--format", "cf32")
        self.source.unlink()
        self.refused()

    def test_reject_alias_before_downsampling(self):
        t = np.arange(20000) / 20_000_000
        z = np.exp(2j * np.pi * t * 9_500_000) + 1
        z.astype("<c8").tofile(self.source)
        result, _ = self.run_ok("--format", "cf32", "--rate-hz", "20000000")
        interior = result[64:-64]
        self.assertLess(interior.std() / abs(interior.mean()), 0.005)

    def test_limits_and_missing_rate(self):
        with patch.object(convert, "MAX_SAMPLES", 2):
            self.refused("--rate-hz", "10000000")
            self.source.write_bytes(bytes([1, 2]) * 3)
            self.refused()
        self.args = self.common + ["--format", "cs8"] + self.licence
        self.refused()
        self.refused("--rate-hz", "10000000")

    def test_conversion_and_write_failures(self):
        with patch("scipy.signal.resample_poly", side_effect=ValueError("filter failure")):
            self.refused()
        with patch.object(convert.json, "dump", side_effect=OSError("write failure")):
            self.refused()
        self.sidecar.write_bytes(b"keep")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            convert.main(self.args)
        self.assertEqual(self.sidecar.read_bytes(), b"keep")
        self.assertFalse(self.target.exists())
        self.sidecar.unlink()
        self.target.write_bytes(b"keep")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            convert.main(self.args)
        self.assertEqual(self.target.read_bytes(), b"keep")
        self.assertFalse(self.sidecar.exists())


if __name__ == "__main__":
    unittest.main()
