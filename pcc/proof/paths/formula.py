"""Points on the sides of a cube.

A formula is built from names with ``~``, ``&`` and ``|``. It is kept as the
set of its alternatives; an alternative is a set of names, each with the sign
``True`` for ``i`` and ``False`` for ``~i``, and none contains another. Two
formulas are equal for the theory exactly if these sets are.

A face is a set of pairs of a name and an end, 0 or 1. It says where a part of
a cube lies; the empty face is the whole cube.
"""

from __future__ import annotations

from itertools import count

ZERO = frozenset()
ONE = frozenset([frozenset()])

_names = count()


def fresh():
    """A name that is used nowhere yet."""
    return next(_names)


def atom(name):
    return frozenset([frozenset([(name, True)])])


def _least(alternatives):
    kept = []
    for one in sorted(alternatives, key=len):
        if not any(other <= one for other in kept):
            kept.append(one)
    return frozenset(kept)


def join(one, other):
    return _least(one | other)


def meet(one, other):
    return _least({left | right for left in one for right in other})


def negate(formula):
    result = ONE
    for alternative in formula:
        result = meet(result, frozenset(frozenset([(name, not sign)]) for name, sign in alternative))
    return result


def substitute(formula, sub):
    """``formula`` where names stand for the formulas in ``sub``."""
    if not any(name in sub for alternative in formula for name, _ in alternative):
        return formula
    result = ZERO
    for alternative in formula:
        part = ONE
        for name, sign in alternative:
            value = sub.get(name)
            if value is None:
                value = atom(name)
            part = meet(part, value if sign else negate(value))
        result = join(result, part)
    return result


def names(formula):
    return {name for alternative in formula for name, _ in alternative}


def both(one, other):
    """The common part of two faces, or ``None`` if there is none."""
    result = one | other
    return None if len({name for name, _ in result}) < len(result) else result


def solutions(formula, end):
    """The faces on which ``formula`` is ``end``; none contains another."""
    if end == 0:
        formula = negate(formula)
    faces = []
    for alternative in formula:
        face = frozenset((name, int(sign)) for name, sign in alternative)
        if len({name for name, _ in face}) == len(face):
            faces.append(face)
    return faces


def moved(face, sub):
    """The faces that ``face`` becomes when names stand for formulas."""
    if not any(name in sub for name, _ in face):
        return [face]
    result = [frozenset()]
    for name, end in face:
        value = sub.get(name)
        parts = [frozenset([(name, end)])] if value is None else solutions(value, end)
        result = [joined for one in result for part in parts if (joined := both(one, part)) is not None]
    return [face for face in result if not any(other < face for other in result)]


def as_substitution(face):
    return {name: ONE if end else ZERO for name, end in face}
