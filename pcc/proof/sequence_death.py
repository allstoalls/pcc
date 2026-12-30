"""A tuple or list gives up its items on the short way as it does on the long one.

``_sequence_ends_alone`` takes the last reference to a tuple or a list in a
process with one thread. From the last item on it gives up an item that
somebody else has, by its count, and a leaf, whose cell it frees. At another
item, or wherever it stops, it makes the object as long as what is left and
leaves that to the long way, ``py_dealloc_tuple`` or ``py_dealloc_list``, which
begins with that item.

``as_before``: for all items, and wherever the short way stops, the same
happens to the same items in the same order, and then the object is freed once.

That the object is not on the collector's list any more before its first item goes
is the same in both. The long way also counts its depth and at the end lets
those die that had to wait: here an item loses one of its references, or is a
leaf (``lone_death.py``, ``ends_as_before``), so nothing runs in between that
could go deeper or wait.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Data, Nat


class Item(Data):
    """An item, by what the end of the object that has it does with it."""


@dataclass(frozen=True)
class Stays(Item):
    """Somebody else has it, or it never dies, or it is not an object."""


@dataclass(frozen=True)
class Leaf(Item):
    """Nobody else has a reference to the item, and it has none of its own."""


@dataclass(frozen=True)
class Other(Item):
    """Nobody else has a reference to the item, and its end is the long one."""


class Event(Data):
    pass


@dataclass(frozen=True)
class Less(Event):
    """The item has one reference less, if it is counted."""


@dataclass(frozen=True)
class Freed(Event):
    """The cell of the item is free."""


@dataclass(frozen=True)
class Ends(Event):
    """py_decref(item) ends the object."""


@dataclass(frozen=True)
class Gone(Event):
    """The cell of the tuple or list is free, and the words of a list that has them elsewhere."""


def long_way(items: list[Item]) -> list[Event]:
    """py_dealloc_tuple and py_dealloc_list; the items are listed from the last one."""
    match items:
        case []:
            return [Gone()]
        case [Stays(), *others]:
            return [Less(), *long_way(others)]
        case [Leaf(), *others]:
            return [Freed(), *long_way(others)]
        case [Other(), *others]:
            return [Ends(), *long_way(others)]


def short_way(steps: Nat, items: list[Item]) -> list[Event]:
    """_sequence_ends_alone, which stops after ``steps`` items or before."""
    match steps:
        case 0:
            return long_way(items)
        case _:
            match items:
                case []:
                    return [Gone()]
                case [Stays(), *others]:
                    return [Less(), *short_way(steps - 1, others)]
                case [Leaf(), *others]:
                    return [Freed(), *short_way(steps - 1, others)]
                case [Other(), *others]:
                    return long_way([Other(), *others])


def as_before(steps: Nat, items: list[Item]) -> Eq[short_way(steps, items), long_way(items)]:
    match steps:
        case 0:
            return Refl()
        case _:
            match items:
                case []:
                    return Refl()
                case [Stays(), *others]:
                    return cong(lambda rest: [Less(), *rest], as_before(steps - 1, others))
                case [Leaf(), *others]:
                    return cong(lambda rest: [Freed(), *rest], as_before(steps - 1, others))
                case [Other(), *others]:
                    return Refl()
