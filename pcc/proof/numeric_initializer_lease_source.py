"""Selected numeric initializer's read, retain and release cut.

The sole-carrier admission is freshly read after arbitrary allocator code.
For a shared runtime the reader holds the actual graph lease across the
borrowed compiled-method-table lookup and counted root store. The numeric
result retains its class; the valid method is kept by the class until a
namespace writer can progress. Class method table mutation/reallocation
uses the same graph lease. The slot is empty after releasing the allocator,
so obtaining the owner does not drop a previous method. Only after release
may the Python initializer run. A nonfunction/missing lookup takes no owner.
The already proven counts word and graph-lock contracts are premises; this
cut excludes unrelated generic lookup paths and nonnumeric layouts.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Nat, Data
from pcc.proof.prelude import Maybe, Just, Nothing

class State(Data):
    pass
@dataclass(frozen=True)
class S(State):
    alone:Bool
    lease:Bool
    table:Nat
    borrowed:Nat
    retained:Nat

def acquire(alone:Bool,table:Nat)->State:
    return S(alone,not alone,table,0,0)

def writer(s:State,new:Nat)->State:
    match s:
        case S(a,l,t,b,r):
            return s if a or l else S(a,l,new,b,r)

def lookup(s:State)->Maybe[State]:
    match s:
        case S(a,l,t,b,r):
            return Just(S(a,l,t,t,r)) if a or l else Nothing()

def retain(s:State,valid:Bool)->Maybe[State]:
    match s:
        case S(a,l,t,b,r):
            if not (a or l): return Nothing()
            if not valid: return Just(S(a,l,t,b,0))
            if not b==t: return Nothing()
            return Just(S(a,l,t,b,b)) if 0<b and r==0 else Nothing()

def unlock(s:State)->State:
    match s:
        case S(a,l,t,b,r): return S(a,False,t,b,r)

def ready_to_invoke(s:State)->Bool:
    match s:
        case S(a,l,t,b,r): return not l and 0<r
