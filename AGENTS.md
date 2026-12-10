# AGENTS.md

Instructions for coding agents working in this repository.

## What this repo is

A harness that accepts a Mojo port of a Python function only when the port
reproduces the Python function's recorded behavior, through two FFIs and two
build modes. The Python function is the reference. When migrating, your job
is to write the Mojo side; the harness decides whether it is correct.

## Setup and commands

```bash
uv sync                                   # Python deps + pinned Mojo 1.2.0
uv run mojo-anything bridge <file.py> <function> [--args bytes,u32] [--returns u32]
uv run mojo-anything gate <unit-dir>      # definition of done
uv run mojo-anything go <unit-dir>        # record -> gate -> bench
uv run mojo-anything verify <unit-dir>    # build + replay only
uv run pytest -q                          # tests of the harness itself (parallel)
uv run ruff format . && uv run ruff check --fix .
```

Never call a system `mojo`; the harness uses the one in `.venv`.

## Adding a migration unit

1. Create `examples/<name>/<name>.py` with type hints (`bytes`, `list[float]`, `int`, `float`).
2. Run `uv run mojo-anything bridge examples/<name>/<name>.py <function>`, narrowing
   `int` with `--args`/`--returns` to its real range.
3. Replace the stub body in `<name>.mojo`. Keep the generated signature. Do not
   write `@export`, `ctypes` or `PythonObject` code: the harness generates both
   wrappers.
4. Run `uv run mojo-anything go examples/<name>`.
5. On FAIL, read `.mojo-anything/<id>/verification/gate.json` for the failing check,
   `counterexamples.jsonl` for mismatches (args and results are hex-encoded),
   and the `detail` of a crashed variant in `report.json`. Fix the port, rerun.

## Mojo 1.2.0 notes

- `UnsafePointer` is deprecated; use `Pointer[T, ImmutAnyOrigin]` and
  `p[unsafe_offset=i]`.
- `List` is not implicitly copyable. Return it with `out^`.
- Integer arithmetic wraps silently. Python's `int` does not. Reduce or widen
  exactly where the reference would need to.
- Floats are compared bit for bit. Write the same operations in the same order as
  the reference; algebraically equal rewrites fail.
- `abort` and assertion messages go to stdout, not stderr.

## Rules

- Do not edit the Python reference or the recorded corpus to make a port pass.
  If you believe the reference is wrong, stop and say so.
- Do not lower `verification.cases`, drop a build mode or an FFI, or remove edge
  cases to make a port pass.
- A port must pass in every variant. Passing in `fast` but crashing in `safe`
  means it reads out of bounds: fix the code, do not remove `safe`.
- Do not set `require_zero_mismatches = false`, or raise `float_max_ulps`, to make a
  port pass. A tolerance is the user's decision, for ports that call `exp`, `log` or
  `pow`, whose last bit may differ from CPython's libm.
- Do not write recorded results into the port, special-case recorded inputs, or
  build lookup tables from the corpus. `gate` checks for this, and doing it is a
  failed port even if it slips past the checks.
- Do not report speedups unless verification passed; `bench` refuses otherwise.

## Definition of done

- `uv run mojo-anything gate <unit>` prints `result: PASS`.
- `uv run pytest -q` passes.
- When changing the harness, every fixture in `fixtures/` must still be refused;
  add a fixture and a test for any new kind of fault you handle.
