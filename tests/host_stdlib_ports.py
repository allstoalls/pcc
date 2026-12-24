"""pcc's ports of CPython modules, run by the host's Python.

``posixpath`` and ``ntpath`` are CPython's files with a few changes, so the
host can execute either of them on every system. A port over ``_posixcall``
runs too, as far as it only checks and converts its arguments: the integer
helpers of the native runtime are replaced here, the system calls are not.
"""
from __future__ import annotations

import importlib.util
import operator
import sys
import warnings
from pathlib import Path
from types import ModuleType

_STDLIB = Path(__file__).resolve().parents[1] / "pcc" / "stdlib"


def _execute(name: str, visible: dict):
    """The module ``name`` of pcc's library, while ``visible`` modules hide
    the host's."""
    spec = importlib.util.spec_from_file_location("pcc_host_" + name, _STDLIB / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    saved = {key: sys.modules.get(key) for key in visible}
    sys.modules.update(visible)
    try:
        spec.loader.exec_module(module)
    finally:
        for key, value in saved.items():
            if value is None:
                del sys.modules[key]
            else:
                sys.modules[key] = value
    return module


def _warnings() -> ModuleType:
    module = ModuleType("_pcc_warn")
    module.warn = lambda category, text: warnings.warn(text, category, 3)
    return module


def load_path_module(name: str):
    visible = {"_pcc_warn": _warnings()}
    visible["genericpath"] = _execute("genericpath", visible)
    return _execute(name, visible)


def _int_to_i64(value: int, overflow: bytearray) -> int:
    if -2 ** 63 <= value < 2 ** 63:
        return value
    overflow[0] = 1
    return 0


def load_call_port(name: str):
    """A module that takes its system calls from ``_posixcall``."""
    calls = _execute("_posixcall", {"_pcc_warn": _warnings()})
    calls.error_pending = lambda: 0
    calls.stack_alloc = bytearray
    calls.store_i32 = lambda memory, offset, value: operator.setitem(memory, offset, value)
    calls.load_i32 = operator.getitem
    calls._index_value = operator.index
    calls._int_to_i64 = _int_to_i64
    visible = {"_posixcall": calls}
    for system in ("_users_darwin", "_users_linux"):
        visible[system] = _execute(system, visible)
    module = _execute(name, visible)
    if hasattr(module, "_structseq"):
        records = _execute("_structseq", {})
        records._storage = dict
        records._dict_keys = list
        records._dict_get_default = lambda mapping, key, default: mapping.get(key, default)
        records._new = lambda cls, fields, hidden: tuple.__new__(cls, fields)
        module._structseq = records
    return module
