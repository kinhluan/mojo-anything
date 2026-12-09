# 0002. The port is a plain Mojo function; both FFI wrappers are generated

- Status: accepted
- Date: 2026-12-09

## Context

Mojo can expose code to Python two ways: an `@export def f(...) abi("C")`
symbol called through `ctypes`, or a CPython extension module built with
`PythonModuleBuilder`. Each has a cost (ctypes call overhead; PythonObject
conversions) and its own boundary bugs. Asking the port to contain either
mixes boundary code with the logic under test.

## Decision

- The port is a typed Mojo function, e.g. `def adler32(data: Span[UInt8,
  ImmutAnyOrigin]) -> UInt32`, in `<name>.mojo`.
- `wrappers.py` generates `_ma_c.mojo` (C ABI, symbol `ma_<symbol>`) and
  `_ma_py.mojo` (module `_ma_<id>_<mode>`, one name per mode so two builds can
  load in one process). Both `import` the port, built with `-I <port dir>`.
- `bytes` in the extension borrows the Python buffer: its address comes from
  `ctypes.cast(c_char_p(obj), c_void_p)` and becomes a `Span` through
  `Pointer(unsafe_from_address=...)`. There is no per-byte copy.
- The manifest's `ffi` list defaults to both; verification runs every
  `ffi × build_mode` variant.

## Consequences

- One port, verified through two boundaries: a bug in either wrapper shows up as
  a disagreement between variants.
- For scalar functions the extension is faster than ctypes (erlang_c:
  0.36 vs 1.08 µs/call on an M-series Mac); for large `bytes` they are close.
- The port's signature is fixed by `bridge`. Changing types means re-bridging.
