"""What an allocation does in a process with one thread, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_birth``. Do not edit: change the
runtime and write it again. The process has one thread and GC0 with plain
settings, which were read, the log is off and no table waits to be freed. A
function answers whether there is an object, with the list of what was done.
RESERVED, which the long way writes into the word of a cell before LIVE, is
left out: nobody reads it between. The questions:

``small``: at most 128 bytes; ``magazine``: the thread has a cache of cells,
which the word for the only thread has too;
``traced``: allocations are traced; ``filled``: the list for the size has a
cell; ``compact``: which of the two layouts the cell has.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data, Nat


class Event(Data):
    pass


@dataclass(frozen=True)
class Take(Event):
    """The first cell of the list is taken off."""


@dataclass(frozen=True)
class Fewer(Event):
    """The list has one less."""


@dataclass(frozen=True)
class Size(Event):
    """The cell keeps the size that was asked for."""


@dataclass(frozen=True)
class Account(Event):
    """The bytes are added to the counts."""


@dataclass(frozen=True)
class Count(Event):
    """One more object was made."""


@dataclass(frozen=True)
class Trace(Event):
    """The allocation is traced."""


@dataclass(frozen=True)
class Zeros(Event):
    """The cell is cleared."""


@dataclass(frozen=True)
class One(Event):
    """The count of the object is 1."""


@dataclass(frozen=True)
class Kind(Event):
    """The object has its type."""


@dataclass(frozen=True)
class Flags(Event):
    """It has its flags."""


@dataclass(frozen=True)
class LiveAtMinus8(Event):
    """The word of a compact cell says that it is in use."""


@dataclass(frozen=True)
class LiveAtMinus48(Event):
    """That of another cell does."""


@dataclass(frozen=True)
class Near(Event):
    """The cache of exact objects knows the address."""


@dataclass(frozen=True)
class Legacy(Event):
    """The one for the other layout does."""


def born_alone(small: Bool, magazine: Bool, traced: Bool, filled: Bool, compact: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_alloc`` up to ``pcc_thread_safepoint``, where the long way begins."""
    return (
        (
            (
                Both(False, []) if traced
                else (
                    (
                        Both(True, append([Take(), Fewer(), Size(), Account(), Count(), Zeros(), One(), Kind(), Flags()], [LiveAtMinus8(), Near()])) if compact
                        else Both(True, append([Take(), Fewer(), Size(), Account(), Count(), Zeros(), One(), Kind(), Flags()], [LiveAtMinus48(), Legacy()]))
                    ) if filled
                    else Both(False, [])
                )
            ) if magazine
            else Both(False, [])
        ) if small
        else Both(False, [])
    )


def born(traced: Bool, compact: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_alloc`` from there, for a size that has a list and a cell in the thread's cache."""
    return (
        Both(True, append([Take(), Fewer(), Size()], append([Account(), Count()], append([Trace()] if traced else [], append([Zeros(), One(), Kind(), Flags(), LiveAtMinus8()], [Near()]))))) if compact
        else Both(True, append([Take(), Fewer(), Size()], append([Account(), Count()], append([Trace()] if traced else [], append([Zeros(), One(), Kind(), Flags(), LiveAtMinus48()], [Legacy()])))))
    )


def place(n: Nat) -> Nat:
    """The list of the cache in ``pcc_allocator_alloc_live_alone``, as its offset, for a size."""
    return ((0 if n <= 16 else 8) if n <= 32 else 88) if n <= 48 else (24 if not n <= 80 else 96) if not n <= 64 else 16


def place_back(n: Nat) -> Nat:
    """The list that ``pcc_allocator_free_small_alone`` gives a cell to, as its offset, for the bytes of the cell."""
    return ((0 if n <= 16 else 8) if n <= 32 else 88) if n <= 48 else (24 if not n <= 80 else 96) if not n <= 64 else 16


def most(n: Nat) -> Nat:
    """``_object_magazine_limit`` up to 128 bytes, the length at which a list gives cells to the other threads. Above that, where it divides, 0."""
    return 256 if n <= 128 else 0


def most_small() -> Nat:
    """``OBJECT_MAGAZINE_SMALL_LIMIT``, where ``pcc_allocator_free_small_alone`` stops."""
    return 256


def cleared(n: Nat) -> Nat:
    """Up to where ``pcc_allocator_alloc_live_alone`` clears the cell, for a size. The header is the first 16 bytes."""
    return (
        16 if n <= 16
        else 32 if n <= 32 else 48 if n <= 48 else 64 if n <= 64 else 80 if n <= 80 else 96 if n <= 96 else 112 if n <= 112 else 128
    )


def size_class(n: Nat) -> Nat:
    """``pcc_allocator_object_size_class``."""
    return (
        16 if n <= 16
        else (
            32 if n <= 32
            else (
                48 if n <= 48
                else (
                    64 if n <= 64
                    else (
                        80 if n <= 80
                        else (
                            128 if n <= 128
                            else (
                                256 if n <= 256
                                else (
                                    512 if n <= 512
                                    else (
                                        1024 if n <= 1024
                                        else 2048 if n <= 2048 else 4096 if n <= 4096 else 8192 if n <= 8192 else 16384 if n <= 16384 else 0
                                    )
                                )
                            )
                        )
                    )
                )
            )
        )
    )


def magazine_class(n: Nat) -> Nat:
    """``_object_magazine_class``. The offset of its list is 8 times that."""
    return (
        0 if n <= 16
        else (
            1 if n <= 32
            else (
                (11 if n == 48 else 2) if n <= 64
                else (
                    (12 if n == 80 else 3) if n <= 128
                    else 4 if n <= 256 else 5 if n <= 512 else 6 if n <= 1024 else 7 if n <= 2048 else 8 if n <= 4096 else 9 if n <= 8192 else 10
                )
            )
        )
    )
