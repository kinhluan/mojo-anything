"""Loads a built port and returns a Python callable, for either FFI."""

from __future__ import annotations

import ctypes
import importlib.machinery
import importlib.util
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .manifest import Manifest

CTYPES = {
    "u8": ctypes.c_uint8,
    "u16": ctypes.c_uint16,
    "u32": ctypes.c_uint32,
    "u64": ctypes.c_uint64,
    "i8": ctypes.c_int8,
    "i16": ctypes.c_int16,
    "i32": ctypes.c_int32,
    "i64": ctypes.c_int64,
    "f64": ctypes.c_double,
}


def _bind_c(m: Manifest, lib_path: Path) -> Callable[..., Any]:
    fn = getattr(ctypes.CDLL(str(lib_path)), f"ma_{m.target_symbol}")
    argtypes: list[Any] = []
    for t in m.args:
        if t == "bytes":
            argtypes += [ctypes.c_char_p, ctypes.c_size_t]  # ptr, len
        else:
            argtypes.append(CTYPES[t])
    fn.argtypes = argtypes
    fn.restype = CTYPES[m.returns]

    def call(*args: Any) -> Any:
        flat: list[Any] = []
        for t, a in zip(m.args, args, strict=True):
            flat += [a, len(a)] if t == "bytes" else [a]
        return fn(*flat)

    return call


def _bind_python(m: Manifest, lib_path: Path) -> Callable[..., Any]:
    name = lib_path.stem
    loader = importlib.machinery.ExtensionFileLoader(name, str(lib_path))
    spec = importlib.util.spec_from_file_location(name, lib_path, loader=loader)
    if spec is None:
        raise ImportError(f"cannot load {lib_path}")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return getattr(module, m.target_symbol)


def bind(m: Manifest, ffi: str, lib_path: Path) -> Callable[..., Any]:
    return _bind_python(m, lib_path) if ffi == "python" else _bind_c(m, lib_path)
