"""Parentheses around what a call names: `(f)(x)`, `(object.f)(x)`, `(C<T>::f)()`.

N4659 [expr.prim.paren]/1: the parentheses change nothing, but [basic.lookup.argdep]/1
finds a name in them without the associated namespaces of the arguments. The call is
read as if they were not there, since a member function has no value of its own.
"""
from pcc.frontends.cpp.parameter_packs import balanced_end

_ACCESS = (".", "->")


def angles_end(tokens, index, half=False):
    """The token after the template arguments whose `<` is at `index`, or None.

    With `half`, it can be a `>>` whose first half ends them.
    """
    depth = 0
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value in ("(", "[", "{"):
            index = balanced_end(tokens, index)
            continue
        if value in (")", "]", "}", ";"):
            return None
        depth += {"<": 1, ">": -1, ">>": -2}.get(value, 0)
        index += 1
        if depth <= 0:
            return index if depth == 0 else index - 1 if half and depth == -1 else None
    return None


def _callee(tokens, start):
    """The first token of the callee, the parentheses around it, its end, and whether it accesses an object."""
    first = start
    while tokens[first].value == "(":
        first += 1
    for first in range(first, start - 1, -1):  # The callee can start with parentheses of its own.
        found = _enclosed(tokens, first, first - start + 1)
        if found is not None:
            return first, first - start + 1, *found
    return None


def _enclosed(tokens, first, count):
    from pcc.frontends.cpp.parser import _KEYWORDS
    index, member, named = first, False, False
    while tokens[index].value != ")":
        token = tokens[index]
        if token.kind == "ID" and token.value not in _KEYWORDS:
            if named:
                return None
            named, index = True, index + 1
        elif token.value == "this" and index == first:
            named, index = True, index + 1
        elif token.value == "<" and named:
            index = angles_end(tokens, index)
            if index is None or tokens[index].value not in (")", ":", "::", "(", "{"):
                return None
        elif token.value in ("(", "[", "{") and named or token.value == "(" and index == first:
            named, index = True, balanced_end(tokens, index)
        elif token.value in _ACCESS and named:
            named, member, index = False, True, index + 1
        elif token.value in (":", "::"):
            named, index = False, index + 1
        elif token.value == "template" and not named:
            index += 1
        else:
            return None
    # Only a name can be the function of a class. Other callees have a value.
    if not named or tokens[index - 1].value in (")", "]", "}", "this") or [
            token.value for token in tokens[index:index + count + 1]] != [")"] * count + ["("]:
        return None
    return index, member


def parse(parser):
    """The expression after the `(` that was taken if it only encloses a callee, or None."""
    cursor = parser.cursor
    tokens = cursor.tokens
    found = _callee(tokens, cursor.position)
    if found is None:
        return None
    first, count, end, member = found
    cursor.tokens, cursor.position = tokens[:end] + tokens[end + count:], first
    try:
        return parser._unary() if member else parser._primary(enclosed=True)
    finally:
        cursor.tokens = tokens
        if cursor.position >= end:
            cursor.position += count
