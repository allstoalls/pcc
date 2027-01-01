"""Who changes or frees the tables of a dict, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_dict_tables``. Do not edit: change the
runtime and write it again. A function answers whether it has done its work,
with the list of what was done. The questions:

``shared``: the dict has the capacity of those that share their tables;
``still``: it has it under the lock too;
``memory``: there is memory for new ones; ``alone``: the process has one
thread; ``large``: the dict is too large to be emptied in place; ``unused``:
it has no used entry; ``small``: the source of a copy has few entries;
``given``: the dict has tables of 8 places by now.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data, Int, Nat, negsuc, nonneg


class Event(Data):
    pass


@dataclass(frozen=True)
class Lock(Event):
    """The dict's lock is taken."""


@dataclass(frozen=True)
class Unlock(Event):
    """It is given back."""


@dataclass(frozen=True)
class Give(Event):
    """The dict gets new tables."""


@dataclass(frozen=True)
class FreeNew(Event):
    """New tables, which no dict has, are freed."""


@dataclass(frozen=True)
class Free(Event):
    """The tables that the dict had are freed."""


@dataclass(frozen=True)
class Replace(Event):
    """The dict gets new tables, and those that it had are freed."""


@dataclass(frozen=True)
class Empty(Event):
    """The tables are emptied where they are."""


@dataclass(frozen=True)
class Fill(Event):
    """Entries are written to the tables."""


@dataclass(frozen=True)
class Measure(Event):
    """The allocator is asked for the size of the tables."""


@dataclass(frozen=True)
class Release(Event):
    """The removed entries let go of what they had."""


@dataclass(frozen=True)
class Object(Event):
    """The dict itself is freed."""


def shared_capacity() -> Nat:
    """``_DICT_NO_TABLES``."""
    return 1


def shared_used() -> Nat:
    """The used entries of a dict that ``py_dict_new`` makes."""
    return 1


def shared_size() -> Nat:
    """The words of ``pcc_dict_no_tables``, in bytes."""
    return 40


def shared_index() -> Int:
    """Its index slot."""
    return negsuc(0)


def shared_generation() -> Nat:
    """The word after it."""
    return 0


def shared_entry() -> list[Nat]:
    """Its entry: the hash, the key and the value."""
    return [0, 0, 0]


def entries_at(capacity: Nat) -> Nat:
    """``_tables_entries``: where the entries start, from the index slots."""
    return capacity * 8 + 8


def room_of(capacity: Nat) -> Nat:
    """``_tables_room``: the bytes of tables."""
    return capacity * (8 + 24) + 8


def first_capacity(asked: Nat) -> Nat:
    """The capacity of the tables that ``_dict_first_tables`` gives, for the one it was asked for."""
    return 8 if asked < 8 else asked


def is_large(capacity: Nat) -> Bool:
    """Whether ``_dict_clear_small_locked`` leaves the dict to its caller."""
    return capacity > 8


def rehash_declines(asked: Nat, capacity: Nat) -> Bool:
    """Whether ``_rehash`` leaves the tables as they are."""
    return asked < capacity


def kept_least() -> Nat:
    """The least capacity of tables that ``_dict_take_tables`` is given. It is doubled until the entries fit."""
    return 8


def room_in_dict_insert_fast0(capacity: Nat, used: Nat) -> Bool:
    """Whether ``_dict_insert_fast0`` finds room for an entry."""
    return not used >= capacity


def room_in_dict_insert_rooted_slot(capacity: Nat, used: Nat) -> Bool:
    """Whether ``_dict_insert_rooted_slot`` finds room for an entry."""
    return used < capacity


def room_in_dict_set_gc0_locked(capacity: Nat, used: Nat) -> Bool:
    """Whether ``_dict_set_gc0_locked`` finds room for an entry."""
    return used < capacity


def room_in_dict_put_run(capacity: Nat, used: Nat) -> Bool:
    """Whether ``_dict_put_run`` finds room for an entry."""
    return used <= capacity * 2 // 3


def first_tables(still: Bool, memory: Bool, alone: Bool) -> And[Bool, list[Event]]:
    """``_dict_first_tables``."""
    return (
        (
            Both(True, append([] if alone else [Lock()], append([Give()], [] if alone else [Unlock()]))) if still
            else Both(True, append([] if alone else [Lock()], append([] if alone else [Unlock()], [FreeNew()])))
        ) if memory
        else Both(False, [])
    )


def rehash(shared: Bool, still: Bool, memory: Bool, alone: Bool) -> And[Bool, list[Event]]:
    """``_rehash``."""
    return (
        (
            (
                Both(True, append([] if alone else [Lock()], append([Give()], [] if alone else [Unlock()]))) if still
                else Both(True, append([] if alone else [Lock()], append([] if alone else [Unlock()], [FreeNew()])))
            ) if memory
            else Both(False, [])
        ) if shared
        else Both(True, [Replace()])
    )


def clear_small(shared: Bool, large: Bool) -> And[Bool, list[Event]]:
    """``_dict_clear_small_locked``: whether it has emptied the dict."""
    return Both(False, []) if large else Both(True, []) if shared else Both(True, [Empty()])


def clear(shared: Bool, large: Bool, unused: Bool) -> And[Bool, list[Event]]:
    """``py_dict_clear``."""
    return (
        (Both(True, [Lock(), Unlock()]) if unused else Both(True, [Lock(), Unlock(), Replace()])) if large
        else Both(True, [Lock(), Unlock()]) if shared else Both(True, [Lock(), Empty(), Unlock(), Release()])
    )


def take_tables(shared: Bool, unused: Bool) -> And[Bool, list[Event]]:
    """``_dict_take_tables``, when its caller has made tables."""
    return (
        Both(True, [Lock(), Give(), Unlock()]) if shared
        else Both(True, append([Lock(), Give(), Unlock()], [Free()])) if unused else Both(False, [Lock(), Unlock()])
    )


def fill_alone(shared: Bool, still: Bool, memory: Bool, alone: Bool, unused: Bool, small: Bool, given: Bool) -> And[Bool, list[Event]]:
    """``_dict_fill_alone``."""
    return (
        (
            (
                (
                    (
                        (
                            Both(True, append([] if alone else [Lock()], append([Give()], append([] if alone else [Unlock()], [Fill()])))) if unused
                            else Both(False, append([] if alone else [Lock()], append([Give()], [] if alone else [Unlock()])))
                        ) if given
                        else Both(False, append([] if alone else [Lock()], append([Give()], [] if alone else [Unlock()])))
                    ) if still
                    else (
                        (
                            Both(True, append([] if alone else [Lock()], append([] if alone else [Unlock()], append([FreeNew()], [Fill()])))) if unused
                            else Both(False, append([] if alone else [Lock()], append([] if alone else [Unlock()], [FreeNew()])))
                        ) if given
                        else Both(False, append([] if alone else [Lock()], append([] if alone else [Unlock()], [FreeNew()])))
                    )
                ) if memory
                else Both(False, [])
            ) if shared
            else (Both(True, [Fill()]) if unused else Both(False, [])) if given else Both(False, [])
        ) if small
        else Both(False, [])
    )


def dealloc(shared: Bool) -> And[Bool, list[Event]]:
    """``py_dealloc_dict``."""
    return Both(True, [Object()]) if shared else Both(True, [Free()])


def collector_clears(shared: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_clear_container_metadata``, for a dict."""
    return Both(True, []) if shared else Both(True, [Empty()])


def measure(shared: Bool) -> And[Bool, list[Event]]:
    """``_dict_storage_snapshot_add``, for a dict in use."""
    return Both(True, []) if shared else Both(True, [Measure()])
