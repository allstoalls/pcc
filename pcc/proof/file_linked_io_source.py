"""Projection of one private linked close action on its native layer group.

Actual active counts are summed by the admission test "any active". Each
admitted layer stores one counted wrapper owner; the action identity and
mode are shared by the entire group under the graph lease. A successful
claim gives exclusive guarded I/O to the logical closing execution.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,Data
from pcc.proof.prelude import List,Cons,Nil
from dataclasses import dataclass

class Phase(Data): pass
@dataclass(frozen=True)
class Idle(Phase): pass
@dataclass(frozen=True)
class Pending(Phase): pass
@dataclass(frozen=True)
class Closing(Phase): pass
@dataclass(frozen=True)
class Retired(Phase): pass

class Action(Data): pass
@dataclass(frozen=True)
class A(Action):
    phase:Phase
    wrapper:Nat
    owner:Nat
    retained:Nat
    claims:Nat

def initial()->Action:
    return A(Idle(),0,0,0,0)

def any_busy(counts:List[Nat])->Bool:
    match counts:
        case Nil(): return False
        case Cons(n,rest): return n!=0 or any_busy(rest)

def layers(counts:List[Nat])->Nat:
    match counts:
        case Nil(): return 0
        case Cons(_,rest): return 1+layers(rest)

def schedule(s:Action,counts:List[Nat],wrapper:Nat,owner:Nat)->Action:
    match s:
        case A(Idle(),_,_,_,n):
            if any_busy(counts): return A(Pending(),wrapper,0,layers(counts),n)
            return A(Closing(),wrapper,owner,layers(counts),n+1)
        case A(Pending(),old,_,r,n):
            if old!=wrapper or any_busy(counts): return s
            return A(Closing(),old,owner,r,n+1)
        case _: return s

def can_admit(s:Action,identity:Nat)->Bool:
    match s:
        case A(Idle(),_,_,_,_): return True
        # A closed object's guard may acquire a count; the ordinary open
        # check refuses actual I/O. This projects the admission mode alone.
        case A(Retired(),_,_,_,_): return True
        case A(Closing(),_,owner,_,_): return identity==owner
        case _: return False

def finish(s:Action)->Action:
    match s:
        case A(Closing(),_,_,_,n): return A(Retired(),0,0,0,n)
        case _: return s

def owners(s:Action)->Nat:
    match s:
        case A(_,_,_,r,_): return r

def dropped_owners(s:Action)->Nat:
    match s:
        case A(Closing(),_,_,r,_): return r
        case _: return 0

def claims(s:Action)->Nat:
    match s:
        case A(_,_,_,_,n): return n

def right(s:Action)->Nat:
    match s:
        case A(Idle(),_,_,_,n): return n+1
        case A(Pending(),_,_,_,n): return n+1
        case A(_,_,_,_,n): return n

class Move(Data): pass
@dataclass(frozen=True)
class Request(Move):
    counts:List[Nat]
    wrapper:Nat
    owner:Nat
@dataclass(frozen=True)
class Finish(Move): pass

def advance(s:Action,m:Move)->Action:
    match m:
        case Request(counts,wrapper,owner): return schedule(s,counts,wrapper,owner)
        case Finish(): return finish(s)

def run(s:Action,moves:List[Move])->Action:
    match moves:
        case Nil(): return s
        case Cons(m,rest): return run(advance(s,m),rest)

# The direct private open maker owns GC close; the recode maker gives it
# to the native parent. Ordinary independently-created wrappers retain
# the ordinary finalizer. Failed/closed property checks do not dispatch.
class FinalizerRoute(Data): pass
@dataclass(frozen=True)
class SkipClose(FinalizerRoute): pass
@dataclass(frozen=True)
class OrdinaryClose(FinalizerRoute): pass
@dataclass(frozen=True)
class ReserveNative(FinalizerRoute): pass

def finalizer_route(parent:Bool,direct:Bool,usable:Bool,closed:Bool)->FinalizerRoute:
    if parent or not usable or closed: return SkipClose()
    if direct: return ReserveNative()
    return OrdinaryClose()

def finalizer_request(s:Action,counts:List[Nat],wrapper:Nat,owner:Nat,
                      parent:Bool,direct:Bool,usable:Bool,closed:Bool)->Action:
    match finalizer_route(parent,direct,usable,closed):
        case ReserveNative(): return schedule(s,counts,wrapper,owner)
        case _: return s

def marker_after_rebind(previous:Bool,same:Bool)->Bool:
    if same: return previous
    return False
