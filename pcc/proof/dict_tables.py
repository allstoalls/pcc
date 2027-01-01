"""All empty dicts share one table, and nothing changes or frees it.

``py_dict_new`` allocates no table. The new dict names the words of
``pcc_dict_no_tables``, tables of one place: an empty index slot, the
generation 0 and a removed entry. Its capacity says that they are not its own.

``finds_nothing``: a lookup there answers at once that no key is there, as in
any dict without entries. ``no_room``: each of the four inserts sees as many
used entries as places, so none writes. ``shared_are_spared``: whatever else
is done to such a dict, its tables are not written, freed, emptied or measured
before the dict has others. This includes its end, the collector's clearing of
a dict in garbage, and the operations that replace tables and free the old ones.
A store that changes an entry needs one that the probe has found.

``never_back``: the tables that a dict gets have more places than one, and so
have those that it gets later. So the capacity tells for the life of the dict
whether its tables are its own, and an operation that saw the shared ones and
finds them again has missed no change.

``a_slot``, ``an_entry`` and ``one_piece``: the index slots, the generation and
the entries of a dict are one piece of memory. They do not overlap and end
with it, and the shared words are such tables too.

``dict_tables_source.py`` has the functions as the runtime has them, and its
translator refuses a function that writes to tables and is not listed there.
That a dict's fields change only under its lock, or with one thread, is a premise.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.dict_first_source import First, Found, Kind, Missing, Where, probe, rounds
from pcc.proof.dict_tables_source import (
    Empty, Event, Fill, Free, Give, Measure, Replace, clear, clear_small, collector_clears, dealloc, entries_at, fill_alone, first_capacity,
    first_tables, is_large, kept_least, measure, rehash, rehash_declines, room_in_dict_insert_fast0, room_in_dict_insert_rooted_slot,
    room_in_dict_put_run, room_in_dict_set_gc0_locked, room_of, shared_capacity, shared_entry, shared_generation, shared_index, shared_size,
    shared_used, take_tables,
)
from pcc.proof.prelude import And, Both, Eq, Refl, decided
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite


def spared(done: list[Event]) -> Bool:
    """Until the dict has other tables, nothing is done to those that it had."""
    match done:
        case []:
            return True
        case [first, *rest]:
            match first:
                case Give():
                    return True
                case Free():
                    return False
                case Replace():
                    return False
                case Empty():
                    return False
                case Fill():
                    return False
                case Measure():
                    return False
                case _:
                    return spared(rest)


class Operation(Data):
    """What is done to a dict, beside the lookups and the inserts."""


@dataclass(frozen=True)
class Grows(Operation):
    """An insert found no room. ``still``: the dict has the same tables under the lock."""

    still: Bool
    memory: Bool
    alone: Bool


@dataclass(frozen=True)
class GetsFirst(Operation):
    """An insert asks for tables before it looks."""

    still: Bool
    memory: Bool
    alone: Bool


@dataclass(frozen=True)
class IsCleared(Operation):
    unused: Bool


@dataclass(frozen=True)
class IsClearedInPlace(Operation):
    pass


@dataclass(frozen=True)
class TakesTables(Operation):
    """It gets the tables that a copy or a merge has made."""

    unused: Bool


@dataclass(frozen=True)
class IsFilled(Operation):
    """The only thread copies a few entries to it, so nobody else gives it tables."""

    memory: Bool
    alone: Bool
    unused: Bool
    small: Bool
    given: Bool


@dataclass(frozen=True)
class Dies(Operation):
    pass


@dataclass(frozen=True)
class IsGarbage(Operation):
    """The collector clears it in a cycle."""


@dataclass(frozen=True)
class IsMeasured(Operation):
    pass


def what(said: And[Bool, list[Event]]) -> list[Event]:
    match said:
        case Both(_, done):
            return done


def done_by(operation: Operation, capacity: Nat) -> list[Event]:
    shared = capacity == shared_capacity()
    match operation:
        case Grows(still, memory, alone):
            return what(rehash(shared, still, memory, alone))
        case GetsFirst(still, memory, alone):
            return what(first_tables(still, memory, alone))
        case IsCleared(unused):
            return what(clear(shared, is_large(capacity), unused))
        case IsClearedInPlace():
            return what(clear_small(shared, is_large(capacity)))
        case TakesTables(unused):
            return what(take_tables(shared, unused))
        case IsFilled(memory, alone, unused, small, given):
            return what(fill_alone(shared, True, memory, alone, unused, small, given))
        case Dies():
            return what(dealloc(shared))
        case IsGarbage():
            return what(collector_clears(shared))
        case IsMeasured():
            return what(measure(shared))


def given_first(still: Bool, memory: Bool, alone: Bool) -> Eq[spared(what(first_tables(still, memory, alone))), True]:
    if memory:
        if still:
            if alone:
                return Refl()
            return Refl()
        if alone:
            return Refl()
        return Refl()
    return Refl()


def grown(still: Bool, memory: Bool, alone: Bool) -> Eq[spared(what(rehash(True, still, memory, alone))), True]:
    if memory:
        if still:
            if alone:
                return Refl()
            return Refl()
        if alone:
            return Refl()
        return Refl()
    return Refl()


def filled(memory: Bool, alone: Bool, unused: Bool, small: Bool, given: Bool) -> Eq[
    spared(what(fill_alone(True, True, memory, alone, unused, small, given))), True
]:
    if small:
        if memory:
            if alone:
                if given:
                    if unused:
                        return Refl()
                    return Refl()
                return Refl()
            if given:
                if unused:
                    return Refl()
                return Refl()
            return Refl()
        return Refl()
    return Refl()


def shared_are_spared(operation: Operation) -> Eq[spared(done_by(operation, shared_capacity())), True]:
    match operation:
        case Grows(still, memory, alone):
            return grown(still, memory, alone)
        case GetsFirst(still, memory, alone):
            return given_first(still, memory, alone)
        case IsCleared(unused):
            return Refl()
        case IsClearedInPlace():
            return Refl()
        case TakesTables(unused):
            return Refl()
        case IsFilled(memory, alone, unused, small, given):
            return filled(memory, alone, unused, small, given)
        case Dies():
            return Refl()
        case IsGarbage():
            return Refl()
        case IsMeasured():
            return Refl()


def no_room() -> And[
    And[Eq[room_in_dict_insert_fast0(shared_capacity(), shared_used()), False],
        Eq[room_in_dict_insert_rooted_slot(shared_capacity(), shared_used()), False]],
    And[Eq[room_in_dict_set_gc0_locked(shared_capacity(), shared_used()), False],
        Eq[room_in_dict_put_run(shared_capacity(), shared_used()), False]],
]:
    return Both(Both(Refl(), Refl()), Both(Refl(), Refl()))


def finds_nothing(
    used: Bool, hashed: Bool, kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool,
    alike: Bool, unsure: Bool, second: Bool, again: And[Bool, And[Found, Where]],
) -> And[
    Eq[rounds(True, True, True, shared_index(), used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure),
       Both(Missing(), First())],
    Eq[probe(True, True, True, shared_index(), used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure, second, again),
       Both(second, Both(Missing(), First()))],
]:
    return Both(Refl(), Refl())


def never_back(asked: Nat, capacity: Nat, own: Eq[shared_capacity() < capacity, True]) -> And[
    And[Eq[shared_capacity() < first_capacity(asked), True], Eq[shared_capacity() < kept_least(), True]],
    Eq[True if rehash_declines(asked, capacity) else shared_capacity() < asked, True],
]:
    """The first tables, those of a copy, and those that take the place of others with more than one place."""
    return Both(
        Both(
            decided(asked < 8, lambda yes: rewrite(yes, Refl()), lambda no: rewrite(no, linear(no))),
            Refl(),
        ),
        decided(rehash_declines(asked, capacity), lambda yes: rewrite(yes, Refl()), lambda no: rewrite(no, linear(no, own))),
    )


def a_slot(capacity: Nat, i: Nat, there: Eq[i < capacity, True]) -> And[
    Eq[i * 8 + 8 <= capacity * 8, True], Eq[capacity * 8 + 8 <= entries_at(capacity), True]
]:
    """An index slot ends before the generation, and that before the entries."""
    return Both(linear(there), linear())


def an_entry(capacity: Nat, i: Nat, there: Eq[i < capacity, True]) -> Eq[entries_at(capacity) + i * 24 + 24 <= room_of(capacity), True]:
    """An entry ends in the memory of the tables."""
    return linear(there)


def one_piece() -> And[Eq[room_of(shared_capacity()), shared_size()], And[Eq[shared_generation(), 0], Eq[shared_entry(), [0, 0, 0]]]]:
    """The shared words are tables of one place, whose entry has neither key nor value."""
    return Both(Refl(), Both(Refl(), Refl()))
