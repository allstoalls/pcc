"""An object is made in a process with one thread on the short way as on the long one.

``pcc_gc_alloc`` first asks ``pcc_allocator_alloc_live_alone`` for a small
object. ``born_as_before``: when that has one, it has done what the long way
does, step by step, and when it has none, it has done nothing, so the long way
goes on. ``place_as_before``: for each size the cell comes from the list that the
long way takes it from. ``a_list``: each such size has a list.

``all_cleared``: nothing of what the cell had is left in the object.
``zeros_fit``: the short way clears two words at a time, and both are in the cell.

``back_as_before``: a cell goes back to the list that the long way gives it to, and
``room_as_before``: as long as that list is not as long as it may be.

``lone_birth_source.py`` has both ways as the runtime has them. That no other
thread sees a cell on its way is ``lone_transaction.py``.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true, not_true
from pcc.proof.finite import each_holds
from pcc.proof.lone_birth_source import Event, born, born_alone, cleared, magazine_class, most, most_small, place, place_back, size_class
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


def all_cleared(size: Nat, small: Eq[size <= 128, True]) -> Eq[size <= cleared(size), True]:
    return each_holds(lambda n: n <= cleared(n), 128, size, small, Refl())


def zeros_fit(size: Nat, small: Eq[size <= 128, True]) -> Eq[cleared(size) <= size_class(size), True]:
    return each_holds(lambda n: cleared(n) <= size_class(n), 128, size, small, Refl())


def back_as_before(size: Nat, small: Eq[size <= 128, True]) -> Eq[place_back(size_class(size)), 8 * magazine_class(size_class(size))]:
    return nat_eq_true(
        place_back(size_class(size)), 8 * magazine_class(size_class(size)),
        each_holds(lambda n: place_back(size_class(n)) == 8 * magazine_class(size_class(n)), 128, size, small, Refl()),
    )


def room_as_before(size: Nat, small: Eq[size <= 128, True]) -> Eq[most(size_class(size)), most_small()]:
    return nat_eq_true(
        most(size_class(size)), most_small(), each_holds(lambda n: most(size_class(n)) == most_small(), 128, size, small, Refl()),
    )
