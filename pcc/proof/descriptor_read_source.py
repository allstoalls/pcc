"""What reading an attribute does where the class has a data descriptor for the name, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_descriptor_read``. Do not edit: change
the runtime and write it again. The answer is whether the read has a value, the
list what happens. ``getter``: the descriptor is that of a field of a namedtuple.
``item``: ``_tuple_item_alone`` gave its item. ``answers``: the descriptor has a
``__get__``. ``gave``: that returned a value. ``hooked``: the class's
``__getattr__`` did, after an AttributeError.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Get(Event):
    """``__get__`` of the descriptor, or the getter of a property, runs with the object. The descriptor is held meanwhile."""


@dataclass(frozen=True)
class Hook(Event):
    """After an AttributeError the class's ``__getattr__`` answers, if it has one."""


@dataclass(frozen=True)
class Context(Event):
    """The AttributeError gets the object and the name."""


@dataclass(frozen=True)
class Held(Event):
    """The item gets one more owner, which a small int does not need."""


@dataclass(frozen=True)
class Raise(Event):
    """IndexError."""


@dataclass(frozen=True)
class Whole(Event):
    """The lookup goes on: the descriptor has no ``__get__`` and only answers for stores."""


@dataclass(frozen=True)
class Again(Event):
    """The ordinary lookup, from its start."""


def at_place(getter: Bool, item: Bool, answers: Bool, gave: Bool, hooked: Bool) -> And[Bool, list[Event]]:
    """``_descriptor_read_at``."""
    return (
        (
            Both(True, []) if item
            else (
                Both(True, [Get()]) if gave
                else Both(hooked, append([Get(), Hook()], [] if hooked else [Context()])) if answers else Both(True, [Get(), Again()])
            )
        ) if getter
        else (
            Both(True, [Get()]) if gave
            else Both(hooked, append([Get(), Hook()], [] if hooked else [Context()])) if answers else Both(True, [Get(), Again()])
        )
    )


def ordinary(answers: Bool, gave: Bool, hooked: Bool) -> And[Bool, list[Event]]:
    """``pcc_obj_getattr_by_record``, with the functions that it goes through."""
    return (
        Both(True, [Get()]) if gave
        else (
            (Both(hooked, [Get(), Hook()]) if hooked else Both(hooked, append([Get(), Hook()], [Context()]))) if answers
            else Both(True, [Get(), Whole()])
        )
    )


def item_alone(holds: Bool, small: Bool, negative: Bool, past: Bool, plain: Bool, counted: Bool) -> And[Bool, list[Event]]:
    """``_tuple_item_alone``: whether it gives the item with the getter's number."""
    return (
        (
            (
                Both(False, []) if negative
                else Both(False, []) if past else Both(True, [Held()]) if plain else Both(True, [Held()]) if counted else Both(False, [])
            ) if small
            else Both(False, [])
        ) if holds
        else Both(False, [])
    )


def item_read(past: Bool) -> And[Bool, list[Event]]:
    """``py_tuple_getitem`` for that number, when it is a small int and not negative."""
    return Both(False, [Raise()]) if past else Both(True, [Held()])


def getters_as_modelled() -> Bool:
    """The marked class is that of the fields of namedtuples, and its ``__get__`` is ``item_read`` for an instance of a subclass of tuple."""
    return True
