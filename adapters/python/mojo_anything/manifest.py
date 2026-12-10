"""Migration manifest: the contract for one migration unit."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# Types a migration unit may use in its signature, for the MVP.
# "bytes" reaches the port as a Span[UInt8]. "list[f64]" is a Span[Float64] in
# and a List[Float64] out (docs/decisions/0005). "f64" is compared bit for bit.
INT_TYPES = {"u8", "u16", "u32", "u64", "i8", "i16", "i32", "i64"}
SCALAR_TYPES = INT_TYPES | {"f64"}
LIST_F64 = "list[f64]"
ARG_TYPES = SCALAR_TYPES | {"bytes", LIST_F64}
RETURN_TYPES = SCALAR_TYPES | {LIST_F64}

# safe: Mojo's bounds and debug assertions on; fast: off. A port that passes
# only in `fast` reads out of bounds somewhere (docs/decisions/0003).
BUILD_MODES = {"safe", "fast"}
# c: ctypes over the C ABI; python: a CPython extension module. Both wrap the
# same port, so both must agree with the reference (docs/decisions/0002).
FFIS = {"c", "python"}

MANIFEST_NAME = "mojo-anything.toml"


@dataclass(frozen=True)
class Manifest:
    path: Path
    id: str
    source_file: Path
    source_symbol: str
    target_file: Path
    target_symbol: str
    args: list[str]
    returns: str
    build_modes: list[str] = field(default_factory=lambda: ["safe", "fast"])
    ffi: list[str] = field(default_factory=lambda: ["c", "python"])
    cases: int = 500
    seed: int = 0
    require_zero_mismatches: bool = True
    # f64 results may differ by this many units in the last place. 0 = bit for bit.
    float_max_ulps: int = 0

    @property
    def root(self) -> Path:
        return self.path.parent

    @property
    def evidence_dir(self) -> Path:
        return self.root / ".mojo-anything" / self.id

    @property
    def recorded_cases(self) -> Path:
        return self.evidence_dir / "behavior" / "recorded-cases.jsonl"

    @property
    def variants(self) -> list[tuple[str, str]]:
        """Every (ffi, build mode) pair verification must pass."""
        return [(f, mode) for f in self.ffi for mode in self.build_modes]


def _check(values: list[str], allowed: set[str], what: str, path: Path) -> list[str]:
    for v in values:
        if v not in allowed:
            raise ValueError(f"{path}: unsupported {what} {v!r} (supported: {sorted(allowed)})")
    if not values:
        raise ValueError(f"{path}: {what} list is empty")
    return list(values)


def load(path: str | Path) -> Manifest:
    path = Path(path).resolve()
    if path.is_dir():
        path = path / MANIFEST_NAME
    data = tomllib.loads(path.read_text())

    sig = data["signature"]
    args = list(sig["args"])
    for t in args:
        if t not in ARG_TYPES:
            raise ValueError(f"{path}: unsupported argument type {t!r}")
    if sig["returns"] not in RETURN_TYPES:
        raise ValueError(f"{path}: unsupported return type {sig['returns']!r}")

    ver = data.get("verification", {})
    return Manifest(
        path=path,
        id=data["migration"]["id"],
        source_file=path.parent / data["source"]["file"],
        source_symbol=data["source"]["symbol"],
        target_file=path.parent / data["target"]["file"],
        target_symbol=data["target"]["symbol"],
        args=args,
        returns=sig["returns"],
        build_modes=_check(ver.get("build_modes", ["safe", "fast"]), BUILD_MODES, "mode", path),
        ffi=_check(ver.get("ffi", ["c", "python"]), FFIS, "ffi", path),
        cases=int(ver.get("cases", 500)),
        seed=int(ver.get("seed", 0)),
        require_zero_mismatches=bool(ver.get("require_zero_mismatches", True)),
        float_max_ulps=_ulps(ver.get("float_max_ulps", 0), path),
    )


def _ulps(value: object, path: Path) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{path}: float_max_ulps must be a non-negative integer, got {value!r}")
    return value
