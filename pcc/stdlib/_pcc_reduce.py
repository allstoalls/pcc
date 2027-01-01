"""pcc.stdlib._pcc_reduce - object.__reduce_ex__() and object.__getstate__().

CPython answers both in C, with the help of copyreg. The runtime calls these
functions for a program that holds this module; pickle also calls
object_reduce() for the builtin objects that have no __reduce_ex__ in pcc.
"""
from __future__ import annotations

import copyreg
import operator
from types import BuiltinFunctionType, GeneratorType, MethodType, ModuleType

_NoValue = object()


def _type_name(cls):
    module = cls.__module__
    if module in (None, "builtins", "__main__"):
        return cls.__qualname__
    return f"{module}.{cls.__qualname__}"


# The builtin types whose value protocols 0 and 1 hand to _reconstructor().
_VALUE_TYPES = (int, float, complex, str, bytes, tuple, list, dict)


def _cannot_pickle(obj):
    return TypeError(f"cannot pickle {_type_name(type(obj))!r} object")


def _defines_getstate(cls):
    found = getattr(cls, "__getstate__", None)
    return found is not None and found is not getattr(object, "__getstate__", None)


def object_getstate(obj):
    """object.__getstate__(): the instance dict, with the filled slots when
    there are any, or None."""
    state = getattr(obj, "__dict__", None) or None
    slots = {}
    for name in copyreg._slotnames(type(obj)):
        value = getattr(obj, name, _NoValue)
        if value is not _NoValue:
            slots[name] = value
    if slots:
        return state, slots
    return state


def object_state(obj):
    """The state of ``obj`` by its class's own __getstate__ or object's."""
    if _defines_getstate(type(obj)):
        return obj.__getstate__()
    return object_getstate(obj)


def _has_state(obj):
    """Whether an instance's contents are all in its dict and its slots."""
    cls = type(obj)
    if cls is object or getattr(obj, "__dict__", _NoValue) is not _NoValue:
        return True
    for base in cls.__mro__:
        if "__slots__" in base.__dict__:
            return True
    return False


def _reduce_exception(obj):
    cls = type(obj)
    args = obj.args
    state = getattr(obj, "__dict__", None) or None
    if isinstance(obj, OSError):
        if len(args) == 2 and obj.filename is not None:
            args = (args[0], args[1], obj.filename)
            if obj.filename2 is not None:
                args = (args[0], args[1], args[2], None, obj.filename2)
    elif isinstance(obj, ImportError):
        named = dict(state) if state else {}
        for name in ("name", "path", "name_from"):
            value = getattr(obj, name, None)
            if value is not None:
                named[name] = value
        state = named or None
    elif isinstance(obj, AttributeError):
        state = dict(state) if state else {}
        if obj.name is not None:
            state["name"] = obj.name
        state["args"] = args
    if state is None:
        return cls, args
    return cls, args, state


def _new_arguments(obj):
    """The value of a builtin type that an instance of a subclass of it is
    made from, as __getnewargs__() of that type answers it; or None."""
    if isinstance(obj, int):
        return (int.__index__(obj),)
    if isinstance(obj, str):
        return (str.__str__(obj),)
    if isinstance(obj, float):
        return (float.__float__(obj),)
    if isinstance(obj, complex):
        return (complex(obj.real, obj.imag),)
    if isinstance(obj, bytes):
        return (bytes.__getitem__(obj, slice(None)),)
    if isinstance(obj, tuple):
        return (tuple.__getitem__(obj, slice(None)),)
    return None


def _reduce_by_value(obj):
    """Protocols 0 and 1, as copyreg._reduce_ex()."""
    cls = type(obj)
    base = object
    for base in cls.__mro__:
        if base in _VALUE_TYPES:
            break
    if (base is cls and cls is not object) or (base is object and not _has_state(obj)):
        raise _cannot_pickle(obj)
    value = None if base is object else base(obj)
    args = (cls, base, value)
    if not _defines_getstate(cls) and copyreg._slotnames(cls):
        raise TypeError("a class that defines __slots__ without "
                        "defining __getstate__ cannot be pickled")
    state = object_state(obj)
    if state:
        return copyreg._reconstructor, args, state
    return copyreg._reconstructor, args


# The head of a C object: its count, its tag and flags, and its type.
_HEAD_SIZE = 24
_POINTER_SIZE = 8


def _is_lossy(obj):
    """Whether a C object holds more than its dict, its weak references and
    its slots, which is all that a reduction without arguments keeps."""
    cls = type(obj)
    size = _HEAD_SIZE
    if cls.__dictoffset__:
        size += _POINTER_SIZE
    if cls.__weakrefoffset__:
        size += _POINTER_SIZE
    size += _POINTER_SIZE * len(copyreg._slotnames(cls))
    return cls.__itemsize__ != 0 or cls.__basicsize__ > size


def native_reduce(obj, proto):
    """object.__reduce_ex__(proto) of an instance of a C type that has no
    reduction of its own."""
    if not isinstance(proto, int):
        proto = operator.index(proto)
    if proto < 2:
        return copyreg._reduce_ex(obj, proto)
    if (not isinstance(obj, (list, dict)) and not _defines_getstate(type(obj)) and _is_lossy(obj)
            and getattr(obj, "__getnewargs_ex__", None) is None and getattr(obj, "__getnewargs__", None) is None):
        raise _cannot_pickle(obj)
    return object_reduce(obj, proto, True)


def object_reduce(obj, proto, native=False):
    """object.__reduce_ex__(proto) of an object whose class has no reduction
    of its own; object.__reduce__() is protocol 0."""
    if not isinstance(proto, int):
        proto = operator.index(proto)
    cls = type(obj)
    if obj is Ellipsis:
        return "Ellipsis"
    if obj is NotImplemented:
        return "NotImplemented"
    if isinstance(obj, BuiltinFunctionType):
        owner = getattr(obj, "__self__", None)
        if owner is None or isinstance(owner, ModuleType):
            return obj.__qualname__
        return getattr, (owner, obj.__name__)
    if isinstance(obj, MethodType):
        return getattr, (obj.__self__, obj.__func__.__name__)
    if cls is range:
        return range, (obj.start, obj.stop, obj.step)
    if cls is slice:
        return slice, (obj.start, obj.stop, obj.step)
    if isinstance(obj, BaseException):
        return _reduce_exception(obj)
    if isinstance(obj, (set, frozenset)):
        return cls, (list(obj),), object_state(obj)
    if isinstance(obj, bytearray):
        if proto < 3:
            return cls, (bytes(obj).decode("latin-1"), "latin-1"), object_state(obj)
        return cls, (bytes(obj),), object_state(obj)
    if isinstance(obj, (ModuleType, GeneratorType)):
        raise _cannot_pickle(obj)
    if proto < 2:
        return _reduce_by_value(obj)

    args = None
    kwargs = None
    getnewargs = getattr(obj, "__getnewargs_ex__", _NoValue)
    if getnewargs is not _NoValue:
        found = getnewargs()
        if not isinstance(found, tuple):
            raise TypeError("__getnewargs_ex__ should return a tuple, "
                            f"not '{type(found).__name__}'")
        if len(found) != 2:
            raise ValueError("__getnewargs_ex__ should return a tuple of "
                             f"length 2, not {len(found)}")
        args, kwargs = found
        if not isinstance(args, tuple):
            raise TypeError("first item of the tuple returned by "
                            "__getnewargs_ex__ must be a tuple, "
                            f"not '{type(args).__name__}'")
        if not isinstance(kwargs, dict):
            raise TypeError("second item of the tuple returned by "
                            "__getnewargs_ex__ must be a dict, "
                            f"not '{type(kwargs).__name__}'")
    else:
        getnewargs = getattr(obj, "__getnewargs__", _NoValue)
        if getnewargs is not _NoValue:
            args = getnewargs()
            if not isinstance(args, tuple):
                raise TypeError("__getnewargs__ should return a tuple, "
                                f"not '{type(args).__name__}'")
        else:
            args = _new_arguments(obj)
    if (args is None and not isinstance(obj, (list, dict))
            and not native and not _has_state(obj)):
        raise _cannot_pickle(obj)
    # CPython reads the state before it asks for the items.
    state = object_state(obj)
    listitems = iter(obj) if isinstance(obj, list) else None
    dictitems = iter(obj.items()) if isinstance(obj, dict) else None
    if kwargs:
        return (copyreg.__newobj_ex__, (cls, args, kwargs), state, listitems,
                dictitems)
    return (copyreg.__newobj__, (cls, *(args or ())), state, listitems,
            dictitems)
