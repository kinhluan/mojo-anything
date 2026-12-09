# 0001. Python harness, Mojo pinned through PyPI

- Status: accepted
- Date: 2026-12-09

## Context

The harness must import the Python reference, run it, and call the compiled
port. zig-anything does this in Python and pins Zig through the `ziglang`
wheel. Modular publishes Mojo as a `mojo` wheel on PyPI (1.2.0: macOS arm64,
manylinux x86_64 and aarch64), so the same approach works without pixi or
conda.

## Decision

- The harness is a Python package in `adapters/python/mojo_anything/`,
  structured like zig-anything's, copied and adapted rather than shared.
- `mojo==1.2.0` is an exact dev dependency. `toolchain.mojo_bin()` uses only the
  `mojo` installed in the running environment and never a system one.
- The Mojo version is part of every build stamp and verification fingerprint:
  a compiler change invalidates earlier evidence.

## Consequences

- `uv sync` is the whole setup on a supported platform.
- No Windows (Mojo has no Windows build), and no Intel Mac.
- Mojo prints a "Failed to initialize Crashpad" line on every macOS run;
  `toolchain.clean_stderr` drops it.
