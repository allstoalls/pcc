"""Successful source _prepare_subset projection in a stable stopped view.

The actual loop validates both the current index and the node's object
identity, excludes the full-view/candidate bits and appends one record
while setting the candidate bit. Records are address hints, not
counted holds. Allocation failure returns -1 before publishing; this
projection describes the successful array and candidate-bit changes.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data
from pcc.proof.prelude import List,Cons,Nil,Maybe,Just,Nothing

class Candidate(Data):pass

@dataclass(frozen=True)
class Hint(Candidate):
    obj:Nat
    node:Nat

class Prepared(Data):pass

@dataclass(frozen=True)
class Selected(Prepared):
    rows:List[Candidate]
    marked:Fn[Nat,Bool]

def names(value:Maybe[Nat],wanted:Nat)->Bool:
    match value:
        case Nothing():return False
        case Just(found):return found==wanted

def eligible(p:Candidate,index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->Bool:
    return names(index(p.obj),p.node) and (names(owner(p.node),p.obj) and not (marked(p.node) or full(p.node)))

def tagged(marked:Fn[Nat,Bool],node:Nat)->Fn[Nat,Bool]:
    return lambda q:node==q or marked(q)

def select(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->Prepared:
    match hints:
        case Nil():return Selected(Nil(),marked)
        case Cons(p,rest):
            if eligible(p,index,owner,full,marked):
                tail=select(rest,index,owner,full,tagged(marked,p.node))
                return Selected(Cons(p,tail.rows),tail.marked)
            return select(rest,index,owner,full,marked)
