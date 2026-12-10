"""gate must accept real ports and refuse every kind of broken one in fixtures/."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from conftest import EXAMPLES, FIXTURES, checks, details, unit

from mojo_anything import bridge, gate, manifest, recorder, verifier


def test_real_checksum_port_passes(tmp_path: Path) -> None:
    report = gate.gate(
        unit(tmp_path, "checksum", (EXAMPLES / "checksum/checksum.mojo").read_text())
    )
    assert report["passed"], report


def test_real_float_port_passes_bit_for_bit(tmp_path: Path) -> None:
    report = gate.gate(unit(tmp_path, "erlang", (EXAMPLES / "erlang/erlang.mojo").read_text()))
    assert report["passed"], report


def test_real_list_port_passes_bit_for_bit(tmp_path: Path) -> None:
    report = gate.gate(
        unit(tmp_path, "completion", (EXAMPLES / "completion/completion.mojo").read_text())
    )
    assert report["passed"], report


def test_list_argument_with_scalar_return(tmp_path: Path) -> None:
    """list[f64] in, f64 out: the C wrapper must not expect a list out-parameter."""
    (tmp_path / "total.py").write_text(
        "def total(xs: list[float]) -> float:\n"
        "    s = 0.0\n"
        "    for x in xs:\n"
        "        s += x\n"
        "    return s\n"
    )
    bridge.bridge(tmp_path / "total.py", "total")
    toml = tmp_path / "mojo-anything.toml"
    toml.write_text(toml.read_text().replace("cases = 500", "cases = 8"))
    (tmp_path / "total.mojo").write_text(
        "def total(xs: Span[Float64, ImmutAnyOrigin]) -> Float64:\n"
        "    var s = Float64(0)\n"
        "    for x in xs:\n"
        "        s += x\n"
        "    return s\n"
    )
    report = verifier.verify(manifest.load(tmp_path))
    assert report["passed"], report


def test_list_out_of_bounds_read_traps_in_safe_and_passes_in_fast(tmp_path: Path) -> None:
    m = unit(tmp_path, "completion", (FIXTURES / "completion_oob.mojo").read_text())
    report = verifier.verify(m)
    by_name = {v["name"]: v for v in report["variants"]}
    assert not report["passed"]
    for f in ("c", "python"):
        assert by_name[f"{f}-safe"]["crashed"], by_name[f"{f}-safe"]
        assert "out of bounds" in by_name[f"{f}-safe"]["detail"]
        assert by_name[f"{f}-fast"]["passed"], by_name[f"{f}-fast"]


def test_pasted_list_element_is_refused_though_every_replay_passes(tmp_path: Path) -> None:
    c = checks(
        gate.gate(unit(tmp_path, "completion", (FIXTURES / "completion_pasted.mojo").read_text()))
    )
    assert c["recorded-replay"] and c["fresh-cases"]
    assert not c["no-pasted-answers"]


def test_bridge_stub_is_refused_but_formatted(tmp_path: Path) -> None:
    shutil.copy(EXAMPLES / "checksum/checksum.py", tmp_path / "checksum.py")
    m_path, _, _ = bridge.bridge(tmp_path / "checksum.py", "adler32", returns="u32")
    report = gate.gate(manifest.load(m_path))
    c = checks(report)
    assert not c["not-a-stub"] and not c["recorded-replay"]
    assert c["mojo-format"], "bridge must emit mojo-format-clean stubs"
    assert "not ported yet" in details(report)["recorded-replay"]


def test_swapped_result_is_refused(tmp_path: Path) -> None:
    m = unit(tmp_path, "checksum", (FIXTURES / "adler32_swapped.mojo").read_text())
    c = checks(gate.gate(m))
    assert not c["recorded-replay"] and not c["fresh-cases"]
    assert (m.evidence_dir / "verification/counterexamples.jsonl").read_text()


def test_silent_u32_wrap_is_caught_only_by_long_inputs(tmp_path: Path) -> None:
    m = unit(tmp_path, "checksum", (FIXTURES / "adler32_overflow.mojo").read_text())
    assert not checks(gate.gate(m))["recorded-replay"]
    bad = [json.loads(ln) for ln in (m.evidence_dir / "verification/counterexamples.jsonl").open()]
    lengths = {len(recorder.decode(ce["args"][0])) for ce in bad}
    # Mojo wraps without trapping: every short input is still right.
    assert min(lengths) > 5552


def test_out_of_bounds_read_traps_in_safe_and_passes_in_fast(tmp_path: Path) -> None:
    m = unit(tmp_path, "checksum", (FIXTURES / "adler32_oob.mojo").read_text())
    report = verifier.verify(m)
    by_name = {v["name"]: v for v in report["variants"]}
    assert not report["passed"]
    for f in ("c", "python"):
        assert by_name[f"{f}-safe"]["crashed"], by_name[f"{f}-safe"]
        assert "out of bounds" in by_name[f"{f}-safe"]["detail"]
        assert by_name[f"{f}-fast"]["passed"], "fast mode hides the bug; that is why safe runs"


def test_pasted_answer_is_refused_though_every_replay_passes(tmp_path: Path) -> None:
    c = checks(
        gate.gate(unit(tmp_path, "checksum", (FIXTURES / "adler32_pasted.mojo").read_text()))
    )
    assert c["recorded-replay"] and c["fresh-cases"]
    assert not c["no-pasted-answers"]


def test_float_rewrite_equal_in_real_arithmetic_is_refused(tmp_path: Path) -> None:
    m = unit(tmp_path, "erlang", (FIXTURES / "erlang_reordered.mojo").read_text())
    report = verifier.verify(m)
    assert not report["passed"]
    assert all(v["mismatches"] > 0 for v in report["variants"])


def test_lookup_table_of_the_corpus_fails_fresh_cases(tmp_path: Path) -> None:
    """A port that memorised every recorded answer passes replay, and nothing else."""
    m = unit(tmp_path, "erlang", (EXAMPLES / "erlang/erlang.mojo").read_text())
    recorder.record(m)
    rows = []
    for c in recorder.read_cases(m.recorded_cases):
        if "error" in c:
            continue
        a, s, n = (recorder.decode(x) for x in c["args"])
        r = recorder.decode(c["result"])
        cond = f"arrival_rate.to_bits() == {_bits(a)} and service_rate.to_bits() == {_bits(s)}"
        rows.append(
            f"    if {cond} and servers == {n}:\n        return Float64(from_bits={_bits(r)})\n"
        )
    m.target_file.write_text(
        "def erlang_c(\n    arrival_rate: Float64, service_rate: Float64, servers: UInt8\n"
        ") -> Float64:\n" + "".join(rows) + "    return 0.0\n"
    )
    c = checks(gate.gate(m))
    assert c["recorded-replay"], "the table reproduces the recording"
    assert not c["fresh-cases"]


def _bits(x: float) -> int:
    import struct

    return struct.unpack("<Q", struct.pack("<d", x))[0]


def test_clean_exit_without_answers_is_refused(tmp_path: Path) -> None:
    """Exit status 0 and an empty stdout must never read as 'no mismatches'."""
    m = unit(tmp_path, "checksum", (FIXTURES / "adler32_exit.mojo").read_text())
    report = verifier.verify(m)
    assert not report["passed"]
    for v in report["variants"]:
        assert v["replayed"] == 0 and "replay ended early" in v["detail"], v
