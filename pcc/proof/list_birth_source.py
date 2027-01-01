"""How the only thread makes a list of up to four items, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_list_birth``. Do not edit: change the
runtime and write it again. A function answers whether there is a list, with
the list of what it did. ``inline``: a list keeps its first four items in its
own cell; ``cell``: there is memory for it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Cell(Event):
    """``pcc_gc_alloc``: a cell that is zero after its header, or none."""


@dataclass(frozen=True)
class Empty(Event):
    """The length is 0."""


@dataclass(frozen=True)
class NoItems(Event):
    """The list has no items' table."""


@dataclass(frozen=True)
class Four(Event):
    """There is room for four items."""


@dataclass(frozen=True)
class Inline(Event):
    """The table is the end of the cell."""


@dataclass(frozen=True)
class Apart(Event):
    """The table is a block of its own."""


@dataclass(frozen=True)
class Tell(Event):
    """``py_gc_track``."""


def make_alone(inline: Bool, cell: Bool) -> And[Bool, list[Event]]:
    """The start of the function, up to where the long way begins."""
    return (Both(True, [Cell(), Four(), Inline(), Tell()]) if cell else Both(False, [Cell()])) if inline else Both(False, [])


def make(inline: Bool, cell: Bool) -> And[Bool, list[Event]]:
    """The long way."""
    return (
        (
            Both(True, [Cell(), Empty(), NoItems(), Four(), Inline(), Tell()]) if inline
            else Both(True, [Cell(), Empty(), NoItems(), Four(), Apart(), Tell()])
        ) if cell
        else Both(False, [Cell()])
    )
