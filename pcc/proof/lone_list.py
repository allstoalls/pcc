"""A process with one thread reads and appends an item of a list as the ordinary way does.

``pcc_list_item_alone`` and ``pcc_list_append_alone`` leave out the lock of the
list and the atomic counts. ``item_as_before`` and ``appended_as_before``: when
they answer, they have done what the ordinary way does, step by step, and when
they do not, they have done nothing, so that goes on. ``in_the_list``: an item
comes only from a place that a list has. ``step_as_before`` and
``subscript_as_before`` follow from it for a loop and for ``o[k]``.

``lone_list_source.py`` has all the ways as the runtime has them. That the
process has one thread while it runs one is ``sole_thread.py``.
"""
from __future__ import annotations

from pcc.proof.lone_list_source import (
    Event, append_alone, append_item, item, item_alone, step, step_alone, subscript, subscript_alone,
)
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Pi, Type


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
