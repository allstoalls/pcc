"""Calls of the predeclared functions and of those in `unsafe` (https://go.dev/ref/spec#Built-in_functions)."""
from __future__ import annotations

from . import constants as c
from . import syntax as s
from . import types as t
from .checker import E, has_calls


def call(checker, name, node):
    before, checker.several = checker.several, None
    found = _CALLS[name](checker, node, node.arguments)
    several, checker.several = checker.several, before
    if several is not None and found.op == "builtin":
        found.z = several
    return found


def _count(checker, node, low, high=None):
    have = len(node.arguments)
    if have < low or high is not None and have > high:
        checker.error("%s arguments for %s" % ("not enough" if have < low else "too many", node.function.name), node)


def _all(checker, node):
    """The values of the arguments. One call can give all of them, and the expression keeps that call (`E.z`)."""
    found = checker.values(node.arguments)
    if isinstance(found, E):
        checker.several = found
        return [E("part", type, node.pos, index) for index, type in enumerate(found.type.elements)]
    return found


def _values(checker, node, count):
    found = _all(checker, node)
    if len(found) != count:
        _count(checker, node, count, count)
    return found


def _make(type, node, name, *parts):
    return E("builtin", type, node.pos, name, list(parts))


def _append(checker, node, arguments):
    _count(checker, node, 1)
    given = _all(checker, node)
    first = checker.value(given[0]) if given[0].type is not t.NIL else given[0]
    under = first.type.underlying
    if not isinstance(under, t.SliceType):
        checker.error("invalid argument: %s is not a slice" % t.describe(first.type), node)
    if node.spread:
        rest = given[1]
        if rest.type is not None and rest.type.untyped and rest.type is not t.NIL:
            rest = checker.value(rest)
        if t.is_string(rest.type) and under.element.underlying is t.UINT8:
            return _make(first.type, node, "append string", first, rest)
        if rest.type is t.NIL:
            rest = checker.assign(rest, first.type)
        if not isinstance(rest.type.underlying, t.SliceType) or rest.type.underlying.element is not under.element:
            checker.mismatch(rest, first.type)
        return _make(first.type, node, "append slice", first, rest)
    return _make(first.type, node, "append", first, *[checker.assign(one, under.element) for one in given[1:]])


def _len(checker, node, arguments):
    _count(checker, node, 1, 1)
    name = node.function.name
    x = checker.expression(arguments[0])
    if x.op == "const" and isinstance(x.x, bytes) and name == "len":
        return checker.constant(len(x.x), t.INT, node.pos)
    x = checker.value(x)
    under = x.type.underlying
    if isinstance(under, t.Pointer) and isinstance(under.element.underlying, t.Array):
        length = under.element.underlying.length
    elif isinstance(under, t.Array):
        length = under.length
    else:
        allowed = (t.SliceType, t.Chan) + ((t.Map,) if name == "len" else ())
        if not isinstance(under, allowed) and not (under is t.STRING and name == "len"):
            checker.error("invalid argument: %s for built-in %s" % (t.describe(x.type), name), node)
        return _make(t.INT, node, name, x)
    if has_calls(x):
        return _make(t.INT, node, "after", x, checker.constant(length, t.INT, node.pos))
    return checker.constant(length, t.INT, node.pos)


def _clear(checker, node, arguments):
    x = checker.value(_values(checker, node, 1)[0])
    if not isinstance(x.type.underlying, (t.Map, t.SliceType)):
        checker.error("invalid argument: clear of " + t.describe(x.type), node)
    return _make(t.EMPTY, node, "clear", x)


def _close(checker, node, arguments):
    return _make(t.EMPTY, node, "close", checker.value(_values(checker, node, 1)[0]))


def _complex(checker, node, arguments):
    x, y = checker.matched("+", *_values(checker, node, 2), node)
    if x.op == y.op == "const":
        value = c.Complex(c.real(x.x), c.real(y.x))
        if x.type.untyped:
            return E("const", t.UNTYPED_COMPLEX, node.pos, value)
        return E("const", t.COMPLEX64 if x.type.underlying.size == 4 else t.COMPLEX128, node.pos, value)
    x, y = checker.value(x), checker.value(y)
    if t.group(x.type) != "float":
        checker.error("invalid argument: arguments have type %s, expected floating-point" % t.describe(x.type), node)
    return _make(t.COMPLEX64 if x.type.underlying.size == 4 else t.COMPLEX128, node, "complex", x, y)


def _part(checker, node, arguments):
    name, x = node.function.name, _values(checker, node, 1)[0]
    if x.op == "const" and not isinstance(x.x, (bytes, bool)):
        value = x.x if isinstance(x.x, c.Complex) else c.Complex(x.x, 0)
        value = value.real if name == "real" else value.imaginary
        if x.type.untyped:
            return E("const", t.UNTYPED_FLOAT, node.pos, value)
        return E("const", t.FLOAT32 if x.type.underlying.size == 8 else t.FLOAT64, node.pos, value)
    x = checker.value(x)
    if t.group(x.type) != "complex":
        checker.error("invalid argument: %s is not complex" % t.describe(x.type), node)
    return _make(t.FLOAT32 if x.type.underlying.size == 8 else t.FLOAT64, node, name, x)


def _copy(checker, node, arguments):
    x, y = (checker.value(one) for one in _values(checker, node, 2))
    under, other = x.type.underlying, y.type.underlying
    if not isinstance(under, t.SliceType) or not (
            isinstance(other, t.SliceType) and other.element is under.element
            or other is t.STRING and under.element.underlying is t.UINT8):
        checker.error("invalid argument: copy of %s to %s" % (t.describe(y.type), t.describe(x.type)), node)
    return _make(t.INT, node, "copy", x, y)


def _delete(checker, node, arguments):
    x, key = _values(checker, node, 2)
    x = checker.value(x)
    under = x.type.underlying
    if not isinstance(under, t.Map):
        checker.error("invalid argument: %s is not a map" % t.describe(x.type), node)
    return _make(t.EMPTY, node, "delete", x, checker.assign(key, under.key))


def _size(checker, node):
    """An argument of make, as an int or a wider type."""
    found = checker.expression(node)
    if found.op == "const":
        value = checker.represent(found.x, t.INT if found.type.untyped else found.type, node)
        if not isinstance(value, int) or value < 0:
            checker.error("invalid argument: index must not be negative", node)
        return E("const", t.INT, node.pos, value)
    found = checker.value(found)
    if not t.is_integer(found.type):
        checker.error("cannot convert the size to type int", node)
    return found


def _make_call(checker, node, arguments):
    _count(checker, node, 1, 3)
    type = checker.type(arguments[0])
    under = type.underlying
    if not isinstance(under, (t.SliceType, t.Map, t.Chan)):
        checker.error("invalid argument: cannot make " + t.describe(type), node)
    if isinstance(under, t.SliceType):
        _count(checker, node, 2, 3)
    else:
        _count(checker, node, 1, 2)
    return E("make", type, node.pos, [_size(checker, one) for one in arguments[1:]])


def _extreme(checker, node, arguments):
    _count(checker, node, 1)
    name, given = node.function.name, _all(checker, node)
    x = given[0]
    for other in given[1:]:
        x, _ = checker.matched("<", x, other, node)
    given = [checker.matched("<", one, x, node)[0] for one in given]
    if t.group(x.type) not in ("int", "uint", "float", "string"):
        checker.error("invalid argument: %s cannot be ordered" % t.describe(x.type), node)
    if all(one.op == "const" for one in given):
        best = given[0].x
        for one in given[1:]:
            if c.binary("<", one.x, best, False) == (name == "min") and one.x != best:
                best = one.x
        return E("const", x.type, node.pos, best)
    return _make(x.type, node, name, *given)


def _new(checker, node, arguments):
    _count(checker, node, 1, 1)
    type = checker.type_or_none(arguments[0]) if not isinstance(arguments[0], _VALUES) else None
    if type is not None:
        return E("new", t.pointer(type), node.pos, None)
    x = checker.value(checker.expression(arguments[0]))
    return E("new", t.pointer(x.type), node.pos, x)


_VALUES = (s.Number, s.String, s.Rune, s.Composite, s.FuncLit, s.Call, s.Binary, s.Unary, s.Slice, s.Assert)


def _panic(checker, node, arguments):
    return _make(t.EMPTY, node, "panic", checker.operand(_values(checker, node, 1)[0], t.ANY))


def _print(checker, node, arguments):
    given = [checker.value(one) if one.type is not t.NIL else one for one in _all(checker, node)]
    for index, one in enumerate(given):
        if one.op == "const" and one.type is t.INT and not isinstance(arguments[index], s.Call):
            given[index] = E("const", t.INT64, one.pos, one.x)
    return _make(t.EMPTY, node, node.function.name, *given)


def _recover(checker, node, arguments):
    _count(checker, node, 0, 0)
    checker.function.recovers = True
    return _make(t.ANY, node, "recover")


# unsafe

def _unsafe_add(checker, node, arguments):
    x, count = _values(checker, node, 2)
    return _make(t.POINTER, node, "add", checker.assign(x, t.POINTER), _index(checker, count))


def _index(checker, e):
    if e.op == "const":
        return E("const", t.INT, e.pos, checker.represent(e.x, t.INT, e))
    return checker.value(e)


def _sizeof(checker, node, arguments):
    x = checker.value(_values(checker, node, 1)[0])
    return E("const", t.UINTPTR, node.pos, t.layout(x.type)[0 if node.function.name == "Sizeof" else 1])


def _offsetof(checker, node, arguments):
    written = arguments[0]
    while isinstance(written, s.Paren):
        written = written.x
    if not isinstance(written, s.Selector):
        checker.error("invalid argument: not a selector expression", node)
    x = checker.expression(written)
    offset = 0
    from .lookup import lookup
    base = checker.value(checker.expression(written.x))
    found = lookup(base.type, written.name, checker.package)
    type = base.type.underlying.element if isinstance(base.type.underlying, t.Pointer) else base.type
    for index in found.path:
        under = type.underlying
        if isinstance(under, t.Pointer):
            checker.error("invalid argument: field is embedded via a pointer", node)
        offset += t.layout(type)[2][index]
        type = under.fields[index].type
    assert x.type is type
    return E("const", t.UINTPTR, node.pos, offset)


def _unsafe_slice(checker, node, arguments):
    x, count = _values(checker, node, 2)
    if node.function.name == "String":
        return _make(t.STRING, node, "make string", checker.assign(x, t.pointer(t.UINT8)), _index(checker, count))
    x = checker.value(x)
    return _make(t.slice_of(x.type.underlying.element), node, "make slice", x, _index(checker, count))


def _data(checker, node, arguments):
    x = checker.value(_values(checker, node, 1)[0])
    type = t.UINT8 if node.function.name == "StringData" else x.type.underlying.element
    return _make(t.pointer(type), node, "data", x)


_CALLS = {
    "append": _append, "cap": _len, "len": _len, "clear": _clear, "close": _close, "complex": _complex, "real": _part,
    "imag": _part, "copy": _copy, "delete": _delete, "make": _make_call, "max": _extreme, "min": _extreme, "new": _new,
    "panic": _panic, "print": _print, "println": _print, "recover": _recover, "Add": _unsafe_add, "Sizeof": _sizeof,
    "Alignof": _sizeof, "Offsetof": _offsetof, "Slice": _unsafe_slice, "String": _unsafe_slice, "SliceData": _data,
    "StringData": _data,
}
