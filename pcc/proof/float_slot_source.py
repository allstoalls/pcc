"""How a local of the running function gets another float, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_float_slot``. Do not edit: change the
runtime and write it again. The function answers yes, or no with an error, and
the list of what it did. The questions:

``owned``: the slot has a reference to what it holds; ``some``: that is not NULL;
``small``: it is an immediate; ``exact``: its type is float; ``forever``: it is
never freed; ``alone``: its count is 1; ``made``: there is memory for another float.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Write(Event):
    """The float that the slot holds has the new value."""


@dataclass(frozen=True)
class Put(Event):
    """The slot holds a new float with that value and the one reference to it."""


@dataclass(frozen=True)
class Drop(Event):
    """What the slot held has one reference less."""


def store(owned: Bool, some: Bool, small: Bool, exact: Bool, forever: Bool, alone: Bool, made: Bool) -> And[Bool, list[Event]]:
    """``py_float_store_local``."""
    return (
        (
            (
                (Both(True, append([Put()], [Drop()])) if made else Both(False, [])) if small
                else (
                    (
                        (Both(True, append([Put()], [Drop()])) if made else Both(False, [])) if forever
                        else Both(True, [Write()]) if alone else Both(True, append([Put()], [Drop()])) if made else Both(False, [])
                    ) if exact
                    else Both(True, append([Put()], [Drop()])) if made else Both(False, [])
                )
            ) if some
            else Both(True, append([Put()], [Drop()])) if made else Both(False, [])
        ) if owned
        else Both(True, [Put()]) if made else Both(False, [])
    )
