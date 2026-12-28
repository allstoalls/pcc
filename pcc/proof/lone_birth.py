"""An object is made in a process with one thread on the short way as on the long one.

``pcc_gc_alloc`` first asks ``pcc_allocator_alloc_live_alone`` for a small
object. ``born_as_before``: when that has one, it has done what the long way
does, step by step, and when it has none, it has done nothing, so the long way
goes on. ``place_as_before``: for each size the cell comes from the list that the
long way takes it from. ``a_list``: each such size has a list.

``zeros_fit``: the short way clears two words at a time, and both are in the cell.

``lone_birth_source.py`` has both ways as the runtime has them. That no other
thread sees a cell on its way is ``lone_transaction.py``.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true, not_true
from pcc.proof.finite import each, each_holds
from pcc.proof.lone_birth_source import Event, born, born_alone, magazine_class, place, size_class
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, Type


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has done what the whole one does, or nothing."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Eq[done, []]


def born_as_before(small: Bool, magazine: Bool, traced: Bool, filled: Bool, compact: Bool) -> right(
    born_alone(small, magazine, traced, filled, compact), born(traced, compact)
):
    if small:
        if magazine:
            if traced:
                return Refl()
            if filled:
                if compact:
                    return Refl()
                return Refl()
            return Refl()
        return Refl()
    return Refl()


def place_as_before(size: Nat, small: Eq[size <= 128, True]) -> Eq[place(size), 8 * magazine_class(size_class(size))]:
    return nat_eq_true(
        place(size), 8 * magazine_class(size_class(size)),
        each_holds(lambda n: place(n) == 8 * magazine_class(size_class(n)), 128, size, small, Refl()),
    )


def a_list(size: Nat, small: Eq[size <= 128, True]) -> Eq[size_class(size) == 0, False]:
    return not_true(size_class(size) == 0, each_holds(lambda n: not (size_class(n) == 0), 128, size, small, Refl()))


def zeros_fit(size: Nat, small: Eq[size <= 128, True], pair: Nat, few: Eq[pair <= 7, True]) -> Eq[
        True if size <= 16 * pair else 16 * pair + 16 <= size_class(size), True]:
    """A pair of words that begins before the end of an object ends in its cell."""
    fits = each_holds(
        lambda j: each(lambda n: True if n <= 16 * j else 16 * j + 16 <= size_class(n), 128), 7, pair, few, Refl(),
    )
    return each_holds(lambda n: True if n <= 16 * pair else 16 * pair + 16 <= size_class(n), 128, size, small, fits)
