# 0003. Two build modes, replayed in a child process

- Status: accepted
- Date: 2026-12-09

## Context

Mojo bounds-checks `Span` indexing when assertions are on. With
`-D ASSERT=none` an out-of-bounds read returns whatever is in memory. Probe:
a port reading `data[len(data)]` aborts in `safe` with
`Assert Error: index 3 is out of bounds` (exit 133) and returns garbage in
`fast` (exit 0). Mojo's integer arithmetic wraps silently in both modes.

## Decision

- `safe`: `-D ASSERT=all`. `fast`: `-O3 -D ASSERT=none`. Both are required.
- Replay runs in `python -m mojo_anything._replay`, one child per variant, so
  an abort or a segfault becomes evidence (`crashed at case N`) instead of
  killing the harness.
- Mojo writes abort and assertion messages to stdout. Result lines carry a
  printable marker (`@@mojo-anything@@ `), stdout is split on `\n` only, and
  any other line is kept as a diagnostic.
- A variant whose replay answered fewer cases than the corpus fails, even with
  exit status 0 (`replay ended early`).

## Consequences

- `fixtures/adler32_oob.mojo` passes `fast` and fails `safe`, which is the point.
- The marker was first `\x1e...\x1f`. `str.splitlines()` treats `\x1e` as a
  line break, so every result line was dropped, and with no count check four
  variants "passed" having replayed zero cases. Both the marker and the count
  check came out of that bug. `fixtures/adler32_exit.mojo` keeps it fixed.
- Silent integer wrap is caught only by inputs large enough to wrap; see
  `fixtures/adler32_overflow.mojo`.
