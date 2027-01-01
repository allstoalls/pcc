"""The only thread makes a list of up to four items on the short way as on the long one.

``_native_body_py_list_new`` keeps a new list in a slot that a collection reads,
because another thread may ask for one at any time. The only thread stops
nowhere between the cell and the return, so its short way needs no slot, and it
writes only what the zeros of a new cell do not say already.

``born_as_before``: where the short way makes a list, it is the one that the
long way makes, and the collector knows it. Otherwise nothing has been made:
the long way goes on, and raises the error if there is no memory.

``list_birth_source.py`` has both ways as the runtime has them.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.list_birth_source import Apart, Cell, Empty, Event, Four, Inline, NoItems, Tell, make, make_alone
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Data, Nat, Type


class Heap(Data):
    pass


@dataclass(frozen=True)
class Nothing(Heap):
    """There is no list."""


@dataclass(frozen=True)
class New(Heap):
    """A list: its length, its room, and where its items are. 0: nowhere, 1: in its cell, 2: in a block of their own."""

    length: Nat
    room: Nat
    items: Nat
    told: Bool


def after(done: list[Event], heap: Heap) -> Heap:
    """What the steps leave."""
    match done:
        case []:
            return heap
        case [Cell(), *others]:
            return after(others, New(0, 0, 0, False))
        case [step, *others]:
            match heap:
                case Nothing():
                    return after(others, heap)
                case New(length, room, items, told):
                    match step:
                        case Empty():
                            return after(others, New(0, room, items, told))
                        case NoItems():
                            return after(others, New(length, room, 0, told))
                        case Four():
                            return after(others, New(length, 4, items, told))
                        case Inline():
                            return after(others, New(length, room, 1, told))
                        case Apart():
                            return after(others, New(length, room, 2, told))
                        case Tell():
                            return after(others, New(length, room, items, True))
                        case _:
                            return after(others, heap)


def right(inline: Bool, cell: Bool, said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has made what the whole one makes, or nothing: at most it has asked for a cell and there was none."""
    match said, whole:
        case Both(True, done), Both(answer, steps):
            return And[Eq[answer, True], Eq[after(done, Nothing()), after(steps, Nothing())]]
        case Both(False, done), _:
            return Eq[done, [Cell()] if inline and not cell else []]


def born_as_before(inline: Bool, cell: Bool) -> right(inline, cell, make_alone(inline, cell), make(inline, cell)):
    if inline:
        if cell:
            return Both(Refl(), Refl())
        return Refl()
    if cell:
        return Refl()
    return Refl()


def four_empty_places() -> Eq[after([Cell(), Four(), Inline(), Tell()], Nothing()), New(0, 4, 1, True)]:
    return Refl()
