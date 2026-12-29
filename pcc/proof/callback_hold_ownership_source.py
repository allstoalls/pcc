"""Successful callback-hold capture, identity revalidation and release.

A captured record names the held object and its original node identity.
Callbacks consume the captured object, not saved node storage. After
world/table reacquisition, a current lookup must be nonnull and agree
with saved node, actual owner and hold bit. Only a validated entry may
be consumed by object disposal; a dropped entry is nulled in the candidate
array, then its original captured object is appended once to survivors.
The release array is normal survivors followed by dropped holds.

Stable acquired object ownership, exact current index reads, private raw
record/array storage, actual disposal decision and nonwrapping sizes are
explicit runtime premises. This cut proves identity/accounting, not all
concurrent allocator, callback or deallocator effects.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.prelude import List, Cons, Nil, Maybe, Nothing, Just
from pcc.proof.runtime import Data, Nat, Bool


class Record(Data):
    pass


@dataclass(frozen=True)
class EmptyRecord(Record):
    pass


@dataclass(frozen=True)
class Captured(Record):
    obj: Nat
    saved: Nat
    current: Nat
    owner: Nat
    held: Bool
    retire: Bool


class Outcome(Data):
    pass


@dataclass(frozen=True)
class NoHold(Outcome):
    pass


@dataclass(frozen=True)
class Consumed(Outcome):
    obj: Nat


@dataclass(frozen=True)
class Survivor(Outcome):
    obj: Nat


@dataclass(frozen=True)
class Dropped(Outcome):
    obj: Nat


def valid(r: Record) -> Bool:
    match r:
        case EmptyRecord():
            return False
        case Captured(obj,saved,current,owner,held,_):
            return not (current==0) and (current==saved and (owner==obj and held))


def callback_object(r: Record) -> Maybe[Nat]:
    match r:
        case EmptyRecord():
            return Nothing()
        case Captured(obj,_,_,_,_,_):
            return Just(obj)


def candidate(r: Record) -> Maybe[Nat]:
    match r:
        case EmptyRecord():
            return Nothing()
        case Captured(_,_,current,_,_,_):
            return Just(current) if valid(r) else Nothing()


def classify(r: Record) -> Outcome:
    match r:
        case EmptyRecord():
            return NoHold()
        case Captured(obj,_,_,_,_,retire):
            return (Consumed(obj) if retire else Survivor(obj)) if valid(r) else Dropped(obj)


def outcomes(records: List[Record]) -> List[Outcome]:
    match records:
        case Nil():
            return Nil()
        case Cons(r,rest):
            return Cons(classify(r),outcomes(rest))
