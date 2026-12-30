"""Projection of native-to-library FILE custody. The private maker constructs
a wrapper whose destructor does not close the borrowed lower; only the parent
can claim retirement. The graph transaction validates metadata, stream and
lower identity and current native open-chain admission before replacement.
The old lower has a local counted owner until after the transaction.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Nat, Data

class Route(Data): pass
@dataclass(frozen=True)
class Native(Route): pass
@dataclass(frozen=True)
class Library(Route): pass
@dataclass(frozen=True)
class Detached(Route): pass
@dataclass(frozen=True)
class Closed(Route): pass

class Right(Data): pass
@dataclass(frozen=True)
class Live(Right): pass
@dataclass(frozen=True)
class Pending(Right): pass
@dataclass(frozen=True)
class Spent(Right): pass
@dataclass(frozen=True)
class Standard(Right): pass

class State(Data): pass
@dataclass(frozen=True)
class S(State):
    route: Route
    lower: Nat
    stream: Nat
    metadata: Nat
    chain_open: Bool
    right: Right
    completions: Nat

class Snapshot(Data): pass
@dataclass(frozen=True)
class Saved(Snapshot):
    lower: Nat
    stream: Nat
    metadata: Nat

def matches(s:State,e:Snapshot)->Bool:
    match s.route:
        case Native():
            return s.chain_open and s.lower == e.lower and s.stream == e.stream and s.metadata == e.metadata
        case _: return False

def publish(s:State,e:Snapshot,wrapper:Nat,metadata:Nat)->State:
    if matches(s,e):
        return S(Library(),wrapper,0,metadata,s.chain_open,s.right,s.completions)
    return s

def discard(s:State)->State:
    return s

def detach(s:State)->State:
    match s.route:
        case Native():
            if s.chain_open:
                return S(Detached(),0,0,s.metadata,s.chain_open,s.right,s.completions)
            return s
        case _: return s

def claim_right(r:Right)->Right:
    match r:
        case Live(): return Pending()
        case _: return r

def close(s:State)->State:
    match s.route:
        case Native(): return S(Closed(),s.lower,0,s.metadata,False,claim_right(s.right),s.completions)
        case Library(): return S(Closed(),s.lower,0,s.metadata,False,claim_right(s.right),s.completions)
        case _: return s

def retire(s:State)->State:
    match s.right:
        case Pending():
            return S(s.route,s.lower,s.stream,s.metadata,s.chain_open,Spent(),s.completions+1)
        case _: return s

def outstanding(r:Right)->Nat:
    match r:
        case Live(): return 1
        case Pending(): return 1
        case _: return 0

def total(s:State)->Nat:
    return s.completions+outstanding(s.right)

class Move(Data): pass
@dataclass(frozen=True)
class Publish(Move):
    expected: Snapshot
    wrapper: Nat
    metadata: Nat
@dataclass(frozen=True)
class Discard(Move): pass
@dataclass(frozen=True)
class Detach(Move): pass
@dataclass(frozen=True)
class Close(Move): pass
@dataclass(frozen=True)
class Retire(Move): pass

def step(s:State,m:Move)->State:
    match m:
        case Publish(expected,wrapper,metadata): return publish(s,expected,wrapper,metadata)
        case Discard(): return discard(s)
        case Detach(): return detach(s)
        case Close(): return close(s)
        case Retire(): return retire(s)

def run(s:State,moves:list[Move])->State:
    match moves:
        case []: return s
        case [first,*rest]: return run(step(s,first),rest)
