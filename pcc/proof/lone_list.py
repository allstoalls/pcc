"""A process with one thread reads, appends, replaces and pops an item of a list as the ordinary way does.

``pcc_list_item_alone``, ``pcc_list_append_alone``, ``pcc_list_store_alone`` and
``pcc_list_pop_alone`` leave out the lock of the list and the atomic counts.
``item_as_before``, ``appended_as_before``, ``stored_as_before`` and
``popped_as_before``: when they answer, they have done what the ordinary way
does, step by step, and when they do not, they have done nothing, so that goes
on. ``in_the_list`` and ``stored_in_the_list``: an item comes from, and goes to,
only a place that a list has. ``taken_over``: ``pcc_list_append_take`` leaves the
count of the item as it was, since the list has the reference that the caller
had, and the list one longer, on both of its ways. ``step_as_before``, ``subscript_as_before`` and
``assigned_as_before`` follow from it for a loop, for ``o[k]`` and for ``o[k] = v``.

``lone_list_source.py`` has all the ways as the runtime has them. That the
process has one thread while it runs one is ``sole_thread.py``.
"""
from __future__ import annotations

from pcc.proof.lone_list_source import (
    Appended, Down, Event, Longer, Up, append_alone, append_item, append_take, assign, assign_alone, item, item_alone, pop_alone, pop_item, step,
    step_alone, store_alone, store_item, subscript, subscript_alone,
)
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Refl, monus
from pcc.proof.runtime import Bool, Nat, Pi, Type


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has done what the whole one does, or nothing."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Eq[done, []]


def item_as_before(
    address: Bool, listed: Bool, leaving: Bool, negative: Bool, before: Bool, after: Bool, raising: Bool,
    some: Bool, small: Bool, ordinary: Bool, dying: Bool, lasting: Bool, dead: Bool,
) -> right(
    item_alone(address, listed, leaving, negative, before, after, some, small, ordinary, dying, lasting, dead),
    item(leaving, negative, before, after, raising, some, small, ordinary, dying, lasting, dead),
):
    match address, listed, leaving, negative, before, after:
        case (True, True, False, True, False, _):
            match some, small, ordinary, dying, lasting, dead:
                case (True, True, _, _, _, _):
                    return Refl()
                case (False, True, _, _, _, _):
                    return Refl()
                case (False, False, _, _, _, _):
                    return Refl()
                case (True, False, False, _, _, _):
                    return Refl()
                case (True, False, True, True, _, _):
                    return Refl()
                case (True, False, True, False, True, _):
                    return Refl()
                case (True, False, True, False, False, True):
                    return Refl()
                case (True, False, True, False, False, False):
                    return Refl()
        case (True, True, False, False, _, False):
            match some, small, ordinary, dying, lasting, dead:
                case (True, True, _, _, _, _):
                    return Refl()
                case (False, True, _, _, _, _):
                    return Refl()
                case (False, False, _, _, _, _):
                    return Refl()
                case (True, False, False, _, _, _):
                    return Refl()
                case (True, False, True, True, _, _):
                    return Refl()
                case (True, False, True, False, True, _):
                    return Refl()
                case (True, False, True, False, False, True):
                    return Refl()
                case (True, False, True, False, False, False):
                    return Refl()
        case (True, True, False, True, True, _):
            return Refl()
        case (True, True, False, False, _, True):
            return Refl()
        case (True, True, True, _, _, _):
            return Refl()
        case (True, False, _, _, _, _):
            return Refl()
        case (False, _, _, _, _, _):
            return Refl()


def appended_as_before(
    address: Bool, listed: Bool, leaving: Bool, full: Bool, some: Bool, small: Bool, ordinary: Bool, dying: Bool, lasting: Bool, dead: Bool,
) -> right(
    append_alone(address, listed, leaving, full, some, small, ordinary, dying, lasting, dead),
    append_item(leaving, full, some, small, ordinary, dying, lasting, dead),
):
    match some, address, listed, leaving, full:
        case (True, True, True, False, False):
            match small, ordinary, dying, lasting, dead:
                case (True, _, _, _, _):
                    return Refl()
                case (False, False, _, _, _):
                    return Refl()
                case (False, True, True, _, _):
                    return Refl()
                case (False, True, False, True, _):
                    return Refl()
                case (False, True, False, False, True):
                    return Refl()
                case (False, True, False, False, False):
                    return Refl()
        case (True, True, True, False, True):
            return Refl()
        case (True, True, True, True, _):
            return Refl()
        case (True, True, False, _, _):
            return Refl()
        case (True, False, _, _, _):
            return Refl()
        case (False, _, _, _, _):
            return Refl()


def done_by(way: And[Bool, list[Event]]) -> list[Event]:
    match way:
        case Both(_, done):
            return done


def references(done: list[Event], count: Nat) -> Nat:
    """The count of the item after ``done``. An append holds what it appends."""
    match done:
        case []:
            return count
        case [Up(), *rest]:
            return references(rest, count + 1)
        case [Appended(), *rest]:
            return references(rest, count + 1)
        case [Down(), *rest]:
            return references(rest, monus(count, 1))
        case [_, *rest]:
            return references(rest, count)


def longer_by(done: list[Event]) -> Nat:
    match done:
        case []:
            return 0
        case [Longer(), *rest]:
            return longer_by(rest) + 1
        case [Appended(), *rest]:
            return longer_by(rest) + 1
        case [_, *rest]:
            return longer_by(rest)


def taken_over(address: Bool, listed: Bool, leaving: Bool, full: Bool, some: Bool, count: Nat) -> And[
    Eq[references(done_by(append_take(address, listed, leaving, full, some)), count), count],
    Eq[longer_by(done_by(append_take(address, listed, leaving, full, some))), 1],
]:
    match some, address, listed, leaving, full:
        case (True, True, True, False, False):
            return Both(Refl(), Refl())
        case (True, True, True, False, True):
            return Both(Refl(), Refl())
        case (True, True, True, True, _):
            return Both(Refl(), Refl())
        case (True, True, False, _, _):
            return Both(Refl(), Refl())
        case (True, False, _, _, _):
            return Both(Refl(), Refl())
        case (False, _, _, _, _):
            return Both(Refl(), Refl())


def answers(way: And[Bool, list[Event]]) -> Bool:
    match way:
        case Both(said, _):
            return said


def in_the_list(
    address: Bool, listed: Bool, leaving: Bool, before: Bool, after: Bool,
    some: Bool, small: Bool, ordinary: Bool, dying: Bool, lasting: Bool, dead: Bool,
    taken: Eq[answers(item_alone(address, listed, leaving, False, before, after, some, small, ordinary, dying, lasting, dead)), True],
) -> And[Eq[listed, True], Eq[after, False]]:
    """A place from the start that has an item is one of a list, and before its end."""
    match address, listed, leaving, after:
        case (True, True, False, False):
            return Both(Refl(), Refl())
        case (True, True, False, True):
            return not_both(False, taken, Refl())
        case (True, True, True, _):
            return not_both(False, taken, Refl())
        case (True, False, _, _):
            return not_both(False, taken, Refl())
        case (False, _, _, _):
            return not_both(False, taken, Refl())


def step_as_before(taken: Bool, listed: Bool, after: Bool, means: Pi[Eq[taken, True], lambda _: And[Eq[listed, True], Eq[after, False]]]) -> right(
    step_alone(taken), step(listed, after)
):
    if taken:
        match means(Refl()):
            case Both(Refl(), Refl()):
                return Refl()
    return Refl()


def subscript_as_before(taken: Bool, listed: Bool, means: Pi[Eq[taken, True], lambda _: Eq[listed, True]]) -> right(subscript_alone(taken), subscript(listed)):
    if taken:
        match means(Refl()):
            case Refl():
                return Refl()
    return Refl()


def stored_as_before(
    address: Bool, listed: Bool, leaving: Bool, negative: Bool, before: Bool, after: Bool, some: Bool, counted: Bool,
) -> right(store_alone(address, listed, leaving, negative, before, after, some, counted), store_item(negative, before, after)):
    match some, address, listed, leaving, negative, before, after:
        case (True, True, True, False, True, True, _):
            return Refl()
        case (True, True, True, False, True, False, _):
            match counted:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case (True, True, True, False, False, _, True):
            return Refl()
        case (True, True, True, False, False, _, False):
            match counted:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case (True, True, True, True, _, _, _):
            return Refl()
        case (True, True, False, _, _, _, _):
            return Refl()
        case (True, False, _, _, _, _, _):
            return Refl()
        case (False, _, _, _, _, _, _):
            return Refl()


def popped_as_before(
    address: Bool, listed: Bool, leaving: Bool, negative: Bool, before: Bool, after: Bool, some: Bool, inner: Bool,
) -> right(pop_alone(address, listed, leaving, negative, before, after, some, inner), pop_item(negative, before, after, inner)):
    match address, listed, leaving, negative, before, after:
        case (True, True, False, True, True, _):
            return Refl()
        case (True, True, False, True, False, _):
            match some:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case (True, True, False, False, _, True):
            return Refl()
        case (True, True, False, False, _, False):
            match some:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case (True, True, True, _, _, _):
            return Refl()
        case (True, False, _, _, _, _):
            return Refl()
        case (False, _, _, _, _, _):
            return Refl()


def stored_in_the_list(
    address: Bool, listed: Bool, leaving: Bool, before: Bool, after: Bool, some: Bool, counted: Bool,
    taken: Eq[answers(store_alone(address, listed, leaving, False, before, after, some, counted)), True],
) -> And[Eq[listed, True], Eq[after, False]]:
    """A place from the start that gets an item is one of a list, and before its end."""
    match some, address, listed, leaving, after:
        case (True, True, True, False, False):
            return Both(Refl(), Refl())
        case (True, True, True, False, True):
            return not_both(False, taken, Refl())
        case (True, True, True, True, _):
            return not_both(False, taken, Refl())
        case (True, True, False, _, _):
            return not_both(False, taken, Refl())
        case (True, False, _, _, _):
            return not_both(False, taken, Refl())
        case (False, _, _, _, _):
            return not_both(False, taken, Refl())


def assigned_as_before(taken: Bool, listed: Bool, means: Pi[Eq[taken, True], lambda _: Eq[listed, True]]) -> right(assign_alone(taken), assign(listed)):
    if taken:
        match means(Refl()):
            case Refl():
                return Refl()
    return Refl()
