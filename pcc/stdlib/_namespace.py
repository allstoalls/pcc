"""types.SimpleNamespace, which CPython writes in C (namespaceobject.c).

It has a module of its own because sys.implementation is one, and sys must not
bring the rest of _types into a program.
"""
from __future__ import annotations

from pcc.extern import c_int64, extern

_thread_ident = extern("py_threading_get_ident", (), c_int64)

_shown = set()  # (id, thread) of the namespaces whose repr is running


class SimpleNamespace:
    """A simple attribute-based namespace."""

    __module__ = "types"
    __hash__ = None

    def __init__(self, *args, **kwargs):
        if len(args) > 1:
            raise TypeError(f"{type(self).__name__} expected at most 1 argument, got {len(args)}")
        if args:
            given = dict(args[0])
            for name in given:
                if not isinstance(name, str):
                    raise TypeError("keywords must be strings")
            self.__dict__.update(given)
        self.__dict__.update(kwargs)

    def __repr__(self):
        name = "namespace" if type(self) is SimpleNamespace else type(self).__name__
        key = id(self), _thread_ident()
        if key in _shown:
            return name + "(...)"
        _shown.add(key)
        try:
            parts = [f"{field}={value!r}" for field, value in self.__dict__.items()
                     if isinstance(field, str) and field]
        finally:
            _shown.discard(key)
        return f"{name}({', '.join(parts)})"

    def __eq__(self, other):
        if isinstance(self, SimpleNamespace) and isinstance(other, SimpleNamespace):
            return self.__dict__ == other.__dict__
        return NotImplemented

    def __reduce__(self):
        return type(self), (), self.__dict__

    def __replace__(self, /, **changes):
        result = type(self)()
        result.__dict__.update(self.__dict__)
        result.__dict__.update(changes)
        return result
