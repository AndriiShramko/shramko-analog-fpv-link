# -*- coding: utf-8 -*-
"""Regression tests for docs/reports/h2-overload-fidelity/h2_metrics.py.

Offline, synthetic and deterministic: balanced four-phase proper sources are
built in this file with a construction independent of the helper's own, and the
expected values are derived independently here:

  * proper source, single-tap model y = x + k*conj(x):
        r = E[y^2] / E[|y|^2] = 2k / (1 + |k|^2),  residual = 1 - |r|^2
  * improper source, no image: r = E[x^2] / E[|x|^2] != 0 while k = 0
  * widely-linear inverse NMSE with r used as the forward coefficient:
        (1 + r^2) |k - r|^2 / (1 - r^2)^2   (test-local reference only)

No recording is read and no radio measurement is claimed.

The negative controls are written to FAIL if the conjugate projection is ever
misrepresented as the forward image coefficient (the defect H2-D1 corrects):
at k = 0.724 the projection must stay 0.9500, not 0.724, and plugging it into
the inverse must keep a large NMSE.
"""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parent.parent
H2_METRICS_PY = REPO / "docs" / "reports" / "h2-overload-fidelity" / "h2_metrics.py"

spec = importlib.util.spec_from_file_location("h2_metrics", H2_METRICS_PY)
h2_metrics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h2_metrics)


# ---------------------------------------------------------------- fixtures

def balanced_four_phase_source(n=4096, amplitude=1000.0):
    """Balanced four-phase proper source: equal counts of +A, +jA, -A, -jA.

    Permuted by stride 3 (coprime with n), deliberately a different stride than
    the helper's own fixture (7), so a defect in the helper's fixture cannot
    hide one in the estimator. mean(x) = 0 and mean(x^2) = 0 exactly, so the
    expectations below hold to machine precision without an RNG.
    """
    assert n % 4 == 0 and np.gcd(3, n) == 1
    base = amplitude * np.array([1.0, 1.0j, -1.0, -1.0j])
    idx = (np.arange(n) * 3) % n
    return np.tile(base, n // 4)[idx]


def proper_image(x, k):
    """Single-tap widely-linear model y = x + k*conj(x)."""
    return x + complex(k) * np.conj(x)


def expected_projection(k):
    """Closed form of E[y^2]/E[|y|^2] for a proper source: 2k/(1+|k|^2)."""
    k = complex(k)
    return 2.0 * k / (1.0 + abs(k) ** 2)


def phase_error(actual_rad, expected_rad):
    """Wrapped difference of two angles in radians."""
    return float(abs(np.angle(np.exp(1j * (float(actual_rad) - float(expected_rad))))))


def strict_json_loads(text):
    """json.loads that rejects NaN/Infinity, proving strict JSON output."""
    def _reject(constant):
        raise AssertionError("non-strict JSON constant in output: %s" % constant)
    return json.loads(text, parse_constant=_reject)


def write_iq(path, z):
    """Write a synthetic 8-byte [Ia,Qa,Ib,Qb] int16-LE dump (lane a = z)."""
    v = np.zeros(4 * z.size, dtype="<i2")
    v[0::4] = np.clip(np.round(z.real), -32768, 32767)
    v[1::4] = np.clip(np.round(z.imag), -32768, 32767)
    v[2::4] = 11          # lane b: invalid under mask 0x04, ignored by the helper
    v[3::4] = 22
    v.tofile(str(path))


# ------------------------------------------------- required regression cases

@pytest.mark.parametrize("k", [
    0.0, 0.3, 0.724, 0.05, 0.99, 0.999,
    0.6j, -0.5, 0.6 * np.exp(1j * np.pi / 4), 0.25 * np.exp(-1j * np.pi / 3),
], ids=["zero", "real0.3", "real0.724", "weak0.05", "nearunit0.99",
        "nearunit0.999", "imag0.6", "negreal0.5", "complex45", "complex-60"])
def test_projection_matches_proper_model_closed_form(k):
    """|r|, arg r and 1-|r|^2 equal the independently derived expectation."""
    x = balanced_four_phase_source()
    out = h2_metrics.fit_conjugate_projection(proper_image(x, k))
    r_expected = expected_projection(k)
    assert out["projection_abs"] == pytest.approx(abs(r_expected), abs=1e-9)
    assert phase_error(out["projection_arg_rad"], np.angle(r_expected)) < 1e-9
    assert out["projection_residual_fraction"] == pytest.approx(
        1 - abs(r_expected) ** 2, abs=1e-9)


def test_known_expected_literals():
    """Independently precomputed magnitudes (2|k|/(1+|k|^2)) as literals."""
    x = balanced_four_phase_source()
    cases = {
        0.3: 0.5504587155963302,      # 0.6 / 1.09
        0.724: 0.9500215198244822,    # 1.448 / 1.524176
        0.05: 0.09975062344139651,    # 0.1 / 1.0025
        0.99: 0.9999494975001263,     # 1.98 / 1.9801
    }
    for k, rho_expected in cases.items():
        out = h2_metrics.fit_conjugate_projection(proper_image(x, k))
        assert out["projection_abs"] == pytest.approx(rho_expected, abs=1e-12)


def test_zero_forward_coefficient():
    """k = 0: the projection vanishes and nothing is explained (residual 1)."""
    x = balanced_four_phase_source()
    out = h2_metrics.fit_conjugate_projection(proper_image(x, 0.0))
    assert out["projection_abs"] < 1e-12
    assert out["projection_residual_fraction"] == pytest.approx(1.0, abs=1e-12)


def test_phase_sign_independent_of_magnitude():
    """Phase sign follows arg(k) whether |r| is 0.8824 or 0.5505."""
    x = balanced_four_phase_source()
    plus = h2_metrics.fit_conjugate_projection(proper_image(x, 0.6j))
    minus = h2_metrics.fit_conjugate_projection(proper_image(x, -0.6j))
    other = h2_metrics.fit_conjugate_projection(proper_image(x, 0.3j))
    assert plus["projection_abs"] == pytest.approx(0.88235294117647067, abs=1e-12)
    assert other["projection_abs"] == pytest.approx(0.5504587155963302, abs=1e-12)
    assert phase_error(plus["projection_arg_rad"], +np.pi / 2) < 1e-9
    assert phase_error(other["projection_arg_rad"], +np.pi / 2) < 1e-9   # same sign
    assert phase_error(minus["projection_arg_rad"], -np.pi / 2) < 1e-9   # opposite sign
    neg = h2_metrics.fit_conjugate_projection(proper_image(x, -0.5))
    assert neg["projection_abs"] == pytest.approx(0.8, abs=1e-12)
    assert phase_error(neg["projection_arg_rad"], np.pi) < 1e-9


def test_circularity_is_not_the_forward_coefficient_at_0_724():
    """Mutation control 1: |r| = 0.9500, never the 0.724 forward coefficient.

    If a change made fit_conjugate_projection return a model-derived forward
    coefficient, this assertion fails.
    """
    k = 0.724
    x = balanced_four_phase_source()
    out = h2_metrics.fit_conjugate_projection(proper_image(x, k))
    assert out["projection_abs"] == pytest.approx(0.9500215198244822, abs=1e-12)
    assert abs(out["projection_abs"] - k) > 0.2        # 0.226 away from |k|


def test_known_normalized_projection_residual():
    """residual = 1 - |r|^2 = 0.09745911187038092 at k = 0.724."""
    x = balanced_four_phase_source()
    out = h2_metrics.fit_conjugate_projection(proper_image(x, 0.724))
    assert out["projection_residual_fraction"] == pytest.approx(
        0.09745911187038092, abs=1e-12)
    assert out["projection_residual_fraction"] == pytest.approx(
        1 - out["projection_abs"] ** 2, abs=1e-12)


def test_improper_source_with_zero_forward_image_coefficient():
    """Mutation control 2: an improper source with k = 0 still projects.

    x = u + jv with E[u^2] = 1, E[v^2] = 0.25, E[uv] = 0, so E[x^2] = 0.75 and
    E[|x|^2] = 1.25: the projection is 0.6 while the forward image coefficient
    is exactly 0. The two must not be conflated.
    """
    n = 4096
    u = np.tile([1.0, 1.0, -1.0, -1.0], n // 4)
    v = np.tile([0.5, -0.5, 0.5, -0.5], n // 4)
    x = u + 1j * v
    assert np.mean(x ** 2) == pytest.approx(0.75, abs=1e-12)      # fixture sanity
    assert np.mean(np.abs(x) ** 2) == pytest.approx(1.25, abs=1e-12)
    out = h2_metrics.fit_conjugate_projection(x)                 # forward k = 0
    assert out["projection_abs"] == pytest.approx(0.6, abs=1e-12)
    assert out["projection_abs"] > 0.5                           # NOT the forward k


def test_empty_singleton_and_constant_inputs():
    """Undefined vs zero-variance policy, exactly as documented."""
    undefined = {"projection_abs": None, "projection_arg_rad": None,
                 "projection_residual_fraction": None}
    assert h2_metrics.fit_conjugate_projection(np.array([], dtype=complex)) == undefined
    singleton = h2_metrics.fit_conjugate_projection(np.array([3 + 4j]))
    assert singleton == {"projection_abs": 0.0, "projection_arg_rad": 0.0,
                         "projection_residual_fraction": 0.0}
    constant = h2_metrics.fit_conjugate_projection(np.full(8, 2 + 2j))
    assert constant == {"projection_abs": 0.0, "projection_arg_rad": 0.0,
                        "projection_residual_fraction": 0.0}
    # rho keeps its historical values: 0.0 for empty and for zero variance
    assert h2_metrics.rho(np.array([], dtype=complex)) == 0.0
    assert h2_metrics.rho(np.full(8, 1 + 1j)) == 0.0
    # block_stats reports nulls when no block exists
    assert h2_metrics.block_stats(np.array([], dtype=complex), 64)["rho_median"] is None


def test_amplitude_bins_constant_modulus_tied_and_empty():
    """Constant modulus: percentile edges tie, nine deciles are empty."""
    z = balanced_four_phase_source()
    bins = h2_metrics.amplitude_bins(z)
    assert sum(b["count"] for b in bins) == z.size
    empty = [b for b in bins if b["count"] == 0]
    assert empty, "tied amplitude edges must produce empty deciles"
    for b in empty:
        assert b["projection_abs"] is None
        assert b["projection_residual_fraction"] is None
    assert bins[-1]["count"] == z.size
    assert bins[-1]["projection_abs"] is not None
    json.dumps(bins, allow_nan=False)


def test_amplitude_bins_two_level_amplitudes():
    """Tied two-level amplitudes: counts sum to n, empties stay null, JSON valid."""
    x = balanced_four_phase_source()
    mag = np.where(np.arange(x.size) % 2, 2000.0, 1000.0)
    z = (mag / 1000.0) * x
    bins = h2_metrics.amplitude_bins(z)
    assert sum(b["count"] for b in bins) == z.size
    assert any(b["count"] == 0 for b in bins)
    assert sum(1 for b in bins if b["count"] > 0) >= 2
    for b in bins:
        if b["count"] == 0:
            assert b["projection_abs"] is None
        else:
            assert b["projection_abs"] is not None and np.isfinite(b["projection_abs"])
    json.dumps(bins, allow_nan=False)


def test_empty_input_to_amplitude_bins():
    bins = h2_metrics.amplitude_bins(np.array([], dtype=complex))
    assert len(bins) == 10
    for b in bins:
        assert b["count"] == 0 and b["amp_lo"] is None and b["amp_hi"] is None
        assert b["projection_abs"] is None
    json.dumps(bins, allow_nan=False)


def test_nonfinite_input_policy_and_valid_json():
    """NaN/inf input: undefined statistics, null everywhere, strict JSON."""
    for bad in (np.array([1 + 1j, np.nan, 2 + 2j]),
                np.array([1 + 1j, np.inf, 2 + 2j])):
        out = h2_metrics.fit_conjugate_projection(bad)
        assert out == {"projection_abs": None, "projection_arg_rad": None,
                       "projection_residual_fraction": None}
        assert h2_metrics.rho(bad) is None

    # One NaN block out of 16: excluded from the aggregates, still strict JSON.
    z = np.ones(1024, dtype=complex)
    z[100] = np.nan
    bs = h2_metrics.block_stats(z, 64)
    assert bs["blocks"] == 15
    json.dumps(bs, allow_nan=False)

    # Deciles over non-finite input are undefined, with null edges.
    bins = h2_metrics.amplitude_bins(np.array([1 + 1j, np.nan, 2 + 2j, np.inf]))
    assert all(b["count"] == 0 and b["amp_lo"] is None for b in bins)
    json.dumps(bins, allow_nan=False)

    # Last-resort guarantee: any residual non-finite float becomes null.
    assert h2_metrics.json_safe(
        {"a": float("nan"), "b": [float("-inf"), 1, True, "x"]}
    ) == {"a": None, "b": [None, 1, True, "x"]}
    json.dumps(h2_metrics.json_safe(
        {"a": float("nan"), "b": float("inf")}), allow_nan=False)


def test_projection_values_match_independent_reference():
    """Original arithmetic vs corrected output: same numbers, renamed keys only."""
    x = balanced_four_phase_source()
    z = proper_image(x, 0.724)
    y = z - z.mean()
    r_ref = np.sum(y ** 2) / np.sum(np.abs(y) ** 2)                       # legacy formula
    resid_ref = np.mean(np.abs(y - r_ref * np.conj(y)) ** 2) / np.mean(np.abs(y) ** 2)
    out = h2_metrics.fit_conjugate_projection(z)
    assert out["projection_abs"] == pytest.approx(abs(r_ref), rel=1e-12, abs=1e-15)
    assert out["projection_arg_rad"] == pytest.approx(np.angle(r_ref), abs=1e-12)
    assert out["projection_residual_fraction"] == pytest.approx(resid_ref, rel=1e-9)


def test_schema_renames_and_no_legacy_keys(tmp_path):
    """The misleading keys and fit_k are gone; new keys are strict JSON."""
    z = balanced_four_phase_source() + 0.3 * np.conj(balanced_four_phase_source())
    path = tmp_path / "synthetic-test.iq"
    write_iq(path, z)
    d = h2_metrics.file_metrics(path)
    for legacy in ("k_whole_file", "k_per_1024", "k_amplitude_bins",
                   "fit_k_on_image", "abs_k", "arg_k_rad", "residual_fraction"):
        assert legacy not in d
    for new in ("conjugate_projection_whole_file", "conjugate_projection_per_1024",
                "conjugate_projection_amplitude_bins"):
        assert new in d
    assert not hasattr(h2_metrics, "fit_k")
    assert hasattr(h2_metrics, "fit_conjugate_projection")
    assert len(d["conjugate_projection_per_1024"]) == 4
    json.dumps(d, allow_nan=False)


def test_self_test_contains_mutation_control():
    st = h2_metrics.self_test()
    assert st["verdict"] == "PASS"
    checks = st["conjugate_projection_checks"]
    assert checks["projection_is_not_forward_coefficient"] is True
    assert checks["projection_matches_closed_form"] is True
    assert checks["projection_phase_sign_positive_imaginary"] is True
    assert st["conjugate_projection_on_image"]["projection_abs"] == pytest.approx(
        0.9500215198244822, abs=1e-9)


# ------------------------------------------------------- negative controls

def test_negative_control_projection_as_forward_coefficient_fails():
    """Mutation control 3: the projection must not behave like a forward k.

    Widely-linear inverse (z - c*conj(z))/(1-|c|^2) is exact for the TRUE k of
    y = x + k*conj(x). Substituting the projection |r| for k must leave a large
    NMSE (independently derived: (1+r^2)(k-r)^2/(1-r^2)^2 = 10.23266 here).
    If a change ever returned the model-derived forward coefficient under the
    projection key, nmse_projection would collapse towards 0 and this test
    would fail: that is the mutation this control catches.
    """
    k = 0.724
    x = balanced_four_phase_source()
    z = proper_image(x, k)
    r = h2_metrics.fit_conjugate_projection(z)["projection_abs"]

    def wl_inverse(sig, c):
        # test-local reference for the proper-source single-tap model only;
        # this is not a library function and is not offered as a general inverse
        return (sig - c * np.conj(sig)) / (1 - abs(c) ** 2)

    def nmse(estimate):
        return float(np.mean(np.abs(estimate - x) ** 2) / np.mean(np.abs(x) ** 2))

    rho = 2 * k / (1 + k * k)                       # = projection for real k
    analytic = (1 + rho ** 2) * (k - rho) ** 2 / (1 - rho ** 2) ** 2
    nmse_projection = nmse(wl_inverse(z, r))
    nmse_true = nmse(wl_inverse(z, k))

    assert nmse_projection == pytest.approx(analytic, rel=1e-9)
    assert nmse_projection == pytest.approx(10.23266, abs=1e-4)   # senior reference
    assert nmse_projection > 1.0                                   # misrepresentation fails
    assert nmse_true < 1e-20                                       # true k inverts exactly


# ------------------------------------------------------------- CLI behaviour

def test_cli_self_test_passes_end_to_end():
    proc = subprocess.run(
        [sys.executable, "-I", "-B", str(H2_METRICS_PY), "--self-test"],
        capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr
    payload = strict_json_loads(proc.stdout)
    assert payload["verdict"] == "PASS"
    assert payload["self_test"]["conjugate_projection_on_image"]["projection_abs"] == \
        pytest.approx(0.9500215198244822, abs=1e-9)


def test_cli_self_test_forced_failure_exits_nonzero():
    """Negative control: a failing --self-test must exit non-zero (CLI contract).

    The tolerance is forced to -1.0 so every identity check fails; main() is the
    same code path sys.exit(main()) runs under __main__.
    """
    code = (
        "import importlib.util, sys;"
        "spec = importlib.util.spec_from_file_location('h2_metrics', %r);"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m);"
        "m.SELF_TEST_RHO_IDENTITY_TOL = -1.0;"
        "sys.exit(m.main(['--self-test']))" % str(H2_METRICS_PY)
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code],
        capture_output=True, text=True, timeout=300)
    assert proc.returncode != 0, "a failing self-test must not exit 0"
    payload = strict_json_loads(proc.stdout)
    assert payload["verdict"] == "FAIL"
    assert payload["self_test"]["conjugate_projection_checks"]["wl_image_rho_identity"] is False


# ------------------------------------------- issue #341: input/output validation

def run_h2_cli(args):
    """Run the helper as a CLI exactly as a user would; capture exit/stdout/stderr."""
    return subprocess.run(
        [sys.executable, "-I", "-B", str(H2_METRICS_PY)] + args,
        capture_output=True, text=True, timeout=300)


def test_cli_empty_recording_names_file_and_size(tmp_path):
    """Empty recording: one stderr line with name and size, empty stdout, exit 1.

    A good recording sits in the same folder to prove the check runs before
    any measuring work: no output file may appear and stdout stays empty.
    """
    write_iq(tmp_path / "alpha-good.iq", balanced_four_phase_source())
    (tmp_path / "beta-empty.iq").write_bytes(b"")
    out = tmp_path / "out.json"
    proc = run_h2_cli(["--data-dir", str(tmp_path), "--output", str(out)])
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert "Traceback" not in proc.stderr
    lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
    assert len(lines) == 1, "exactly one stderr line expected, got: %r" % proc.stderr
    assert re.search(r"\bbeta-empty\.iq\b", lines[0])
    assert re.search(r"\b0\b", lines[0])
    assert not out.exists(), "no result may be written when a recording is bad"


def test_cli_three_byte_recording_names_file_and_size(tmp_path):
    """Recording cut mid-sample (3 bytes): name and size on stderr, exit 1."""
    (tmp_path / "gamma-cut.iq").write_bytes(b"\x01\x02\x03")
    proc = run_h2_cli(["--data-dir", str(tmp_path)])
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert "Traceback" not in proc.stderr
    lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
    assert len(lines) == 1, "exactly one stderr line expected, got: %r" % proc.stderr
    assert re.search(r"\bgamma-cut\.iq\b", lines[0])
    assert re.search(r"\b3\b", lines[0])


def test_cli_missing_output_folder_exits_2_before_work(tmp_path):
    """--output into a folder that does not exist: ap.error, exit 2, no work."""
    write_iq(tmp_path / "good.iq", balanced_four_phase_source())
    out = tmp_path / "no-such-folder" / "out.json"
    proc = run_h2_cli(["--data-dir", str(tmp_path), "--output", str(out)])
    assert proc.returncode == 2, "argparse error must exit 2, got %s" % proc.returncode
    assert proc.stdout == ""
    assert "Traceback" not in proc.stderr
    assert "error" in proc.stderr.lower()
    assert not out.exists(), "no work may happen before the folder check fails"
