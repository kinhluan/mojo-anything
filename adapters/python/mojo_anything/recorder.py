"""Behavior recorder.

Generates inputs for a migration unit, runs the Python reference on them, and
writes the results as a JSONL corpus that every later check replays.
"""

from __future__ import annotations

import importlib.util
import json
import math
import random
import struct
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from .manifest import Manifest

INT_BOUNDS = {
    "u8": (0, 2**8 - 1),
    "u16": (0, 2**16 - 1),
    "u32": (0, 2**32 - 1),
    "u64": (0, 2**64 - 1),
    "i8": (-(2**7), 2**7 - 1),
    "i16": (-(2**15), 2**15 - 1),
    "i32": (-(2**31), 2**31 - 1),
    "i64": (-(2**63), 2**63 - 1),
}

F64_EDGES = [
    0.0,
    -0.0,
    1.0,
    -1.0,
    0.1,
    0.5,
    2.0,
    1e-300,
    5e-324,  # smallest subnormal
    2.2250738585072014e-308,  # smallest normal
    1.7976931348623157e308,  # largest finite
    math.inf,
    -math.inf,
    math.nan,
]


def load_reference(m: Manifest) -> Callable[..., Any]:
    spec = importlib.util.spec_from_file_location(f"_ma_ref_{m.id}", m.source_file)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {m.source_file}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, m.source_symbol)


# Inputs a random draw rarely builds on its own. [0.1, 0.2] is also the
# witness for the pasted-answer fixture: its second completion time is the
# literal 0.30000000000000004, which the reference never writes down.
LIST_F64_EDGES = [
    [],
    [0.0],
    [-0.0],
    [0.1, 0.2],
    [1.0, -1.0],
    [math.inf, -math.inf, math.nan],
    [5e-324],
    [1.7976931348623157e308],
    [0.5] * 32,
]


def edge_values(arg_type: str) -> list[Any]:
    """Hand-picked inputs that random sampling is unlikely to hit."""
    if arg_type == "list[f64]":
        return [list(v) for v in LIST_F64_EDGES]
    if arg_type == "bytes":
        return [
            b"",
            b"\x00",
            b"\xff",
            b"Wikipedia",
            b"\xff" * 5552,  # zlib NMAX: longest run before a u32 sum overflows
            b"\xff" * 5553,  # one past it
            b"\xff" * (5552 * 3 + 7),
        ]
    if arg_type == "f64":
        return list(F64_EDGES)
    lo, hi = INT_BOUNDS[arg_type]
    return sorted({lo, hi, 0 if lo <= 0 <= hi else lo, lo + 1, hi - 1, min(hi, lo + 2)})


def random_value(arg_type: str, rng: random.Random) -> Any:
    if arg_type == "list[f64]":
        # Mostly short, the shape of a machine's job list; sometimes longer.
        n = rng.choice([0, 1, rng.randint(0, 8), rng.randint(0, 64)])
        return [random_value("f64", rng) for _ in range(n)]
    if arg_type == "bytes":
        n = rng.choice([rng.randint(0, 64), rng.randint(0, 4096), rng.randint(0, 40_000)])
        return rng.randbytes(n)
    if arg_type == "f64":
        kind = rng.randrange(4)
        if kind == 0:
            return rng.uniform(0.0, 100.0)
        if kind == 1:
            return rng.uniform(-1.0, 1.0)
        if kind == 2:
            return rng.uniform(-1.0, 1.0) * 10.0 ** rng.randint(-12, 12)
        return struct.unpack("<d", rng.randbytes(8))[0]  # any bit pattern
    lo, hi = INT_BOUNDS[arg_type]
    # Mostly small magnitudes (where loops and sizes live), sometimes the full range.
    if rng.random() < 0.5:
        return rng.randint(max(lo, -64), min(hi, 64))
    return rng.randint(lo, hi)


def generate_inputs(
    m: Manifest, *, seed: int | None = None, count: int | None = None, edges: bool = True
) -> Iterator[list[Any]]:
    # Edge values first, one argument at a time, then seeded random cases.
    if edges:
        base = [edge_values(t)[min(2, len(edge_values(t)) - 1)] for t in m.args]
        for i, t in enumerate(m.args):
            for v in edge_values(t):
                yield [v if j == i else base[j] for j in range(len(m.args))]
    rng = random.Random(m.seed if seed is None else seed)
    for _ in range(m.cases if count is None else count):
        yield [random_value(t, rng) for t in m.args]


def encode(value: Any) -> Any:
    """JSON-safe and exact: bytes as hex, floats as their hex form (keeps NaN, -0.0)."""
    if isinstance(value, bytes):
        return {"hex": value.hex()}
    if isinstance(value, float):
        return {"f64": value.hex()}
    if isinstance(value, list):
        return {"list_f64": [float(item).hex() for item in value]}
    return value


def decode(value: Any) -> Any:
    if isinstance(value, dict):
        if "hex" in value:
            return bytes.fromhex(value["hex"])
        if "list_f64" in value:
            return [float.fromhex(item) for item in value["list_f64"]]
        return float.fromhex(value["f64"])
    return value


def normalize_result(value: Any, returns: str) -> Any:
    """What a correct port must return, in the port's type, encoded."""
    if returns == "f64":
        return encode(float(value))
    if returns == "list[f64]":
        return encode([float(item) for item in value])
    if isinstance(value, bool):
        return int(value)
    return value


def record(m: Manifest, out: Path | None = None, inputs: Iterator[list[Any]] | None = None) -> Path:
    """Record the reference on `inputs` (default: the manifest's corpus) into `out`."""
    fn = load_reference(m)
    out = out or m.recorded_cases
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        for n, args in enumerate(inputs if inputs is not None else generate_inputs(m)):
            case: dict[str, Any] = {"case": n, "args": [encode(a) for a in args]}
            try:
                case["result"] = normalize_result(fn(*args), m.returns)
            except Exception as e:  # noqa: BLE001 - any reference error is recorded, by type
                case["error"] = type(e).__name__
            f.write(json.dumps(case) + "\n")
    return out


def read_cases(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line]
