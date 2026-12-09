"""Replay worker, run in a child process.

A Mojo assertion (safe build) or a segfault (fast build) aborts the whole
process. Running the native code here keeps the harness alive, so a crash
becomes evidence instead of killing verification.

Usage: python -m mojo_anything._replay <manifest> <ffi> <lib> <cases.jsonl>
Writes one JSON result per case to stdout, flushed as it goes, so the parent
knows which case was running when a crash happened. Mojo prints its own abort
and assertion messages to stdout too, so result lines carry MARKER.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import ffi, manifest, recorder

# Printable on purpose: str.splitlines() treats \x1c-\x1e as line breaks.
MARKER = "@@mojo-anything@@ "


def main() -> None:
    m = manifest.load(sys.argv[1])
    call = ffi.bind(m, sys.argv[2], Path(sys.argv[3]))
    for case in recorder.read_cases(Path(sys.argv[4])):
        if "error" in case:
            continue
        args = [recorder.decode(a) for a in case["args"]]
        try:
            result = recorder.normalize_result(call(*args), m.returns)
        except Exception as e:  # noqa: BLE001 - reported as this case's result
            result = {"raised": f"{type(e).__name__}: {e}"}
        print(MARKER + json.dumps({"case": case["case"], "result": result}), flush=True)


if __name__ == "__main__":
    main()
