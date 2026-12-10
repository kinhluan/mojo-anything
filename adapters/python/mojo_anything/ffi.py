"""Loads a built port and returns a Python callable, for either FFI.

A `list[f64]` argument is a pointer plus a length. A returned list is a
buffer the C wrapper allocated; this module copies it and calls `ma_free_f64`.
"""

from __future__ import annotations

import array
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


def _f64_buffer(values: list[float]) -> tuple[array.array[float], int]:
    """Contiguous doubles, plus one padding element so a one-past read stays mapped.

    The span length passed to the port is `len(values)`, not the buffer length.
    The padding is what `fast` reads when a port indexes one past the end; `safe`
    still traps on the span length (docs/decisions/0005).
    """
    buf = array.array("d", values)
    if values:
        buf.append(0.0)
    return buf, len(values)


def _bind_c(m: Manifest, lib_path: Path) -> Callable[..., Any]:
    lib = ctypes.CDLL(str(lib_path))
    fn = getattr(lib, f"ma_{m.target_symbol}")
    argtypes: list[Any] = []
    for t in m.args:
        if t in ("bytes", "list[f64]"):
            argtypes += [ctypes.c_void_p if t == "list[f64]" else ctypes.c_char_p, ctypes.c_size_t]
        else:
            argtypes.append(CTYPES[t])
    returns_list = m.returns == "list[f64]"
    free = None
    if returns_list:
        argtypes += [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_size_t)]
        fn.restype = None
        free = lib.ma_free_f64
        free.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        free.restype = None
    else:
        fn.restype = CTYPES[m.returns]
    fn.argtypes = argtypes

    def call(*args: Any) -> Any:
        flat: list[Any] = []
        held: list[array.array[float]] = []
        for t, a in zip(m.args, args, strict=True):
            if t == "bytes":
                flat += [a, len(a)]
            elif t == "list[f64]":
                buf, n = _f64_buffer(a)
                held.append(buf)
                addr = buf.buffer_info()[0] if n else 0
                flat += [ctypes.c_void_p(addr), n]
            else:
                flat.append(a)
        if not returns_list:
            return fn(*flat)
        out_ptr = ctypes.c_void_p()
        out_len = ctypes.c_size_t()
        fn(*flat, ctypes.byref(out_ptr), ctypes.byref(out_len))
        n = out_len.value
        try:
            if n == 0:
                return []
            data = ctypes.cast(out_ptr, ctypes.POINTER(ctypes.c_double))
            return [data[i] for i in range(n)]
        finally:
            assert free is not None
            free(out_ptr, n)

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
