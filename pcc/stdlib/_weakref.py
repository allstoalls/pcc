"""Weak-reference support module, which :mod:`weakref` builds on.

CPython implements this module in C (Modules/_weakref.c and
Objects/weakrefobject.c). ``ref`` is pcc's runtime class of weak references
(pcc/runtime/py/py_weakref_type.py), which also keeps the one of a proxy.
"""

from pcc.extern import c_int64, c_obj, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = ("_remove_dead_weakref", "getweakrefcount", "getweakrefs", "proxy")

_index = extern("py_obj_index", (c_obj,), c_obj)
_reference_type = extern("py_weakref_type", (), c_obj)
_count = extern("py_weakref_count", (c_obj,), c_int64)
_append_refs = extern("py_weakref_refs_of", (c_obj, c_obj), c_int64)
_remove_dead = extern("py_weakref_remove_dead", (c_obj, c_obj), c_obj)
_proxy_types_init = extern("py_weakref_proxy_types_init", (c_obj, c_obj), c_int64)
_proxy_new = extern("py_weakref_proxy_new", (c_obj, c_obj, c_int64), c_obj)
_target = extern("py_weakref_proxy_target", (c_obj,), c_obj)
_proxy_repr = extern("py_weakref_proxy_repr", (c_obj,), c_obj)

ref = ReferenceType = _reference_type()


def getweakrefcount(object, /):
    "Return the number of weak references to 'object'."
    return _count(object)


def getweakrefs(object, /):
    "Return a list of all weak reference objects pointing to 'object'."
    refs = []
    _append_refs(object, refs)
    return refs


def _remove_dead_weakref(dct, key, /):
    """Atomically remove key from dict if its weakref is dead."""
    if not isinstance(dct, dict):
        raise TypeError("_remove_dead_weakref() argument 1 must be dict, not " + type(dct).__name__)
    return _remove_dead(dct, key)


class ProxyType:
    # An operation is done with what the proxy refers to; a binary one also
    # with what a proxy on the other side refers to.

    __slots__ = ()
    __module__ = "weakref"

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create 'weakref." + cls.__name__ + "' instances")

    def __repr__(self):
        return _proxy_repr(self)

    def __str__(self):
        return str(_target(self))

    def __bytes__(self):
        return bytes(_target(self))

    def __getattribute__(self, name):
        return getattr(_target(self), name)

    def __setattr__(self, name, value):
        setattr(_target(self), name, value)

    def __delattr__(self, name):
        delattr(_target(self), name)

    __hash__ = None

    def __lt__(self, other):
        return _target(self) < _target(other)

    def __le__(self, other):
        return _target(self) <= _target(other)

    def __eq__(self, other):
        return _target(self) == _target(other)

    def __ne__(self, other):
        return _target(self) != _target(other)

    def __gt__(self, other):
        return _target(self) > _target(other)

    def __ge__(self, other):
        return _target(self) >= _target(other)

    def __bool__(self):
        return bool(_target(self))

    def __len__(self):
        return len(_target(self))

    def __iter__(self):
        return iter(_target(self))

    def __next__(self):
        target = _target(self)
        if not hasattr(type(target), "__next__"):
            raise TypeError("Weakref proxy referenced a non-iterator '" + type(target).__name__ + "' object")
        return next(target)

    def __reversed__(self):
        return reversed(_target(self))

    def __contains__(self, value):
        return value in _target(self)

    def __getitem__(self, key):
        return _target(self)[_target(key)]

    def __setitem__(self, key, value):
        _target(self)[key] = value

    def __delitem__(self, key):
        del _target(self)[key]

    def __neg__(self):
        return -_target(self)

    def __pos__(self):
        return +_target(self)

    def __abs__(self):
        return abs(_target(self))

    def __invert__(self):
        return ~_target(self)

    def __int__(self):
        return int(_target(self))

    def __float__(self):
        return float(_target(self))

    def __index__(self):
        return _index(_target(self))

    def __add__(self, other):
        return _target(self) + _target(other)

    def __radd__(self, other):
        return _target(other) + _target(self)

    def __iadd__(self, other):
        target = _target(self)
        target += _target(other)
        return target

    def __sub__(self, other):
        return _target(self) - _target(other)

    def __rsub__(self, other):
        return _target(other) - _target(self)

    def __isub__(self, other):
        target = _target(self)
        target -= _target(other)
        return target

    def __mul__(self, other):
        return _target(self) * _target(other)

    def __rmul__(self, other):
        return _target(other) * _target(self)

    def __imul__(self, other):
        target = _target(self)
        target *= _target(other)
        return target

    def __matmul__(self, other):
        return _target(self) @ _target(other)

    def __rmatmul__(self, other):
        return _target(other) @ _target(self)

    def __imatmul__(self, other):
        target = _target(self)
        target @= _target(other)
        return target

    def __truediv__(self, other):
        return _target(self) / _target(other)

    def __rtruediv__(self, other):
        return _target(other) / _target(self)

    def __itruediv__(self, other):
        target = _target(self)
        target /= _target(other)
        return target

    def __floordiv__(self, other):
        return _target(self) // _target(other)

    def __rfloordiv__(self, other):
        return _target(other) // _target(self)

    def __ifloordiv__(self, other):
        target = _target(self)
        target //= _target(other)
        return target

    def __mod__(self, other):
        return _target(self) % _target(other)

    def __rmod__(self, other):
        return _target(other) % _target(self)

    def __imod__(self, other):
        target = _target(self)
        target %= _target(other)
        return target

    def __divmod__(self, other):
        return divmod(_target(self), _target(other))

    def __rdivmod__(self, other):
        return divmod(_target(other), _target(self))

    def __pow__(self, other, modulus=None):
        return pow(_target(self), _target(other), _target(modulus))

    def __rpow__(self, other, modulus=None):
        return pow(_target(other), _target(self), _target(modulus))

    def __ipow__(self, other):
        target = _target(self)
        target **= _target(other)
        return target

    def __lshift__(self, other):
        return _target(self) << _target(other)

    def __rlshift__(self, other):
        return _target(other) << _target(self)

    def __ilshift__(self, other):
        target = _target(self)
        target <<= _target(other)
        return target

    def __rshift__(self, other):
        return _target(self) >> _target(other)

    def __rrshift__(self, other):
        return _target(other) >> _target(self)

    def __irshift__(self, other):
        target = _target(self)
        target >>= _target(other)
        return target

    def __and__(self, other):
        return _target(self) & _target(other)

    def __rand__(self, other):
        return _target(other) & _target(self)

    def __iand__(self, other):
        target = _target(self)
        target &= _target(other)
        return target

    def __xor__(self, other):
        return _target(self) ^ _target(other)

    def __rxor__(self, other):
        return _target(other) ^ _target(self)

    def __ixor__(self, other):
        target = _target(self)
        target ^= _target(other)
        return target

    def __or__(self, other):
        return _target(self) | _target(other)

    def __ror__(self, other):
        return _target(other) | _target(self)

    def __ior__(self, other):
        target = _target(self)
        target |= _target(other)
        return target


def _call(self, *args, **kwargs):
    return _target(self)(*args, **kwargs)


def _callable_members():
    members = {name: value for name, value in vars(ProxyType).items()
               if name not in ("__bytes__", "__reversed__")}
    members["__call__"] = _call
    return members


CallableProxyType = type("CallableProxyType", (), _callable_members())
_proxy_types_init(ProxyType, CallableProxyType)


def proxy(object, callback=None, /):
    """Create a proxy object that weakly references 'object'.

    'callback', if given, is called with a reference to the
    proxy when 'object' is about to be finalized."""
    return _proxy_new(object, callback, callable(object))
