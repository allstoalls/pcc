"""A float is written over only when the assignment would have freed it.

``others`` counts the references to the float that the slot holds, without the
one of the slot itself. A pointer without a reference of its own, such as a
borrowed argument, is good only while a counted one keeps the object.

``it_was_the_last``: when ``x = value`` writes into the float that ``x`` holds,
the slot has a reference to it and nobody else has one.
``it_would_be_freed``: the way that makes another float takes the count of this
one to zero there. So every pointer to it that could see the change is one that
would have hung there, and the program cannot have one: it sees what it would
see if the allocator gave the freed block to the new float.

``the_slot_has_the_value``: without an error the slot holds the new value, in
the old float or in a new one, and not in both. ``an_error_changes_nothing``.
``the_reference_goes_once``: when the float stays as it is, the slot gives up
the reference that it had, once, and none that it had not. ``others_keep_it``:
its count is then that of the others.

That a count is the number of the references, that no other thread can take one
from a slot of this activation, that the codegen's flag says whether the slot
has one, where an empty slot may count as one that has, since py_decref(NULL)
does nothing (owned_cells.py), and that a load that sees the count of another thread's release sees
what that did before are premises.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.float_slot_source import Drop, Event, Put, Write, store
from pcc.proof.prelude import And, Both, Eq, Refl, band, bor, cong, monus, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear


def one(flag: Bool) -> Nat:
    if flag:
        return 1
    return 0


def writes(done: list[Event]) -> Bool:
    match done:
        case []:
            return False
        case [Write(), *_]:
            return True
        case [Put(), *rest]:
            return writes(rest)
        case [Drop(), *rest]:
            return writes(rest)


def puts(done: list[Event]) -> Bool:
    match done:
        case []:
            return False
        case [Put(), *_]:
            return True
        case [Write(), *rest]:
            return puts(rest)
        case [Drop(), *rest]:
            return puts(rest)


def drops(done: list[Event]) -> Nat:
    match done:
        case []:
            return 0
        case [Drop(), *rest]:
            return drops(rest) + 1
        case [Put(), *rest]:
            return drops(rest)
        case [Write(), *rest]:
            return drops(rest)


def went_well(said: And[Bool, list[Event]]) -> Bool:
    match said:
        case Both(well, _):
            return well


def did(said: And[Bool, list[Event]]) -> list[Event]:
    match said:
        case Both(_, done):
            return done


def differ(first: Bool, second: Bool) -> Bool:
    if first:
        return not second
    return second


def count(others: Nat, owned: Bool) -> Nat:
    return others + one(owned)


def when_it_writes(
    owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool, alone: Bool, made: Bool,
    wrote: Eq[writes(did(store(owned, some, small, exact, forever, alone, made))), True],
) -> And[Eq[band(owned, alone), True], Eq[band(band(some, exact), not bor(small, forever)), True]]:
    match owned, some, small, exact, forever, alone, made:
        case (True, True, False, True, False, True, _):
            return Both(Refl(), Refl())
        case (True, True, False, True, False, False, True):
            return impossible(wrote)
        case (True, True, False, True, False, False, False):
            return impossible(wrote)
        case (True, True, False, True, True, _, True):
            return impossible(wrote)
        case (True, True, False, True, True, _, False):
            return impossible(wrote)
        case (True, True, False, False, _, _, True):
            return impossible(wrote)
        case (True, True, False, False, _, _, False):
            return impossible(wrote)
        case (True, True, True, _, _, _, True):
            return impossible(wrote)
        case (True, True, True, _, _, _, False):
            return impossible(wrote)
        case (True, False, _, _, _, _, True):
            return impossible(wrote)
        case (True, False, _, _, _, _, False):
            return impossible(wrote)
        case (False, _, _, _, _, _, True):
            return impossible(wrote)
        case (False, _, _, _, _, _, False):
            return impossible(wrote)


def the_last_of(others: Nat, owned: Bool, last: Eq[band(owned, count(others, owned) == 1), True]) -> And[Eq[owned, True], Eq[others, 0]]:
    match owned:
        case True:
            return Both(Refl(), linear(nat_eq_true(others + 1, 1, last)))
        case False:
            return impossible(last)


def it_was_the_last(
    others: Nat, owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool, made: Bool,
    wrote: Eq[writes(did(store(owned, some, small, exact, forever, count(others, owned) == 1, made))), True],
) -> And[Eq[owned, True], Eq[others, 0]]:
    return the_last_of(others, owned, when_it_writes(owned, some, small, exact, forever, count(others, owned) == 1, made, wrote).left)


def dropped(owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool) -> Eq[
    drops(did(store(owned, some, small, exact, forever, False, True))), one(owned)]:
    """The way that makes another float gives up what the slot had."""
    match owned, some, small, exact, forever:
        case (True, True, False, True, False):
            return Refl()
        case (True, True, False, True, True):
            return Refl()
        case (True, True, False, False, _):
            return Refl()
        case (True, True, True, _, _):
            return Refl()
        case (True, False, _, _, _):
            return Refl()
        case (False, _, _, _, _):
            return Refl()


def nothing_is_left(others: Nat, owned: Bool, none: Eq[others, 0]) -> Eq[monus(count(others, owned), one(owned)), 0]:
    match owned:
        case True:
            return none
        case False:
            return none


def it_would_be_freed(
    others: Nat, owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool, made: Bool,
    wrote: Eq[writes(did(store(owned, some, small, exact, forever, count(others, owned) == 1, made))), True],
) -> Eq[monus(count(others, owned), drops(did(store(owned, some, small, exact, forever, False, True)))), 0]:
    return trans(cong(lambda gone: monus(count(others, owned), gone), dropped(owned, some, small, exact, forever)),
                 nothing_is_left(others, owned, it_was_the_last(others, owned, some, small, exact, forever, made, wrote).right))


def the_slot_has_the_value(owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool, alone: Bool, made: Bool) -> Eq[
    differ(writes(did(store(owned, some, small, exact, forever, alone, made))), puts(did(store(owned, some, small, exact, forever, alone, made)))),
    went_well(store(owned, some, small, exact, forever, alone, made))]:
    match owned, some, small, exact, forever, alone, made:
        case (True, True, False, True, False, True, _):
            return Refl()
        case (True, True, False, True, False, False, True):
            return Refl()
        case (True, True, False, True, False, False, False):
            return Refl()
        case (True, True, False, True, True, _, True):
            return Refl()
        case (True, True, False, True, True, _, False):
            return Refl()
        case (True, True, False, False, _, _, True):
            return Refl()
        case (True, True, False, False, _, _, False):
            return Refl()
        case (True, True, True, _, _, _, True):
            return Refl()
        case (True, True, True, _, _, _, False):
            return Refl()
        case (True, False, _, _, _, _, True):
            return Refl()
        case (True, False, _, _, _, _, False):
            return Refl()
        case (False, _, _, _, _, _, True):
            return Refl()
        case (False, _, _, _, _, _, False):
            return Refl()


def an_error_changes_nothing(
    owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool, alone: Bool, made: Bool,
    failed: Eq[went_well(store(owned, some, small, exact, forever, alone, made)), False],
) -> Eq[did(store(owned, some, small, exact, forever, alone, made)), []]:
    match owned, some, small, exact, forever, alone, made:
        case (True, True, False, True, False, True, _):
            return impossible(failed)
        case (True, True, False, True, False, False, True):
            return impossible(failed)
        case (True, True, False, True, False, False, False):
            return Refl()
        case (True, True, False, True, True, _, True):
            return impossible(failed)
        case (True, True, False, True, True, _, False):
            return Refl()
        case (True, True, False, False, _, _, True):
            return impossible(failed)
        case (True, True, False, False, _, _, False):
            return Refl()
        case (True, True, True, _, _, _, True):
            return impossible(failed)
        case (True, True, True, _, _, _, False):
            return Refl()
        case (True, False, _, _, _, _, True):
            return impossible(failed)
        case (True, False, _, _, _, _, False):
            return Refl()
        case (False, _, _, _, _, _, True):
            return impossible(failed)
        case (False, _, _, _, _, _, False):
            return Refl()


def the_reference_goes_once(
    owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool, alone: Bool, made: Bool,
    another: Eq[puts(did(store(owned, some, small, exact, forever, alone, made))), True],
) -> Eq[drops(did(store(owned, some, small, exact, forever, alone, made))), one(owned)]:
    match owned, some, small, exact, forever, alone, made:
        case (True, True, False, True, False, True, _):
            return impossible(another)
        case (True, True, False, True, False, False, True):
            return Refl()
        case (True, True, False, True, False, False, False):
            return impossible(another)
        case (True, True, False, True, True, _, True):
            return Refl()
        case (True, True, False, True, True, _, False):
            return impossible(another)
        case (True, True, False, False, _, _, True):
            return Refl()
        case (True, True, False, False, _, _, False):
            return impossible(another)
        case (True, True, True, _, _, _, True):
            return Refl()
        case (True, True, True, _, _, _, False):
            return impossible(another)
        case (True, False, _, _, _, _, True):
            return Refl()
        case (True, False, _, _, _, _, False):
            return impossible(another)
        case (False, _, _, _, _, _, True):
            return Refl()
        case (False, _, _, _, _, _, False):
            return impossible(another)


def back(others: Nat, owned: Bool) -> Eq[monus(count(others, owned), one(owned)), others]:
    match owned:
        case True:
            return Refl()
        case False:
            return Refl()


def others_keep_it(
    others: Nat, owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool, alone: Bool, made: Bool,
    another: Eq[puts(did(store(owned, some, small, exact, forever, alone, made))), True],
) -> Eq[monus(count(others, owned), drops(did(store(owned, some, small, exact, forever, alone, made)))), others]:
    return trans(cong(lambda gone: monus(count(others, owned), gone), the_reference_goes_once(owned, some, small, exact, forever, alone, made, another)),
                 back(others, owned))
