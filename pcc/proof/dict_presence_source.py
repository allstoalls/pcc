"""How a dict of the only thread gives a value and says that it has a key, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_dict_presence``. Do not edit: change
the runtime and write it again. ``entry``: the probe ends at an entry with the
key; ``absent``: it ends where the dict has none, and an insert has ``room``
there; ``bound``: the entry has a value, which is ``small`` (an immediate) or
is ``counted``: this thread can take one more reference.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Answer(Data):
    pass


@dataclass(frozen=True)
class Yes(Answer):
    pass


@dataclass(frozen=True)
class No(Answer):
    pass


@dataclass(frozen=True)
class Ask(Answer):
    """The rooted lookup has to decide."""


class Event(Data):
    pass


@dataclass(frozen=True)
class Up(Event):
    """The value has one reference more."""


def found(entry: Bool, absent: Bool, room: Bool, bound: Bool, small: Bool, counted: Bool) -> And[Answer, list[Event]]:
    """``_dict_value_alone``."""
    return (
        ((Both(Yes(), []) if small else Both(Yes(), [Up()]) if counted else Both(Ask(), [])) if bound else Both(Ask(), [])) if entry
        else (Both(No(), []) if room else Both(Ask(), [])) if absent else Both(Ask(), [])
    )


def has(entry: Bool, absent: Bool, room: Bool, bound: Bool) -> And[Answer, list[Event]]:
    """``_dict_has_alone``."""
    return (
        (Both(Yes(), []) if bound else Both(Ask(), [])) if entry
        else (Both(No(), []) if room else Both(Ask(), [])) if absent else Both(Ask(), [])
    )
