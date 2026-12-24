"""Ordered caller effects at described allocation and raw-index publication.

A Trace models completion and fail-stop only. Its effects are source-bound
but do not assume allocator/index or synchronization implementations proved.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import Ptr
from pcc.proof.runtime import Data, Int, Nat


class Event(Data): pass


@dataclass(frozen=True)
class Safepoint(Event): pass


@dataclass(frozen=True)
class NoteAllocation(Event):
    size: Int


@dataclass(frozen=True)
class FixBackend(Event): pass


@dataclass(frozen=True)
class AllocatePrivate(Event):
    size: Int
    owner: Ptr


@dataclass(frozen=True)
class EnterNoPark(Event): pass


@dataclass(frozen=True)
class ExitNoPark(Event): pass


@dataclass(frozen=True)
class ZeroPrivate(Event):
    owner: Ptr
    size: Int


@dataclass(frozen=True)
class BindPrivate(Event):
    owner: Ptr
    size: Int
    descriptor: Ptr
    descriptor_bytes: Int
    repeats: Int
    status: Int


@dataclass(frozen=True)
class HeaderWord(Event):
    owner: Ptr
    offset: Nat
    width: Nat
    value: Int


@dataclass(frozen=True)
class CellPublication(Event):
    owner: Ptr
    status: Int


@dataclass(frozen=True)
class RootWrite(Event):
    output: Ptr
    owner: Ptr


@dataclass(frozen=True)
class FreePrivate(Event):
    owner: Ptr


@dataclass(frozen=True)
class RawRegistration(Event):
    owner: Ptr
    output: Ptr
    status: Int


@dataclass(frozen=True)
class DebugRoot(Event):
    output: Ptr
    size: Int


@dataclass(frozen=True)
class TrackRoot(Event):
    output: Ptr


@dataclass(frozen=True)
class GraphLock(Event):
    site: Nat


@dataclass(frozen=True)
class GraphUnlock(Event): pass


@dataclass(frozen=True)
class InsertKey(Event):
    owner: Ptr
    status: Int


@dataclass(frozen=True)
class ReclaimRetired(Event): pass


class Trace(Data): pass


@dataclass(frozen=True)
class Continue(Trace): pass


@dataclass(frozen=True)
class Returned(Trace):
    code: Int


@dataclass(frozen=True)
class Halt(Trace): pass


@dataclass(frozen=True)
class Step(Trace):
    event: Event
    rest: Trace


def then(first: Trace, rest: Trace) -> Trace:
    match first:
        case Continue():
            return rest
        case Step(event, more):
            return Step(event, then(more, rest))
        case _:
            return first


def root_after(trace: Trace, initial: Ptr) -> Ptr:
    """Root value for direct RootWrite events only; raw call composed separately."""
    match trace:
        case Step(RootWrite(_, owner), more):
            return root_after(more, owner)
        case Step(_, more):
            return root_after(more, initial)
        case _:
            return initial


def header_count_after(trace: Trace, initial: Int) -> Int:
    match trace:
        case Step(HeaderWord(_, 0, 8, value), more):
            return header_count_after(more, value)
        case Step(_, more):
            return header_count_after(more, initial)
        case _:
            return initial
