# Architecture

How the harness is put together today. The decision records in
[decisions/](decisions/) explain why; this page explains what runs where and
which files a change touches. Keep it in step with the code.

## Modules

All harness code is in `adapters/python/mojo_anything/`, one Python process
plus one child process per replay.

```mermaid
flowchart TD
    CLI[cli] --> BR[bridge]
    CLI --> REC[recorder]
    CLI --> GATE[gate]
    CLI --> BENCH[bench]
    GATE --> VER[verifier]
    BENCH -->|require_passed| VER
    VER --> TC[toolchain]
    TC --> WR[wrappers]
    VER -->|subprocess| RP[_replay]
    RP --> FFI[ffi]
    BENCH --> FFI
    REC & VER & GATE & BENCH & BR -.-> MAN[manifest]
```

| Module | Role |
| --- | --- |
| `manifest` | Loads `mojo-anything.toml` into a frozen `Manifest`. Owns the supported types, build modes, FFIs and the evidence paths. |
| `bridge` | Reads the Python function's type hints with `ast` (never imports it) and writes the manifest and a Mojo stub that aborts with `STUB_MARKER`. |
| `recorder` | Imports and calls the Python reference. Generates inputs (edge values one argument at a time, then seeded random cases), encodes them exactly and writes the corpus. |
| `wrappers` | Renders the two generated Mojo files: `_ma_c.mojo` (`@export` C ABI) and `_ma_py.mojo` (a CPython extension module). The port never sees either. |
| `toolchain` | Finds the pinned `mojo` in `.venv`, builds one shared library per (FFI, mode), and caches it. |
| `ffi` | Loads a built library and returns a Python callable: `ctypes` for `c`, `ExtensionFileLoader` for `python`. |
| `_replay` | Child-process entry point. Calls the port on every case and prints one marked JSON line per result. |
| `verifier` | Builds each variant, runs `_replay`, compares results, writes `report.json` and `counterexamples.jsonl`. |
| `gate` | Definition of done: stub, format, Mojo tests, recorded replay, fresh cases, pasted answers. Writes `gate.json`. |
| `bench` | Times the reference and every variant, only after a current, passing verification. |

## One run of `go`

1. `recorder.record` calls the Python reference on every input and writes
   `behavior/recorded-cases.jsonl`. A case where the reference raises is
   recorded as `{"error": "<type>"}` and skipped by replay.
2. `gate` runs the static checks, then `verifier.verify`. For each of the four
   variants (`c`/`python` × `safe`/`fast`) the verifier:
   - asks `toolchain.build` for the library, which renders the wrapper and runs
     `mojo build --emit shared-lib`, unless the build stamp still matches;
   - runs `python -m mojo_anything._replay` in a child process;
   - compares each result line with the recorded one through `results_match`.
3. `gate` records a second corpus with a different seed and no edge cases
   (`behavior/gate-fresh-cases.jsonl`) and replays it the same way. A port
   that memorised the first corpus fails here.
4. `bench` checks the verification report's fingerprint, then times calls.

## The process boundary

The port is native code. In `safe` an out-of-bounds read aborts; in `fast` it
may segfault. Both kill the process, so the port runs only in the `_replay`
child, never in the harness.

- `_replay` prints `@@mojo-anything@@ {"case": n, "result": ...}` and flushes
  after every case. Mojo writes its own `abort` and assertion messages to
  stdout as well, so the parent keeps only lines with the marker and treats
  the rest as diagnostics.
- The parent splits stdout on `\n` only. `str.splitlines()` also breaks on
  `\x1c`–`\x1e`, which once made every result line disappear and every port
  pass (decision 0003).
- A non-zero exit is a crash. The first case without a result is reported as
  the crashing case.
- A zero exit with any case missing is also a failure ("replay ended early").
  A port that calls `exit(0)` cannot pass by ending replay early.

## Data formats

Everything is JSON, and every value round-trips exactly:

| Python value | Encoded as |
| --- | --- |
| `int` | JSON number (Python ints are arbitrary precision; no loss) |
| `bytes` | `{"hex": "..."}` |
| `float` | `{"f64": float.hex()}`, which keeps `-0.0`, NaN and infinities |
| `list[float]` | `{"list_f64": [float.hex(), ...]}` |

A corpus line is `{"case": n, "args": [...], "result": ...}`. A
counterexample adds `variant`, `expected` and `actual`.

## Caching and staleness

Two hashes keep old results from being used for new code:

- **Build stamp** (`artifacts/<ffi>-<mode>/*.stamp`): SHA-256 of the port's
  source, the generated wrapper, the compiler flags, the Mojo version and the
  port's path. Any change rebuilds that variant.
- **Verification fingerprint** (`inputs` in `report.json` and `gate.json`):
  SHA-256 of the port and of the recorded corpus, the variant list, the Mojo
  version and `float_max_ulps`. `bench` refuses to run if it no longer
  matches.

Deleting `.mojo-anything/` is always safe; the next run rebuilds and records
again.

## Adding an argument or return type

`list[f64]` (decision 0005) is the worked example. A new type touches, in order:

1. `manifest`: add it to `ARG_TYPES` and/or `RETURN_TYPES`.
2. `bridge`: map the Python hint to it in `HINTS`.
3. `wrappers`: its Mojo type (`mojo_arg`, `mojo_return`) and its conversion in
   both `render_c` and `render_python`. Decide who owns the memory: borrowed
   spans in, owned values out, freed by the side that allocated.
4. `ffi`: the `ctypes` signature and any copy or free for the `c` FFI.
5. `recorder`: edge values (empty, boundaries, specials), random values,
   `encode`, `decode` and `normalize_result`.
6. `verifier`: `results_match`, including whether `float_max_ulps` applies.
7. `gate`: whether its recorded results count as pasted answers.
8. `bench`: how its size is counted in the workload.
9. An example under `examples/`, at least one fixture in `fixtures/` that the
   gate must refuse (an out-of-bounds read is the usual one), tests, and a
   decision record.

## Adding a gate check

Write a function in `gate.py` that returns a `Check(name, passed, detail)` and
add it to `gate()`. Add a fixture that only the new check refuses, and a test
in `tests/test_gate.py` that asserts it fails for that reason and that the
real examples still pass.
