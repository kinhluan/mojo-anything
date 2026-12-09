"""Float comparison: exact by default, an opt-in ULP tolerance that never bends specials."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from conftest import FIXTURES, unit

from mojo_anything import manifest, recorder, verifier

enc = recorder.encode
INF, NAN, MAX = math.inf, math.nan, 1.7976931348623157e308


def match(a: float, b: float, ulps: int) -> bool:
    return verifier.results_match(enc(a), enc(b), "f64", ulps)


def test_ulp_distance_is_continuous_across_zero() -> None:
    tiny = 5e-324
    assert verifier.ulp_distance(0.0, -0.0) == 0
    assert verifier.ulp_distance(tiny, -tiny) == 2
    assert verifier.ulp_distance(1.0, math.nextafter(1.0, 2.0)) == 1
    assert verifier.ulp_distance(-1.0, math.nextafter(-1.0, -2.0)) == 1


def test_exact_by_default() -> None:
    assert match(0.1, 0.1, 0) and match(NAN, NAN, 0) and match(INF, INF, 0)
    assert not match(1.0, math.nextafter(1.0, 2.0), 0)
    assert not match(0.0, -0.0, 0), "bit for bit: the sign of zero counts"


def test_tolerance_admits_near_finite_values_only() -> None:
    near = math.nextafter(math.nextafter(1.0, 2.0), 2.0)
    assert match(1.0, near, 2) and not match(1.0, near, 1)
    assert match(0.0, -0.0, 1)
    assert not match(MAX, INF, 10**6), "an infinity is never 'close' to a finite value"
    assert not match(NAN, 1.0, 10**18) and not match(1.0, NAN, 10**18)
    assert not match(INF, -INF, 10**18)


def test_tolerance_never_applies_to_integers_or_raised_results() -> None:
    assert not verifier.results_match(7, 8, "u32", 10)
    assert not verifier.results_match(enc(1.0), {"raised": "Error: x"}, "f64", 10)


def test_manifest_rejects_bad_tolerances(tmp_path: Path) -> None:
    base = (Path(__file__).parents[1] / "examples/erlang/mojo-anything.toml").read_text()
    for bad in ("-1", "1.5", "true", '"4"'):
        (tmp_path / "mojo-anything.toml").write_text(
            base.replace("[verification]\n", f"[verification]\nfloat_max_ulps = {bad}\n")
        )
        with pytest.raises(ValueError, match="float_max_ulps"):
            manifest.load(tmp_path)


def test_tolerance_does_not_rescue_a_numerically_different_formula(tmp_path: Path) -> None:
    """The reordered Erlang B step is off by 1-24 ULP on most cases, by far more on some."""
    m = unit(tmp_path, "erlang", (FIXTURES / "erlang_reordered.mojo").read_text())
    exact = verifier.verify(m)
    m.path.write_text(
        m.path.read_text().replace("[verification]\n", "[verification]\nfloat_max_ulps = 64\n")
    )
    loose = verifier.verify(manifest.load(m.path))
    assert not exact["passed"] and not loose["passed"]
    for e, lo in zip(exact["variants"], loose["variants"], strict=True):
        assert 0 < lo["mismatches"] < e["mismatches"]
    assert loose["inputs"]["float_max_ulps"] == 64, "the tolerance is part of the evidence"
