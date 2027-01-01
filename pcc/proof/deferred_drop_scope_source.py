"""Actual last counted owner transfer during stopped GC.

The source's TLS scope points to a private collector stack FIFO. Opening
requires a stopped world and no previously open scope. The helper checks
its own TLS scope (no cross-module raw TLS access), stopped-world ownership
and actual count=1, and appends
a record without changing that count. NULL allocation fail-stops; it
does not run a terminal drop under lock. Closing checks the exact pointer.
The four terminal paths (prepared, checked fast-last, checked general,
known) return before any decrement or terminal finish when the helper
takes this owner; the single-thread quiet leaf bypass has no user code.
The short ends of a list, a tuple and a dict on the only thread decline
while the word that is stored with the scope says that it is open.
The collector opens before preparing weak callbacks, closes before
releasing all table/world levels for user callbacks, reopens after
reacquiring both, and closes after its final dematerialization. The
late-finalizer settlement may repeat the close/user/open sequence; its
actual source and bounded repeated window are separately proved in
late_finalizers, then the same active scope resumes.
The private FIFO detaches both ends, loads the next record before
returning the original owner, and frees each record. It is drained
after the final all-depth release, even with no survivor-array entries.
The ordinary refcount proof's zero is a logical debit; physical count 1
and the transferred owner remain until the FIFO is consumed. Private
allocator disjointness, valid original counted owners and exact STW
admission are the remaining refinement premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool, Data
from dataclasses import dataclass
from pcc.proof.lists import append


def may_defer(active: Bool,stopped: Bool,count: Nat) -> Bool:
    return active and stopped and count==1


def enqueue(items: list[Nat],owner: Nat) -> list[Nat]:
    return append(items,[owner])


class Event(Data):
    pass


@dataclass(frozen=True)
class Open(Event):
    pass


@dataclass(frozen=True)
class Close(Event):
    pass


@dataclass(frozen=True)
class RunUser(Event):
    pass


@dataclass(frozen=True)
class Disposal(Event):
    pass


@dataclass(frozen=True)
class Drain(Event):
    pass


def source_scope(user: Bool) -> list[Event]:
    return [Open(),Close(),RunUser(),Open(),Disposal(),Close(),Drain()] if user else [
        Open(),Disposal(),Close(),Drain()]


def next_scope(active: Bool,event: Event) -> Bool:
    match event:
        case Open():
            return True
        case Close():
            return False
        case _:
            return active


def allowed(active: Bool,event: Event) -> Bool:
    match event:
        case Open():
            return not active
        case Close():
            return active
        case RunUser():
            return not active
        case Disposal():
            return active
        case Drain():
            return not active
