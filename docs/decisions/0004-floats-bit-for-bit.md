# 0004. Floats are compared bit for bit, with FMA contraction off

- Status: accepted
- Date: 2026-12-09

## Context

Numerical kernels (queueing bounds, makespan, fitness functions) return
`float`. CPython rounds after every operation. LLVM may contract `a * b + c`
into one fused multiply-add, which rounds once and can differ in the last bit.
Bit-identical results are possible only if the port performs the same IEEE
operations in the same order.

## Decision

- `f64` results are recorded as `float.hex()` and compared exactly: NaN matches
  NaN, `-0.0` does not match `0.0`.
- Every build uses `--fp-mode contract=off`.
- Random `f64` inputs mix small ranges, wide exponents and arbitrary bit
  patterns; edges include ±0, ±inf, NaN, the smallest subnormal and normal, and
  the largest finite value.
- Opt-in tolerance: `float_max_ulps = N` in `[verification]` (default 0).
  Distance is measured on the doubles' bit patterns mapped onto one ordered
  line (`verifier.ulp_distance`), so -0.0 and +0.0 are 0 apart and the scale
  never jumps at the sign. NaN matches only NaN and an infinity only itself,
  whatever N is. N is part of the verification fingerprint.

## Consequences

- `examples/erlang` matches bit for bit through every variant.
- `fixtures/erlang_reordered.mojo` (B ← 1/(k/(aB) + 1) instead of
  aB/(k + aB)) is refused, though equal in real arithmetic.
- Ports calling transcendental functions (`exp`, `log`, `pow`) may differ from
  CPython's libm in the last bit; set a small `float_max_ulps` for those.
- A tolerance does not rescue a different formula: at N = 64,
  `erlang_reordered.mojo` still fails, because a few cases differ by far
  more than 64 ULP (`tests/test_ulps.py`).
