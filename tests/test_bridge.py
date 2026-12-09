"""bridge reads type hints without importing, and writes a manifest and a typed stub."""

from __future__ import annotations

from pathlib import Path

import pytest

from mojo_anything import bridge, manifest

SOURCE = """
import sys
sys.exit("bridge must not import the module")


def mix(data: bytes, rate: float, n: int) -> float:
    return 0.0


def untyped(x):
    return x
"""


def test_bridge_maps_hints_to_mojo_types(tmp_path: Path) -> None:
    py = tmp_path / "mod.py"
    py.write_text(SOURCE)
    m_path, stub, warnings = bridge.bridge(py, "mix")
    m = manifest.load(m_path)
    assert m.args == ["bytes", "f64", "i64"] and m.returns == "f64"
    assert m.ffi == ["c", "python"] and m.build_modes == ["safe", "fast"]
    text = stub.read_text()
    assert "data: Span[UInt8, ImmutAnyOrigin], rate: Float64, n: Int64) -> Float64" in text
    assert bridge.STUB_MARKER in text
    assert warnings, "an unbounded int mapped to i64 must be flagged"


def test_bridge_overrides_and_refusals(tmp_path: Path) -> None:
    py = tmp_path / "mod.py"
    py.write_text(SOURCE)
    m_path, _, warnings = bridge.bridge(py, "mix", args=["bytes", "f64", "u8"])
    assert manifest.load(m_path).args[2] == "u8" and not warnings
    with pytest.raises(bridge.BridgeError, match="exists"):
        bridge.bridge(py, "mix")
    with pytest.raises(bridge.BridgeError, match="no type hint"):
        bridge.bridge(py, "untyped", force=True)
    with pytest.raises(bridge.BridgeError, match="unsupported"):
        bridge.bridge(py, "mix", args=["bytes", "f32", "u8"], force=True)
