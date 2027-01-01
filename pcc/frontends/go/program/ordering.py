"""Which parts of expressions are found first.

The language orders calls, received values, `&&` and `||` among themselves, and leaves open when variables are read.
Programs rely on what the official compiler does: `return id, parse(&id)` gives what `parse` has put into `id`. The rules
here are those of its `walk/order.go`: the results of calls and of most built-in functions, received values, `&&` and `||`,
slices, type assertions, conversions to []byte and []rune, and map literals are found first, and everything else is read
when it is needed, after the last call."""
from __future__ import annotations

from . import types as t
from .checker import E, addressable
from .values import direct

_EFFECTS = frozenset(("append", "append slice", "append string", "clear", "close", "copy", "delete", "panic", "print",
                      "println", "recover"))
_LATE = frozenset(("add", "make slice", "make string", "data"))
_PLAIN = frozenset(("const", "local", "global", "nil", "function", "literal", "part", "old", "variable"))


def acts(e):
    """Whether finding the expression can change what other expressions read."""
    if isinstance(e, (list, tuple)):
        return any(map(acts, e))
    if not isinstance(e, E) or e.op in _PLAIN:
        return False
    if e.op in ("call", "receive") or e.op == "builtin" and (e.x in _EFFECTS or e.z is not None):
        return True
    return acts(e.x) or acts(e.y) or acts(e.z)


def early(e, found):
    """Add what comes first in an expression as (expression, whether it can change what others read)."""
    if isinstance(e, (list, tuple)):
        for one in e:
            early(one, found)
        return
    if not isinstance(e, E):
        return
    op = e.op
    if op in _PLAIN:
        return
    if op in ("call", "receive"):
        found.append((e, True))
        return
    if op in ("logic", "make") or op == "builtin" and e.x not in _LATE or op == "new" and e.x is not None or (
            op == "composite" and isinstance(e.type.underlying, t.Map)):
        found.append((e, acts(e)))  # These put their own parts in order.
        return
    early(e.x, found)
    early(e.y, found)
    early(e.z, found)
    if op == "slice" or op == "assert" and not direct(e.type) or (
            op == "text" and isinstance(e.type.underlying, t.SliceType)):
        found.append((e, False))
    elif op == "interface":
        if not isinstance(e.x.type.underlying, t.Interface) and not direct(e.x.type) and _by_address(e.x.type):
            _apart(e.x, found)
    elif op == "compare" and isinstance(e.x.type.underlying, (t.Struct, t.Array)):
        _apart(e.x, found)
        _apart(e.y, found)


def _apart(e, found):
    """A value whose address is needed gets a copy if it is no variable."""
    if e.op not in _PLAIN and not addressable(e) and not (found and found[-1][0] is e):
        found.append((e, False))


def _by_address(type):
    """Whether a value of the type goes into an interface by its address, and not as a number, a string or a slice."""
    size, align, _, pointers = t.layout(type)
    if size == align and (size == 2 or size in (4, 8) and not pointers):
        return False
    under = type.underlying
    while isinstance(under, t.Struct) and len(under.fields) == 1 or isinstance(under, t.Array) and under.length == 1:
        under = (under.fields[0].type if isinstance(under, t.Struct) else under.element).underlying
    return under is not t.STRING and not isinstance(under, t.SliceType)
