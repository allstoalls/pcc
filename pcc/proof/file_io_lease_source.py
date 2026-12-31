"""One native FILE's active, retiring and close-claim accounting.

The active count denotes admitted operation slots; the retiring count
denotes slots whose active count was dropped but whose root remains live
until retirement callbacks have completed. All counter/claim transitions
are serialized by the graph lease. Only a successful logical close claim
can proceed to the existing stream-custody retirement.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Nat,Data
from pcc.proof.prelude import List,Cons,Nil

class FileLease(Data): pass
@dataclass(frozen=True)
class F(FileLease):
    active:Nat
    retiring:Nat
    pending:Bool
    closed:Bool
    claims:Nat

def initial()->FileLease:
    return F(0,0,False,False,0)

def roots(s:FileLease)->Nat:
    match s:
        case F(a,r,_,_,_): return a+r

def admitted(s:FileLease)->FileLease:
    match s:
        case F(a,r,p,c,n):
            return s if p else F(a+1,r,p,c,n)

def begin_leave(s:FileLease)->FileLease:
    match s:
        case F(a,r,p,c,n):
            if a==0: return s
            return F(a-1,r+1,p,c,n)

def finish_leave(s:FileLease)->FileLease:
    match s:
        case F(a,r,p,c,n):
            if r==0: return s
            return F(a,r-1,p,c,n)

def ready(s:FileLease)->Bool:
    match s:
        case F(a,_,p,_,_): return a==0 and p

def gc_close(s:FileLease)->FileLease:
    match s:
        case F(a,r,p,c,n):
            if c: return s
            if a==0: return F(a,r,False,True,n+1)
            return F(a,r,True,False,n)

def claims(s:FileLease)->Nat:
    match s:
        case F(_,_,_,_,n): return n

def total(s:FileLease)->Nat:
    match s:
        case F(_,_,_,c,n): return n+(0 if c else 1)

class Move(Data): pass
@dataclass(frozen=True)
class Admit(Move): pass
@dataclass(frozen=True)
class BeginLeave(Move): pass
@dataclass(frozen=True)
class FinishLeave(Move): pass
@dataclass(frozen=True)
class Close(Move): pass

def advance(s:FileLease,m:Move)->FileLease:
    match m:
        case Admit(): return admitted(s)
        case BeginLeave(): return begin_leave(s)
        case FinishLeave(): return finish_leave(s)
        case Close(): return gc_close(s)

def run(s:FileLease,moves:List[Move])->FileLease:
    match moves:
        case Nil(): return s
        case Cons(m,rest): return run(advance(s,m),rest)
