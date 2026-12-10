"""Verification engine: build every (FFI, mode) variant, replay recorded cases.

V0: the port compiles for every variant.
V2: every recorded case replays with the same result as the Python reference,
through both FFIs and in both build modes. Running `safe` beside `fast`
catches ports that read out of bounds: `safe` traps, `fast` returns garbage.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import recorder, toolchain
from ._replay import MARKER
from .manifest import Manifest


@dataclass
class VariantResult:
    ffi: str
    mode: str
    compiled: bool = False
    replayed: int = 0
    mismatches: int = 0
    crashed: bool = False
    crash_case: int | None = None
    detail: str = ""
    counterexamples: list[dict[str, Any]] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{self.ffi}-{self.mode}"

    @property
    def exact(self) -> bool:
        """Compiled, no crash, and every case matched: what level V2 means."""
        return self.compiled and not self.crashed and self.mismatches == 0

    def accepted(self, require_zero_mismatches: bool) -> bool:
        """Policy from the manifest. A crash or a build failure is never acceptable."""
        if require_zero_mismatches:
            return self.exact
        return self.compiled and not self.crashed


def _ordered(x: float) -> int:
    """Map a double's bits onto a line where adjacent doubles differ by 1.

    Positive doubles keep their bit pattern; negative ones are mirrored below
    zero, so -0.0 and +0.0 both land on 0 and the line never jumps at the sign.
    """
    (bits,) = struct.unpack("<q", struct.pack("<d", x))
    return bits if bits >= 0 else -(bits & 0x7FFF_FFFF_FFFF_FFFF)


def ulp_distance(a: float, b: float) -> int:
    """How many representable doubles apart `a` and `b` are (both finite)."""
    return abs(_ordered(a) - _ordered(b))


def _list_within_ulps(expected: Any, actual: Any, max_ulps: int) -> bool:
    """Element-wise ULP check. A different length is a mismatch at any tolerance."""
    if not (isinstance(expected, dict) and isinstance(actual, dict)):
        return False
    want, got = expected.get("list_f64"), actual.get("list_f64")
    if not isinstance(want, list) or not isinstance(got, list) or len(want) != len(got):
        return False
    return all(
        results_match({"f64": a}, {"f64": b}, "f64", max_ulps)
        for a, b in zip(want, got, strict=True)
    )


def results_match(expected: Any, actual: Any, returns: str, max_ulps: int = 0) -> bool:
    """Whether the port's result counts as the reference's.

    Results arrive encoded by `recorder.normalize_result`: integers as ints,
    f64 as {"f64": float.hex()}, list[f64] as {"list_f64": [hex, ...]}.
    With `max_ulps == 0` everything is compared exactly: a float must match
    bit for bit (NaN matches NaN, -0.0 does not match 0.0), and a list must
    match in length and in every element. A positive `max_ulps` (manifest
    `float_max_ulps`) admits finite floats within that many units in the last
    place, per element for a list. NaN still matches only NaN, and an infinity
    only itself, never the largest finite double.
    """
    if expected == actual:
        return True
    if max_ulps == 0 or returns not in ("f64", "list[f64]"):
        return False
    if returns == "list[f64]":
        return _list_within_ulps(expected, actual, max_ulps)
    if not (isinstance(expected, dict) and isinstance(actual, dict) and "f64" in actual):
        return False  # e.g. the port raised: {"raised": ...}
    want, got = recorder.decode(expected), recorder.decode(actual)
    if math.isnan(want) or math.isnan(got) or math.isinf(want) or math.isinf(got):
        return False  # equal specials were caught by the exact comparison
    return ulp_distance(want, got) <= max_ulps


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fingerprint(m: Manifest) -> dict[str, Any]:
    return {
        "target_sha256": _sha256(m.target_file),
        "cases_sha256": _sha256(m.recorded_cases),
        "variants": [f"{f}-{mode}" for f, mode in m.variants],
        "mojo": toolchain.mojo_version(),
        "float_max_ulps": m.float_max_ulps,
    }


def report_path(m: Manifest) -> Path:
    return m.evidence_dir / "verification" / "report.json"


class NotVerified(RuntimeError):
    pass


def require_passed(m: Manifest) -> dict[str, Any]:
    """Return the verification report if it passed and still matches the current inputs."""
    path = report_path(m)
    if not path.exists():
        raise NotVerified(f"{m.id}: not verified yet; run `mojo-anything verify` first")
    report = json.loads(path.read_text())
    if not report.get("passed"):
        raise NotVerified(f"{m.id}: last verification FAILED; fix the port and verify again")
    if not m.recorded_cases.exists() or report.get("inputs") != fingerprint(m):
        raise NotVerified(
            f"{m.id}: port, recorded cases, variants or compiler changed since "
            "the last verification; run `mojo-anything verify` again"
        )
    return report


def _crash_detail(stderr: str, returncode: int) -> str:
    lines = toolchain.clean_stderr(stderr).splitlines()
    for marker in ("Assert Error", "ABORT", "error:", "Error"):
        hits = [ln for ln in lines if marker in ln]
        if hits:
            return hits[0].strip()
    if returncode < 0:
        return f"killed by signal {-returncode}"
    return lines[-1].strip() if lines else f"exit code {returncode}"


def verify_variant(
    m: Manifest,
    ffi: str,
    mode: str,
    cases: list[dict[str, Any]],
    cases_path: Path | None = None,
) -> VariantResult:
    """Build one variant and replay the cases at `cases_path` (default: the recorded corpus)."""
    cases_path = cases_path or m.recorded_cases
    r = VariantResult(ffi, mode)
    try:
        lib = toolchain.build(m, ffi, mode)
        r.compiled = True
    except toolchain.BuildError as e:
        r.detail = str(e)
        return r

    proc = subprocess.run(
        [sys.executable, "-m", "mojo_anything._replay", m.path, ffi, lib, cases_path],
        check=False,
        capture_output=True,
        text=True,
    )
    expected = {c["case"]: c for c in cases if "error" not in c}
    seen: set[int] = set()
    diagnostics = []
    # Split on \n only: splitlines() also breaks on control characters a port may print.
    for line in proc.stdout.split("\n"):
        if not line.startswith(MARKER):
            if line.strip():
                diagnostics.append(line)  # Mojo's abort and assertion messages
            continue
        got = json.loads(line.removeprefix(MARKER))
        n = got["case"]
        seen.add(n)
        r.replayed += 1
        want = expected[n]["result"]
        if not results_match(want, got["result"], m.returns, m.float_max_ulps):
            r.mismatches += 1
            r.counterexamples.append(
                {
                    "variant": r.name,
                    "case": n,
                    "args": expected[n]["args"],
                    "expected": want,
                    "actual": got["result"],
                }
            )

    if proc.returncode != 0:
        r.crashed = True
        pending = sorted(set(expected) - seen)
        r.crash_case = pending[0] if pending else None
        r.detail = _crash_detail("\n".join([*diagnostics, proc.stderr]), proc.returncode)
    elif seen != set(expected):
        # Never pass on missing evidence: every case must have been replayed.
        r.crashed = True
        missing = sorted(set(expected) - seen)
        r.crash_case = missing[0] if missing else None
        r.detail = f"replay ended early: {len(missing)} of {len(expected)} cases have no result"
    return r


def verify(m: Manifest) -> dict[str, Any]:
    if not m.recorded_cases.exists():
        recorder.record(m)
    cases = recorder.read_cases(m.recorded_cases)
    results = [verify_variant(m, f, mode, cases) for f, mode in m.variants]
    strict = m.require_zero_mismatches

    report = {
        "migration": m.id,
        "levels": {
            "V0_compilation": all(r.compiled for r in results),
            "V2_recorded_replay": all(r.exact for r in results),
        },
        "require_zero_mismatches": strict,
        "cases_recorded": len(cases),
        "cases_skipped_reference_error": sum(1 for c in cases if "error" in c),
        "variants": [
            {k: v for k, v in asdict(r).items() if k != "counterexamples"}
            | {"name": r.name, "passed": r.accepted(strict)}
            for r in results
        ],
        "passed": all(r.accepted(strict) for r in results),
        # Fingerprint of what was verified; bench refuses a stale report.
        "inputs": fingerprint(m),
    }

    out = report_path(m).parent
    out.mkdir(parents=True, exist_ok=True)
    report_path(m).write_text(json.dumps(report, indent=2) + "\n")
    with (out / "counterexamples.jsonl").open("w") as f:
        for r in results:
            for ce in r.counterexamples:
                f.write(json.dumps(ce) + "\n")
    return report
