
"""Terminal callback ticket projection.

The actual terminal queue first allocates all rows and retains the weakref
(or its wrapper). Under the graph lock target clearing precedes transfer
of each distinct nonnull callback from the owning field to its fresh row.
The terminal branch invokes the callback without a second retain, keeps
the row until calls finish, then releases callback and weakref exactly
once. Normal callback code cannot access the private native row.
The concurrent batch holds the very same graph lock for slot reads. Live
distinct weakref identities, complete/disjoint directory rows, private
row storage, valid counts, and successful queue creation are premises.
Cyclic callbacks and arbitrary user effects on unrelated owners are not
modeled by these terminal transitions. Only the fresh Prepared -> Taken
-> Called -> Released sequence is projected; the total definitions on
other states do not specify an additional runtime detachment or call.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data, Nat, Bool

class Ticket(Data):
    pass

@dataclass(frozen=True)
class Prepared(Ticket):
    pass

@dataclass(frozen=True)
class Taken(Ticket):
    pass

@dataclass(frozen=True)
class Called(Ticket):
    pass

@dataclass(frozen=True)
class Released(Ticket):
    pass

def detach(t:Ticket)->Ticket:
    match t:
        case Prepared(): return Taken()
        case _: return t

def invoke(t:Ticket)->Ticket:
    match t:
        case Taken(): return Called()
        case _: return t

def finish(t:Ticket)->Ticket:
    match t:
        case Called(): return Released()
        case _: return t

def field(t:Ticket)->Nat:
    match t:
        case Prepared(): return 1
        case _: return 0

def queue(t:Ticket)->Nat:
    match t:
        case Taken(): return 1
        case Called(): return 1
        case _: return 0

def debit(t:Ticket)->Nat:
    match t:
        case Released(): return 1
        case _: return 0

def total(t:Ticket)->Nat:
    return field(t)+queue(t)+debit(t)

def hold(t:Ticket)->Nat:
    match t:
        case Released(): return 0
        case _: return 1

def prepare(n:Nat)->list[Ticket]:
    match n:
        case 0: return []
        case _: return [Prepared(),*prepare(n-1)]

def detach_all(rows:list[Ticket])->list[Ticket]:
    match rows:
        case []: return []
        case [first,*rest]: return [detach(first),*detach_all(rest)]

def invoke_all(rows:list[Ticket])->list[Ticket]:
    match rows:
        case []: return []
        case [first,*rest]: return [invoke(first),*invoke_all(rest)]

def release_all(rows:list[Ticket])->list[Ticket]:
    match rows:
        case []: return []
        case [first,*rest]: return [finish(first),*release_all(rest)]

def fields(rows:list[Ticket])->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return field(first)+fields(rest)

def queues(rows:list[Ticket])->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return queue(first)+queues(rest)

def holds(rows:list[Ticket])->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return hold(first)+holds(rest)

def debits(rows:list[Ticket])->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return debit(first)+debits(rest)
