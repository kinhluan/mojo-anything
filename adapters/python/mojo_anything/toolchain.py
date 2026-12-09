"""Builds a port into a shared library, once per (FFI, build mode)."""

from __future__ import annotations

import functools
import hashlib
import json
import subprocess
import sys
import sysconfig
from pathlib import Path

from . import wrappers
from .manifest import Manifest

# Compiled for every variant. `contract=off` stops `a * b + c` becoming one
# fused multiply-add, which rounds once instead of twice and so differs from
# CPython in the last bit (docs/decisions/0004).
COMMON_FLAGS = ["--fp-mode", "contract=off"]
MODE_FLAGS = {
    "safe": ["-D", "ASSERT=all"],
    "fast": ["-O3", "-D", "ASSERT=none"],
}
# Lines Mojo prints on every run on macOS, unrelated to the port.
NOISE = ("Failed to initialize Crashpad",)


class BuildError(RuntimeError):
    pass


def mojo_bin() -> Path:
    """The `mojo` installed with this environment: never a system-wide one."""
    for d in (sysconfig.get_path("scripts"), str(Path(sys.executable).parent)):
        p = Path(d) / "mojo"
        if p.exists():
            return p
    raise BuildError("`mojo` not found in this environment; run `uv sync`")


@functools.cache
def mojo_version() -> str:
    p = subprocess.run([mojo_bin(), "--version"], check=False, capture_output=True, text=True)
    return p.stdout.strip()


def clean_stderr(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if not ln.startswith(NOISE)).strip()


def mojo(*args: str | Path, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    p = subprocess.run(
        [mojo_bin(), *map(str, args)], check=False, capture_output=True, text=True, cwd=cwd
    )
    p.stderr = clean_stderr(p.stderr)
    return p


def lib_path(m: Manifest, ffi: str, mode: str) -> Path:
    out_dir = m.evidence_dir / "artifacts" / f"{ffi}-{mode}"
    if ffi == "python":
        return out_dir / f"{wrappers.python_module_name(m, mode)}.so"
    return out_dir / ("libport.dylib" if sys.platform == "darwin" else "libport.so")


def build(m: Manifest, ffi: str, mode: str) -> Path:
    """Generate the wrapper and build it with the port. Cached on every input."""
    out = lib_path(m, ffi, mode)
    out.parent.mkdir(parents=True, exist_ok=True)
    if ffi == "python":
        wrapper, source = out.parent / wrappers.PY_WRAPPER, wrappers.render_python(m, mode)
    else:
        wrapper, source = out.parent / wrappers.C_WRAPPER, wrappers.render_c(m)
    wrapper.write_text(source)

    flags = [*COMMON_FLAGS, *MODE_FLAGS[mode]]
    key = hashlib.sha256(
        json.dumps(
            [m.target_file.read_text(), source, flags, mojo_version(), str(m.target_file)]
        ).encode()
    ).hexdigest()
    stamp = out.with_suffix(".stamp")
    if out.exists() and stamp.exists() and stamp.read_text() == key:
        return out

    p = mojo(
        "build",
        *flags,
        "-I",
        m.target_file.parent,
        wrapper,
        "--emit",
        "shared-lib",
        "-o",
        out,
    )
    if p.returncode != 0:
        stamp.unlink(missing_ok=True)
        raise BuildError(f"mojo build failed ({ffi}, {mode}):\n{p.stderr}")
    stamp.write_text(key)
    return out
