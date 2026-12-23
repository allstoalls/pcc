"""pcc.stdlib.operator — the operators as functions."""
from __future__ import annotations

import sys as _native_sys

from pcc.extern import c_obj, c_ptr, extern

_index_c: "extern" = extern("py_obj_index", (c_ptr,), c_obj)
_abs_c: "extern" = extern("py_obj_abs", (c_ptr,), c_obj)


def lt(a, b, /): return a < b
def le(a, b, /): return a <= b
def eq(a, b, /): return a == b
def ne(a, b, /): return a != b
def gt(a, b, /): return a > b
def ge(a, b, /): return a >= b

def not_(a, /): return not a
def truth(a, /): return bool(a)
def is_(a, b, /): return a is b
def is_not(a, b, /): return a is not b
def is_none(a, /): return a is None
def is_not_none(a, /): return a is not None

def abs(a, /):
    # Importing the builtin would bring in the builtins module, and with it
    # the parser that eval() needs.
    if _native_sys.implementation.name != "pcc":
        import operator as host_operator

        return host_operator.abs(a)
    return _abs_c(a)
def add(a, b, /): return a + b
def and_(a, b, /): return a & b
def floordiv(a, b, /): return a // b
def inv(a, /): return ~a
def invert(a, /): return ~a
def lshift(a, b, /): return a << b
def matmul(a, b, /): return a @ b
def mod(a, b, /): return a % b
def mul(a, b, /): return a * b
def neg(a, /): return -a
def or_(a, b, /): return a | b
def pos(a, /): return +a
def pow(a, b, /): return a ** b
def rshift(a, b, /): return a >> b
def sub(a, b, /): return a - b
def truediv(a, b, /): return a / b
def xor(a, b, /): return a ^ b


def index(a, /):
    """Return an exact Python int through the integer-index protocol."""
    if _native_sys.implementation.name != "pcc":
        import operator as host_operator

        return host_operator.index(a)
    return _index_c(a)


def iadd(a, b, /):
    a += b
    return a


def iand(a, b, /):
    a &= b
    return a


def ifloordiv(a, b, /):
    a //= b
    return a


def ilshift(a, b, /):
    a <<= b
    return a


def imatmul(a, b, /):
    a @= b
    return a


def imod(a, b, /):
    a %= b
    return a


def imul(a, b, /):
    a *= b
    return a


def ior(a, b, /):
    a |= b
    return a


def ipow(a, b, /):
    a **= b
    return a


def irshift(a, b, /):
    a >>= b
    return a


def isub(a, b, /):
    a -= b
    return a


def itruediv(a, b, /):
    a /= b
    return a


def ixor(a, b, /):
    a ^= b
    return a


def concat(a, b, /):
    """a + b, for sequences."""
    if not hasattr(a, "__getitem__"):
        raise TypeError("'%s' object can't be concatenated" % type(a).__name__)
    return a + b


def iconcat(a, b, /):
    """a += b, for sequences."""
    if not hasattr(a, "__getitem__"):
        raise TypeError("'%s' object can't be concatenated" % type(a).__name__)
    a += b
    return a


def contains(a, b, /): return b in a
def getitem(a, b, /): return a[b]
def setitem(a, b, c, /): a[b] = c
def delitem(a, b, /): del a[b]


def countOf(a, b, /):
    """The number of items of ``a`` that are, or equal, ``b``."""
    count = 0
    for item in a:
        if item is b or item == b:
            count += 1
    return count


def indexOf(a, b, /):
    """The first index of ``b`` in ``a``."""
    at = 0
    for item in a:
        if item is b or item == b:
            return at
        at += 1
    raise ValueError("sequence.index(x): x not in sequence")


def length_hint(obj, default=0, /):
    """An estimate of the number of items in ``obj``."""
    if not isinstance(default, int):
        raise TypeError("'%s' object cannot be interpreted as an integer" % type(default).__name__)
    kind = type(obj)
    if hasattr(kind, "__len__"):
        return len(obj)
    if not hasattr(kind, "__length_hint__"):
        return default
    try:
        hint = obj.__length_hint__()
    except TypeError:
        return default
    if hint is NotImplemented:
        return default
    if not isinstance(hint, int):
        raise TypeError("%s.__length_hint__() must return an int, not %s" % (kind.__name__, type(hint).__name__))
    if hint < 0:
        raise ValueError("%s.__length_hint__() must return a non-negative int" % kind.__name__)
    return hint


def call(obj, /, *args, **kwargs): return obj(*args, **kwargs)


def itemgetter(item, /, *items):
    if not items:
        def one(obj): return obj[item]
        return one
    every = (item,) + items

    def several(obj): return tuple(obj[i] for i in every)
    return several


def _resolve(obj, path):
    for name in path:
        obj = getattr(obj, name)
    return obj


def attrgetter(attr, /, *attrs):
    for name in (attr,) + attrs:
        if not isinstance(name, str):
            raise TypeError("attribute name must be a string")
    if not attrs:
        path = attr.split(".")

        def one(obj): return _resolve(obj, path)
        return one
    paths = [name.split(".") for name in (attr,) + attrs]

    def several(obj): return tuple(_resolve(obj, path) for path in paths)
    return several


def methodcaller(name, /, *args, **kwargs):
    if not isinstance(name, str):
        raise TypeError("method name must be a string")

    def call_method(obj): return getattr(obj, name)(*args, **kwargs)
    return call_method


__lt__ = lt
__le__ = le
__eq__ = eq
__ne__ = ne
__gt__ = gt
__ge__ = ge
__not__ = not_
__abs__ = abs
__add__ = add
__and__ = and_
__call__ = call
__floordiv__ = floordiv
__index__ = index
__inv__ = inv
__invert__ = invert
__lshift__ = lshift
__matmul__ = matmul
__mod__ = mod
__mul__ = mul
__neg__ = neg
__or__ = or_
__pos__ = pos
__pow__ = pow
__rshift__ = rshift
__sub__ = sub
__truediv__ = truediv
__xor__ = xor
__concat__ = concat
__contains__ = contains
__delitem__ = delitem
__getitem__ = getitem
__setitem__ = setitem
__iadd__ = iadd
__iand__ = iand
__iconcat__ = iconcat
__ifloordiv__ = ifloordiv
__ilshift__ = ilshift
__imatmul__ = imatmul
__imod__ = imod
__imul__ = imul
__ior__ = ior
__ipow__ = ipow
__irshift__ = irshift
__isub__ = isub
__itruediv__ = itruediv
__ixor__ = ixor
