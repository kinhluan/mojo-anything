"""bench refuses numbers for a port that has not passed verification as it is now."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import EXAMPLES, unit

from mojo_anything import bench, verifier


def test_bench_requires_a_current_passing_verification(tmp_path: Path) -> None:
    m = unit(tmp_path, "erlang", (EXAMPLES / "erlang/erlang.mojo").read_text())
    with pytest.raises(verifier.NotVerified, match="not verified"):
        bench.bench(m, repeats=1)
    assert verifier.verify(m)["passed"]
    report = bench.bench(m, repeats=1)
    assert set(report["results"]) == {
        "python",
        "mojo-c-safe",
        "mojo-c-fast",
        "mojo-python-safe",
        "mojo-python-fast",
    }
    m.target_file.write_text(m.target_file.read_text() + "\n# edited\n")
    with pytest.raises(verifier.NotVerified, match="changed"):
        bench.bench(m, repeats=1)
