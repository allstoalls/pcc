"""An answer about immutable words that is kept with them does not have to be asked for again.

A function's signature is a tuple that holds, as its last item, the signature
of the method bound from it, made by the compiler. A binding compares the two
item by item and copies the signature where they differ. Both are tuples of
names, numbers and identities that nothing writes, so the comparison gives the
same answer each time. ``py_class.py`` marks a signature that has been found the
same (``PY_FLAG_TUPLE_BOUND_SIGNATURE``), and ``_bind_compared_signature`` takes
the projection of a marked one without the comparison.

``mark_is_an_answer``: after any number of bindings, a mark means that the
comparison says yes. ``same_method``: so each binding gives what the comparison
would have given. That a mark is only ever set, and only after a yes, is checked
in the runtime's source (tests/proof/test_compared_once.py); where two threads
bind at once, each sets the same bit.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat


def compared(same: Bool, projection: Nat, copy: Nat) -> Nat:
    """The bound signature of a binding that compares."""
    if same:
        return projection
    return copy


def bound(mark: Bool, same: Bool, projection: Nat, copy: Nat) -> Nat:
    """The bound signature of a binding that looks at the mark first."""
    if mark:
        return projection
    return compared(same, projection, copy)


def marked(mark: Bool, same: Bool) -> Bool:
    """The mark after a binding: a comparison that said yes sets it."""
    if mark:
        return mark
    return same


def after(bindings: Nat, same: Bool) -> Bool:
    """The mark after a number of bindings. A new signature has none."""
    match bindings:
        case 0:
            return False
        case _:
            return marked(after(bindings - 1, same), same)


def never(bindings: Nat) -> Eq[after(bindings, False), False]:
    match bindings:
        case 0:
            return Refl()
        case _:
            return cong(lambda mark: marked(mark, False), never(bindings - 1))


def mark_is_an_answer(bindings: Nat, same: Bool, mark: Eq[after(bindings, same), True]) -> Eq[same, True]:
    match same:
        case True:
            return Refl()
        case False:
            return trans(sym(never(bindings)), mark)


def of_a_mark(mark: Bool, same: Bool, projection: Nat, copy: Nat, answer: Fn[Eq[mark, True], Eq[same, True]]) -> Eq[
    bound(mark, same, projection, copy), compared(same, projection, copy)
]:
    match mark:
        case True:
            return cong(lambda yes: compared(yes, projection, copy), sym(answer(Refl())))
        case False:
            return Refl()


def same_method(bindings: Nat, same: Bool, projection: Nat, copy: Nat) -> Eq[
    bound(after(bindings, same), same, projection, copy), compared(same, projection, copy)
]:
    return of_a_mark(
        after(bindings, same), same, projection, copy, lambda mark: mark_is_an_answer(bindings, same, mark))
