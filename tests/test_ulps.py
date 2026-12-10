"""Float comparison: exact by default, an opt-in ULP tolerance that never bends specials."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from conftest import FIXTURES, unit

from mojo_anything import gate, manifest, recorder, verifier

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


def test_list_of_float_matches_elementwise_and_keeps_length() -> None:
    """A list result is the whole vector: one element off, or one extra, is a miss."""
    base = [1.0, 2.0]
    near = [1.0, math.nextafter(2.0, 3.0)]
    enc_base = recorder.normalize_result(base, "list[f64]")
    enc_near = recorder.normalize_result(near, "list[f64]")
    assert not verifier.results_match(enc_base, enc_near, "list[f64]", 0)
    assert verifier.results_match(enc_base, enc_near, "list[f64]", 1)
    longer = recorder.normalize_result([1.0, 2.0, 3.0], "list[f64]")
    assert not verifier.results_match(enc_base, longer, "list[f64]", 100)
    neg0 = recorder.normalize_result([-0.0], "list[f64]")
    pos0 = recorder.normalize_result([0.0], "list[f64]")
    assert neg0["list_f64"] == ["-0x0.0p+0"]
    assert not verifier.results_match(neg0, pos0, "list[f64]", 0)
    assert verifier.results_match(neg0, pos0, "list[f64]", 1)
    specials = [0.0, -0.0, math.nan, math.inf]
    encoded = recorder.normalize_result(specials, "list[f64]")
    assert encoded["list_f64"] == [x.hex() for x in specials]
    assert recorder.decode(encoded)[1].hex() == "-0x0.0p+0"
    assert not verifier.results_match(encoded, {"raised": "Error: x"}, "list[f64]", 10)


def test_list_edges_include_empty_signed_zero_and_nonfinite() -> None:
    edges = recorder.edge_values("list[f64]")
    assert [] in edges
    assert any(v and v[0].hex() == "-0x0.0p+0" for v in edges)
    assert any(math.isnan(x) for row in edges for x in row)
    sample = recorder.random_value("list[f64]", __import__("random").Random(0))
    assert isinstance(sample, list)


def test_pasted_list_element_is_a_hit_when_the_reference_lacks_it(tmp_path: Path) -> None:
    ref = tmp_path / "completion.py"
    port = tmp_path / "completion.mojo"
    ref.write_text(
        "def completion_times(processing_times: list[float]) -> list[float]:\n    return []\n"
    )
    # The witness is 0.1 + 0.2, which the reference never writes as a literal.
    port.write_text("def completion_times():\n    var pasted = 0.30000000000000004\n")
    m = manifest.Manifest(
        path=tmp_path / "mojo-anything.toml",
        id="completion_times",
        source_file=ref,
        source_symbol="completion_times",
        target_file=port,
        target_symbol="completion_times",
        args=["list[f64]"],
        returns="list[f64]",
    )
    witness = 0.1 + 0.2
    cases = [{"case": 0, "result": {"list_f64": [(0.1).hex(), witness.hex()]}}]
    assert witness in gate.pasted_answers(m, cases)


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
