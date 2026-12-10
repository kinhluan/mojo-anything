"""mojo-anything CLI."""

from __future__ import annotations

import argparse
import sys

from . import bench, bridge, gate, manifest, recorder, verifier


def _print_verify(report: dict) -> None:
    print(f"verify {report['migration']}: {report['cases_recorded']} recorded cases")
    for v in report["variants"]:
        status = "PASS" if v["passed"] else "FAIL"
        line = f"  {v['name']:<12} {status}  replayed={v['replayed']} mismatches={v['mismatches']}"
        if v["crashed"]:
            line += f"  CRASHED at case {v['crash_case']}: {v['detail']}"
        elif not v["compiled"]:
            line += "  did not compile"
        print(line)
    result = "PASS" if report["passed"] else "FAIL"
    if report["passed"] and not report["levels"]["V2_recorded_replay"]:
        result += " (mismatches allowed by require_zero_mismatches = false)"
    print("result:", result)


def _print_bench(report: dict) -> None:
    w = report["workload"]
    print(f"bench {report['migration']}: {w['calls']} calls, {w['bytes']:,} bytes")
    for name, r in report["results"].items():
        print(f"  {name:<20} {r['us_per_call']:>10.3f} us/call   x{r['speedup_vs_python']}")


def _print_gate(report: dict) -> None:
    print(f"gate {report['migration']}:")
    for c in report["checks"]:
        line = f"  {'PASS' if c['passed'] else 'FAIL'}  {c['name']}"
        print(line + (f"  ({c['detail']})" if c["detail"] else ""))
    print("result:", "PASS" if report["passed"] else "FAIL")


def _bridge(args: argparse.Namespace) -> int:
    try:
        m_path, p_path, warnings = bridge.bridge(
            args.python_file,
            args.symbol,
            out_dir=args.out,
            args=args.args.split(",") if args.args else None,
            returns=args.returns,
            force=args.force,
        )
    except bridge.BridgeError as e:
        print(f"bridge: {e}", file=sys.stderr)
        return 1
    print(f"wrote {m_path}\nwrote {p_path}")
    for w in warnings:
        print(f"warning: {w}")
    print(f"next: write the port in {p_path.name}, then `mojo-anything gate {m_path.parent}`")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mojo-anything")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("bridge", help="create a manifest and Mojo stub from a Python function")
    b.add_argument("python_file")
    b.add_argument("symbol")
    b.add_argument(
        "--out", help="directory for the manifest and stub (default: next to the Python file)"
    )
    b.add_argument(
        "--args", help="override argument types, comma-separated, e.g. bytes,u32,f64,list[f64]"
    )
    b.add_argument("--returns", help="override the return type, e.g. u32, f64 or list[f64]")
    b.add_argument("--force", action="store_true", help="overwrite existing files")

    for name, help_ in [
        ("record", "record Python reference behavior"),
        ("verify", "build every FFI x mode variant and replay recorded behavior"),
        ("gate", "definition of done: stub, format, tests, replay, fresh cases, pasted answers"),
        ("bench", "compare latency against the Python reference"),
        ("go", "record, gate, then bench if the gate passes"),
    ]:
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("manifest", help="mojo-anything.toml or its directory")
    args = p.parse_args(argv)

    if args.cmd == "bridge":
        return _bridge(args)

    m = manifest.load(args.manifest)
    if args.cmd in ("record", "go"):
        path = recorder.record(m)
        print(f"recorded {sum(1 for _ in path.open())} cases -> {path}")
    if args.cmd == "verify":
        report = verifier.verify(m)
        _print_verify(report)
        if not report["passed"]:
            return 1
    if args.cmd in ("gate", "go"):
        report = gate.gate(m)
        _print_gate(report)
        if not report["passed"]:
            return 1
    if args.cmd in ("bench", "go"):
        try:
            _print_bench(bench.bench(m))
        except verifier.NotVerified as e:
            print(f"bench refused: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
