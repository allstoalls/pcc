"""A property, or a field of a namedtuple, is read where a program names it without the lookup that finds it.

A place of a program keeps the record of its name for a class (``attr_site.py``).
Where that record is a data descriptor, the ordinary lookup asks every question
again and then calls the descriptor's ``__get__``. ``same_read``: the place calls
it at once, and whatever that returns or raises, the same things happen in the
same order and the read has a value in the same cases. ``only_stores``: for a
descriptor without ``__get__`` the call runs nothing, and the ordinary lookup
follows.

The descriptor of a field of a namedtuple is a class of the library, whose
``__get__`` reads the item with its number. ``same_item``: when the place gives
the item itself, that is the item that ``__get__`` reads, with one more owner,
and ``no_error_lost``: a number past the end is left to ``__get__``. The tuple
holds the item and the caller the tuple, so the item is alive when its count
goes up.

``descriptor_read_source.py`` has the functions as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.descriptor_read_source import Again, Get, Whole, at_place, getters_as_modelled, item_alone, item_read, ordinary
from pcc.proof.prelude import And, Both, Eq, Refl, absurd
from pcc.proof.runtime import Bool, linear


def same_read(gave: Bool, hooked: Bool) -> Eq[at_place(False, False, True, gave, hooked), ordinary(True, gave, hooked)]:
    if gave:
        return Refl()
    if hooked:
        return Refl()
    return Refl()


def left_to_get(answers: Bool, gave: Bool, hooked: Bool) -> Eq[at_place(True, False, answers, gave, hooked), at_place(False, False, answers, gave, hooked)]:
    """A getter whose item the place does not give is a descriptor like others."""
    return Refl()


def only_stores(hooked: Bool) -> And[
    Eq[at_place(False, False, False, False, hooked), Both(True, [Get(), Again()])], Eq[ordinary(False, False, hooked), Both(True, [Get(), Whole()])],
]:
    return Both(Refl(), Refl())


def answered(holds: Bool, small: Bool, negative: Bool, past: Bool, plain: Bool, counted: Bool) -> Bool:
    match item_alone(holds, small, negative, past, plain, counted):
        case Both(yes, _):
            return yes


def same_item(holds: Bool, small: Bool, negative: Bool, past: Bool, plain: Bool, counted: Bool,
              yes: Eq[answered(holds, small, negative, past, plain, counted), True]) -> Eq[
    item_alone(holds, small, negative, past, plain, counted), item_read(past)
]:
    if holds:
        if small:
            if negative:
                return absurd(linear(yes))
            if past:
                return absurd(linear(yes))
            if plain:
                return Refl()
            if counted:
                return Refl()
            return absurd(linear(yes))
        return absurd(linear(yes))
    return absurd(linear(yes))


def no_error_lost(holds: Bool, small: Bool, negative: Bool, plain: Bool, counted: Bool) -> Eq[item_alone(holds, small, negative, True, plain, counted), Both(False, [])]:
    if holds:
        if small:
            if negative:
                return Refl()
            return Refl()
        return Refl()
    return Refl()


def as_modelled() -> Eq[getters_as_modelled(), True]:
    return Refl()
