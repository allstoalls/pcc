"""Shallow and deep copies, made by the runtime's own copier."""

from __future__ import annotations

import copy as _native_copy

from pcc.extern import c_obj, extern

__all__ = ["Error", "copy", "deepcopy", "replace"]


_dataclass_replace = extern("py_dataclass_replace_from_dict", (c_obj, c_obj), c_obj)


class Error(Exception):
    pass


error = Error  # backward compatibility


def copy(x):
    """Shallow copy through the compiler's pcc-object runtime primitive."""
    return _native_copy.copy(x)


def deepcopy(x, memo=None):
    """Recursive copy through the pcc runtime's memoizing primitive."""
    return _native_copy.deepcopy(x, memo)


def replace(obj, /, **changes):
    """Return a new object of obj's type with the fields in changes replaced."""
    cls = obj.__class__
    func = getattr(cls, "__replace__", None)
    if func is None:
        if getattr(cls, "__pcc_dataclass_fields__", None) is not None:
            # A compiled dataclass; its class has no __replace__ of its own.
            return _dataclass_replace(obj, changes)
        raise TypeError(f"replace() does not support {cls.__name__} objects")
    return func(obj, **changes)
