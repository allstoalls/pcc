"""types.SimpleNamespace, which CPython writes in C (namespaceobject.c), and
the constructor of module objects (moduleobject.c).

They have a module of their own because sys.implementation is a namespace and
the import system makes modules, and neither must bring the rest of _types
into a program.
"""
from __future__ import annotations

from pcc.extern import c_int64, c_obj, c_str, c_void, extern

_thread_ident = extern("py_threading_get_ident", (), c_int64)
_set_class_attribute = extern("py_class_setattr_raw", (c_obj, c_str, c_obj), c_int64)
_add_class_method = extern("py_class_add_method", (c_obj, c_str, c_obj), c_void)
_refuse_weakrefs = extern("py_class_refuse_weakrefs", (c_obj,), c_void)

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


_refuse_weakrefs(SimpleNamespace)


def _module_init(self, *args, **kwargs):
    given = len(args) + len(kwargs)
    if given > 2:
        raise TypeError(f"module() takes at most 2 {'' if args else 'keyword '}arguments ({given} given)")
    if not args and "name" not in kwargs:
        raise TypeError("module() missing required argument 'name' (pos 1)")
    values = [*args, None, None]
    for key in kwargs:
        if key != "name" and key != "doc":
            raise TypeError(f"module() got an unexpected keyword argument {key!r}")
        at = 0 if key == "name" else 1
        if at < len(args):
            raise TypeError(f"argument for module() given by name ({key!r}) and position ({at + 1})")
        values[at] = kwargs[key]
    name = values[0]
    if not isinstance(name, str):
        raise TypeError("module() argument 'name' must be str, not "
                        + ("None" if name is None else type(name).__name__))
    namespace = self.__dict__
    namespace["__name__"] = name
    namespace["__doc__"] = values[1]
    namespace["__package__"] = None
    namespace["__loader__"] = None
    namespace["__spec__"] = None


def _module_parameters(self, name, doc=None):
    """What inspect.signature shows of ``_module_init``."""


_module_init.__wrapped__ = _module_parameters


def give_module_constructor(module_type):
    """Give the class of module objects its ``__init__``."""
    _set_class_attribute(module_type, "__init__", _module_init)
    _add_class_method(module_type, "__init__", _module_init)
