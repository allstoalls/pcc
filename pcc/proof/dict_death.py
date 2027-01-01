"""A dict gives up its entries on the short way as it does on the long one.

``_end_dict_alone`` takes the last reference to a dict in a process with one
thread. From the first entry on it gives up the key and then the value, as long
as each is an item that somebody else has or a leaf (``sequence_death.py``). At
another item it makes the dict begin with what is left and leaves that to the
long way, ``py_dealloc_dict``: the entries begin at this one, and if the key is
gone already, the value is in the place of the key and no value behind it.

``as_before``: the same happens to the same keys and values in the same order,
and then the tables are freed, if the dict has its own, and the dict.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Data
from pcc.proof.sequence_death import Item, Leaf, Other, Stays


class Entry(Data):
    """A place of the table of entries, as far as it is used."""


@dataclass(frozen=True)
class Removed(Entry):
    """The key was taken out: nothing is in this place."""


@dataclass(frozen=True)
class Alone(Entry):
    """A key without a value: what the short way leaves of an entry whose key is gone."""

    key: Item


@dataclass(frozen=True)
class Pair(Entry):
    key: Item
    value: Item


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
class Tables(Event):
    """The piece of memory with the index and the entries is free."""


@dataclass(frozen=True)
class Gone(Event):
    """The cell of the dict is free."""


def end(tables: Bool) -> list[Event]:
    return [Tables(), Gone()] if tables else [Gone()]


def ended(item: Item, after: list[Event]) -> list[Event]:
    """What ``py_decref`` does with an item of the dict, and what follows."""
    match item:
        case Stays():
            return [Less(), *after]
        case Leaf():
            return [Freed(), *after]
        case Other():
            return [Ends(), *after]


def long_way(tables: Bool, entries: list[Entry]) -> list[Event]:
    """``py_dealloc_dict``."""
    match entries:
        case []:
            return end(tables)
        case [Removed(), *others]:
            return long_way(tables, others)
        case [Alone(key), *others]:
            return ended(key, long_way(tables, others))
        case [Pair(key, value), *others]:
            return ended(key, ended(value, long_way(tables, others)))


def given_up(item: Item, after: list[Event], otherwise: list[Event]) -> list[Event]:
    """``_gives_up_alone`` and what follows, or what follows where it has done nothing."""
    match item:
        case Stays():
            return [Less(), *after]
        case Leaf():
            return [Freed(), *after]
        case Other():
            return otherwise


def short_way(tables: Bool, entries: list[Entry]) -> list[Event]:
    """``_end_dict_alone``."""
    match entries:
        case []:
            return end(tables)
        case [Removed(), *others]:
            return short_way(tables, others)
        case [Alone(key), *others]:
            return given_up(key, short_way(tables, others), long_way(tables, [Alone(key), *others]))
        case [Pair(key, value), *others]:
            return given_up(
                key, given_up(value, short_way(tables, others), long_way(tables, [Alone(value), *others])),
                long_way(tables, [Pair(key, value), *others]),
            )


def as_before(tables: Bool, entries: list[Entry]) -> Eq[short_way(tables, entries), long_way(tables, entries)]:
    match entries:
        case []:
            return Refl()
        case [Removed(), *others]:
            return as_before(tables, others)
        case [Alone(key), *others]:
            match key:
                case Stays():
                    return cong(lambda rest: [Less(), *rest], as_before(tables, others))
                case Leaf():
                    return cong(lambda rest: [Freed(), *rest], as_before(tables, others))
                case Other():
                    return Refl()
        case [Pair(key, value), *others]:
            match key:
                case Stays():
                    match value:
                        case Stays():
                            return cong(lambda rest: [Less(), Less(), *rest], as_before(tables, others))
                        case Leaf():
                            return cong(lambda rest: [Less(), Freed(), *rest], as_before(tables, others))
                        case Other():
                            return Refl()
                case Leaf():
                    match value:
                        case Stays():
                            return cong(lambda rest: [Freed(), Less(), *rest], as_before(tables, others))
                        case Leaf():
                            return cong(lambda rest: [Freed(), Freed(), *rest], as_before(tables, others))
                        case Other():
                            return Refl()
                case Other():
                    return Refl()
