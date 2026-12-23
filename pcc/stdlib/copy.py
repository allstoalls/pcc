"""Shallow and deep copies, made by the runtime's own copier."""

from __future__ import annotations

import copy as _native_copy

__all__ = ["Error", "copy", "deepcopy", "replace"]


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
        raise TypeError(f"replace() does not support {cls.__name__} objects")
    return func(obj, **changes)
