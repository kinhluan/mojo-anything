# mojo-anything

**Port Python functions to Mojo, and prove the rewrite still behaves the same.**

A verification harness for Python-to-Mojo migration. The Python function is
the reference. Its Mojo port is accepted only when `gate` passes, and `gate`
refuses ports that only look right: ports that memorised the recorded answers,
read out of bounds, wrap integers silently, or round floats differently. You
or a coding agent write the port. The harness decides whether it is done.

> [!NOTE]
> Early MVP, a sibling of [zig-anything](https://github.com/kinhluan/zig-anything). Pure functions over
> `bytes`, `list[float]`, fixed-width integers and `f64`; three examples. Tested on macOS (Apple
> silicon); CI also runs Ubuntu x86_64. Those, plus Linux aarch64, are the
> platforms Mojo 1.2.0 ships for.
> See [Not yet](#not-yet).
>
> Not to be confused with [ModelTok/mojo-anything](https://github.com/ModelTok/mojo-anything),
> a separate, much broader project (eight source languages, whole-app lifting,
> written in Rust). This one is small, Python-only, and puts its effort into
> the gate.

## Quick start

```bash
uv sync                                  # Python deps + a pinned Mojo 1.2.0 (no system install)
uv run mojo-anything go examples/checksum   # record -> gate -> bench
uv run mojo-anything go examples/erlang     # same, for an f64 function compared bit for bit
uv run mojo-anything go examples/completion # list[float] in and out, compared element by element
```

```text
gate erlang_c:
  PASS  not-a-stub
  PASS  mojo-format
  PASS  mojo-test  (no test_erlang.mojo)
  PASS  recorded-replay
  PASS  fresh-cases
  PASS  no-pasted-answers
result: PASS
bench erlang_c: 454 calls, 0 bytes
  python                    2.602 us/call   x1.0
  mojo-c-safe               1.076 us/call   x2.4
  mojo-c-fast               1.074 us/call   x2.4
  mojo-python-safe          0.360 us/call   x7.2
  mojo-python-fast          0.354 us/call   x7.3
```

Measured on an Apple Silicon Mac. For a function this small, the FFI call
is most of the cost: the CPython extension beats `ctypes` threefold on the
same Mojo code. `adler32` on 3.2 MB of input runs about 20x faster than
Python, through either FFI. Timings vary between runs.

## How it works

```mermaid
flowchart LR
    A[Python function] -->|bridge| B[Mojo stub + manifest]
    A -->|record| C[(recorded corpus)]
    B -->|you write the port| D[port.mojo]
    D -->|build| E["4 variants<br/>ctypes / extension × safe / fast"]
    C --> F{"replay:<br/>bit-exact?"}
    E --> F
    F -->|mismatch or crash| H[counterexamples.jsonl]
    F -->|all match| G{"gate: stub, format,<br/>fresh cases, pasted answers"}
    G -->|PASS| I[bench]
```

Every variant runs in a child process, so a crash or `abort` in the port is
reported as a failed variant instead of taking the harness down.

## Port a Python function to Mojo

```bash
# 1. Manifest + Mojo stub from the Python type hints (nothing is imported or run)
uv run mojo-anything bridge path/to/mod.py my_function --args bytes,u32 --returns u32

# 2. Write the port in path/to/mod.mojo, keeping the generated signature, then
uv run mojo-anything gate path/to/
```

Python `int` maps to `i64` until you narrow it with `--args` / `--returns`.
Narrow it: a loop over an `i64` count can run for ever on random inputs.
`float` maps to `f64`. `bytes` reaches the port as `Span[UInt8, ImmutAnyOrigin]`.
`list[float]` maps to `list[f64]`: an argument is `Span[Float64, ImmutAnyOrigin]`
and a returned list is `List[Float64]`. Return the list with `out^`: `List` is
not implicitly copyable
([ADR 0005](docs/decisions/0005-list-f64.md)).

The port is a plain, typed Mojo function, for example:

```mojo
def adler32(data: Span[UInt8, ImmutAnyOrigin]) -> UInt32:
```

It never touches `ctypes` or `PythonObject`. The harness generates two thin
wrappers that import it, a C ABI export (called through `ctypes`) and a
CPython extension module, and verifies the port through both
([ADR 0002](docs/decisions/0002-pure-port-generated-wrappers.md)).

## Commands

| Command | What it does |
| --- | --- |
| `bridge <file.py> <function>` | Write `mojo-anything.toml` and a typed Mojo stub |
| `record <unit>` | Run the Python reference on edge cases and seeded random inputs; save the results |
| `verify <unit>` | Build every FFI × mode variant and replay every recorded case in a child process |
| `gate <unit>` | The definition of done: the six checks below |
| `bench <unit>` | Time Python against each variant. Refused unless the last verification passed for the current port, cases and compiler |
| `go <unit>` | `record`, then `gate`, then `bench` if the gate passed |

`<unit>` is a `mojo-anything.toml` or the directory that holds it.

## What `gate` checks

| Check | Fails when |
| --- | --- |
| `not-a-stub` | The stub's `abort` from `bridge` is still there |
| `mojo-format` | `mojo format` would change the port |
| `mojo-test` | `test_<port>.mojo`, if present, fails with assertions on |
| `recorded-replay` | Any recorded case differs from Python, crashes, or is never answered, in any of the four variants: `c-safe`, `c-fast`, `python-safe`, `python-fast` |
| `fresh-cases` | Any of 100+ never-recorded inputs differs from Python |
| `no-pasted-answers` | A recorded result appears as a literal in the port but not in the reference. Counts an integer above 0xFFFF, a float with 6+ significant digits, or any such element of a recorded list |

`safe` builds with `-D ASSERT=all`; `fast` with `-O3 -D ASSERT=none`. Both use
`--fp-mode contract=off`, so `a * b + c` is never fused into one rounding
([ADR 0004](docs/decisions/0004-floats-bit-for-bit.md)). Floats match bit for
bit unless the manifest sets `float_max_ulps = N`. That admits finite results
within N units in the last place. A `list[f64]` is compared element by element,
and a different length is a mismatch at any N. NaN still matches only NaN, and
an infinity only itself. The tolerance is recorded in the evidence. A port that passes in
`fast` but traps in `safe` reads out of bounds
([ADR 0003](docs/decisions/0003-safe-and-fast-modes.md)).

Every fault the gate claims to catch has a broken port in [`fixtures/`](fixtures/)
and a test proving it is refused:

| Fixture | Fault | Caught by |
| --- | --- | --- |
| `adler32_swapped.mojo` | Wrong result | `recorded-replay` |
| `adler32_overflow.mojo` | `UInt32` wraps silently; right for every input under ~5,800 bytes | `recorded-replay` (long inputs only) |
| `adler32_oob.mojo` | Reads one byte past the end; results still right | `safe` traps, `fast` passes |
| `adler32_pasted.mojo` | One published answer written in | `no-pasted-answers` |
| `adler32_exit.mojo` | Ends the process cleanly instead of answering | Replay count check |
| `erlang_reordered.mojo` | Algebraically equal float rewrite | `recorded-replay` (last bits differ) |
| `completion_oob.mojo` | Reads one `f64` past the end; results still right | `safe` traps, `fast` passes |
| `completion_pasted.mojo` | One published list element written in | `no-pasted-answers` |
| generated by the test | Lookup table of the whole corpus | `fresh-cases` |

## Evidence

Every run writes to `.mojo-anything/<id>/` next to the manifest (git-ignored):

| Path | Contents |
| --- | --- |
| `behavior/` | Recorded cases, fresh gate cases (JSONL; `bytes` as hex, `f64` and each `list[f64]` element as `float.hex()`) |
| `verification/` | `report.json`, `counterexamples.jsonl`, `gate.json` |
| `artifacts/<ffi>-<mode>/` | Generated wrapper, built library, build stamp |
| `benchmarks/` | `report.json` with environment and timings |

## Development

```bash
uv run pytest -q                                  # harness tests, in parallel (~70 s)
uv run ruff format . && uv run ruff check --fix .  # Python style, also checked by pytest
```

The compiler is the `mojo` wheel pinned in `pyproject.toml`. The harness
never uses a system-wide `mojo`
([ADR 0001](docs/decisions/0001-python-harness-pinned-mojo.md)).

## Layout

| Path | Role |
| --- | --- |
| `adapters/python/mojo_anything/` | Harness: manifest, bridge, recorder, wrappers, toolchain, ffi, verifier, `_replay`, gate, bench, CLI |
| `examples/checksum/` | Adler-32 over `bytes` |
| `examples/erlang/` | Erlang C (M/M/c waiting probability) over `f64`, compared bit for bit |
| `examples/completion/` | Single-machine completion times over `list[float]`, element by element |
| `fixtures/` | Broken ports the gate must refuse |
| `tests/` | Tests of the harness |
| `docs/architecture.md` | Modules, process boundary, data formats, caching, how to add a type or a check |
| `docs/decisions/` | Architecture decision records |
| `AGENTS.md` | Rules for coding agents working here (`CLAUDE.md` points to it) |
| `CONTRIBUTING.md` | How to set up, test and propose changes |
| `.github/workflows/ci.yml` | Tests on Ubuntu x86_64 and macOS arm64 |

## Not yet

Planned roughly in this order:

- NumPy arrays in and out.
- The agent loop (`go --agent`), and `enable` / `disable` / `@accelerate` to
  switch callers over, as in zig-anything.
- `no-leaks` through `--sanitize address`.
- Linux replay of a macOS-built port in Docker.
- Stateful units, `str`, structs; errors raised by the reference are recorded
  but not yet compared (those cases are skipped).
- A performance gate; today a correct but slow port passes.
- Running as an installed package outside this repository.

## License

[MIT](LICENSE), © 2026 Luan Bui. The MIT license covers this harness only.
The Mojo compiler, installed as a development dependency and not
redistributed here, is under Modular's own terms. Check them before
distributing libraries built from your ports.
