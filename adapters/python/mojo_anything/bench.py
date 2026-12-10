"""Latency benchmark: the Python reference against every verified variant.

Only run after verification passes: a faster wrong answer is not a result.
Timings include the FFI call itself, which dominates for small inputs.
"""

from __future__ import annotations

import json
import platform
import sys
import time
from collections.abc import Callable
from typing import Any

from . import ffi, recorder, toolchain, verifier
from .manifest import Manifest


def _nbytes(value: Any) -> int:
    if isinstance(value, (bytes, bytearray)):
        return len(value)
    if isinstance(value, list):
        return len(value) * 8  # list[f64], the only list type
    return 0


def _time(fn: Callable[..., Any], inputs: list[list[Any]], repeats: int) -> float:
    """Best-of-N wall time for one pass over all inputs, in seconds."""
    best = float("inf")
    for _ in range(repeats):
        t0 = time.perf_counter()
        for args in inputs:
            fn(*args)
        best = min(best, time.perf_counter() - t0)
    return best


def bench(m: Manifest, repeats: int = 5) -> dict[str, Any]:
    verifier.require_passed(m)  # raises NotVerified: no numbers for an unverified port
    cases = [c for c in recorder.read_cases(m.recorded_cases) if "error" not in c]
    inputs = [[recorder.decode(a) for a in c["args"]] for c in cases]
    total_bytes = sum(_nbytes(a) for args in inputs for a in args)

    baseline = _time(recorder.load_reference(m), inputs, repeats)
    rows = {"python": baseline}
    for f, mode in m.variants:
        call = ffi.bind(m, f, toolchain.build(m, f, mode))
        rows[f"mojo-{f}-{mode}"] = _time(call, inputs, repeats)

    report = {
        "migration": m.id,
        "environment": {
            "python": sys.version.split()[0],
            "mojo": toolchain.mojo_version(),
            "machine": platform.machine(),
            "system": platform.system(),
            "repeats": repeats,
        },
        "workload": {"calls": len(inputs), "bytes": total_bytes},
        "results": {
            name: {
                "seconds": round(s, 6),
                "us_per_call": round(s / len(inputs) * 1e6, 3),
                "speedup_vs_python": round(baseline / s, 1),
            }
            for name, s in rows.items()
        },
    }
    out = m.evidence_dir / "benchmarks"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report
