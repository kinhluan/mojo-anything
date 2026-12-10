"""gate: the definition of done for one migration unit.

`verify` answers "does the port match the recording?". `gate` asks the harder
question an agent-written port needs: is it a real implementation, or did it
learn the recording? A unit is done only when every check below passes.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import recorder, toolchain, verifier
from .bridge import STUB_MARKER
from .manifest import Manifest

# Integer results at or below this are too common (small counts, flags, masks)
# to count as evidence that an answer was pasted into the port.
PASTE_MIN = 0xFFFF
# A float result needs this many significant digits to count: 0.5 or 2.0 do not.
PASTE_MIN_DIGITS = 6
# Fresh cases use a seed far from the recorded one, so they never overlap.
FRESH_SEED_OFFSET = 1_000_003

_INT_LITERAL = re.compile(
    r"(?<![\w.])(0[xX][0-9a-fA-F_]+|0[oO][0-7_]+|0[bB][01_]+|\d[\d_]*)(?![\w.])"
)
_FLOAT_LITERAL = re.compile(r"(?<![\w.])(\d[\d_]*\.\d*(?:[eE][+-]?\d+)?|\d[\d_]*[eE][+-]?\d+)")


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


def _code(source: str) -> str:
    """Source without `#` comments and docstrings (both languages use them)."""
    no_doc = re.sub(r'"""[\s\S]*?"""', "", source)
    return "\n".join(line.split("#", 1)[0] for line in no_doc.splitlines())


def _int_literals(source: str) -> set[int]:
    values = set()
    for tok in _INT_LITERAL.findall(_code(source)):
        tok = tok.replace("_", "")
        try:
            values.add(int(tok, 0))
        except ValueError:  # decimal with leading zeros, e.g. 007
            values.add(int(tok, 10))
    return values


def _float_literals(source: str) -> set[float]:
    return {float(t.replace("_", "")) for t in _FLOAT_LITERAL.findall(_code(source))}


def _significant(x: float) -> int:
    return len(repr(abs(x)).split("e")[0].replace(".", "").strip("0"))


def _recorded_numbers(m: Manifest, cases: list[dict[str, Any]]) -> tuple[list[Any], str]:
    """Scalar results, or every element of a list result, tagged float or int."""
    decoded = [recorder.decode(c["result"]) for c in cases if "result" in c]
    if m.returns == "list[f64]":
        return [x for row in decoded for x in row], "float"
    if m.returns == "f64":
        return decoded, "float"
    return decoded, "int"


def pasted_answers(m: Manifest, cases: list[dict[str, Any]]) -> list[Any]:
    """Recorded results that appear as literals in the port but not in the reference."""
    port, ref = m.target_file.read_text(), m.source_file.read_text()
    results, kind = _recorded_numbers(m, cases)
    if kind == "float":
        wanted = {r for r in results if r == r and _significant(r) >= PASTE_MIN_DIGITS}
        return sorted(wanted & (_float_literals(port) - _float_literals(ref)))
    wanted_ints = {r for r in results if abs(r) > PASTE_MIN}
    return sorted(wanted_ints & (_int_literals(port) - _int_literals(ref)))


def _first_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[0] if lines else ""


def check_stub(m: Manifest) -> Check:
    found = STUB_MARKER in m.target_file.read_text()
    return Check("not-a-stub", not found, "stub abort from `bridge` still present" if found else "")


def check_format(m: Manifest) -> Check:
    # `mojo format` has no check mode: format a copy and compare.
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / m.target_file.name
        shutil.copy(m.target_file, copy)
        p = toolchain.mojo("format", "-q", copy)
        same = p.returncode == 0 and copy.read_text() == m.target_file.read_text()
    detail = "" if same else f"run `mojo format {m.target_file.name}`"
    if p.returncode != 0:
        detail = _first_line(p.stderr) or "mojo format failed"
    return Check("mojo-format", same, detail)


def test_file(m: Manifest) -> Path:
    return m.target_file.with_name(f"test_{m.target_file.stem}.mojo")


def check_mojo_test(m: Manifest) -> Check:
    """Runs the port's own tests, test_<port>.mojo, with assertions on, if it exists."""
    t = test_file(m)
    if not t.exists():
        return Check("mojo-test", True, f"no {t.name}")
    p = toolchain.mojo("run", *toolchain.MODE_FLAGS["safe"], "-I", m.target_file.parent, t)
    return Check("mojo-test", p.returncode == 0, "" if p.returncode == 0 else _first_line(p.stderr))


def check_recorded(m: Manifest) -> tuple[Check, list[dict[str, Any]]]:
    report = verifier.verify(m)
    failed = [
        f"{v['name']}: "
        + (
            f"crashed at case {v['crash_case']} ({v['detail']})"
            if v["crashed"]
            else "did not compile"
            if not v["compiled"]
            else f"{v['mismatches']} mismatches, see counterexamples.jsonl"
        )
        for v in report["variants"]
        if not v["passed"]
    ]
    return (
        Check("recorded-replay", report["passed"], "; ".join(failed)),
        recorder.read_cases(m.recorded_cases),
    )


def check_fresh(m: Manifest) -> Check:
    """Replay inputs that were never recorded: a port that memorised answers fails here."""
    path = m.evidence_dir / "behavior" / "gate-fresh-cases.jsonl"
    inputs = recorder.generate_inputs(
        m, seed=m.seed + FRESH_SEED_OFFSET, count=max(100, m.cases // 2), edges=False
    )
    recorder.record(m, out=path, inputs=inputs)
    cases = recorder.read_cases(path)
    results = [
        verifier.verify_variant(m, f, mode, cases, cases_path=path) for f, mode in m.variants
    ]
    bad = [
        f"{r.name}: {r.mismatches} mismatches" + (", crashed" if r.crashed else "")
        for r in results
        if not r.exact
    ]
    return Check(
        "fresh-cases", not bad, f"{len(cases)} unrecorded cases; " + "; ".join(bad) if bad else ""
    )


def check_pasted(m: Manifest, cases: list[dict[str, Any]]) -> Check:
    hits = pasted_answers(m, cases)
    shown = ", ".join(str(v) for v in hits[:5]) + (" ..." if len(hits) > 5 else "")
    return Check(
        "no-pasted-answers",
        not hits,
        f"recorded results written into the port: {shown}" if hits else "",
    )


def gate(m: Manifest) -> dict[str, Any]:
    checks = [check_stub(m), check_format(m), check_mojo_test(m)]
    recorded, cases = check_recorded(m)
    checks += [recorded, check_fresh(m), check_pasted(m, cases)]

    report = {
        "migration": m.id,
        "passed": all(c.passed for c in checks),
        "inputs": verifier.fingerprint(m),
        "checks": [asdict(c) for c in checks],
    }
    out = m.evidence_dir / "verification" / "gate.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    return report
