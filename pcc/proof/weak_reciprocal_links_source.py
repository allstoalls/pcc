
"""Oriented link maps for ordinary/late weakref and target-bucket lists.

A null forward predecessor denotes the real head pointer, not a node
at address zero. The reverse orientation has a virtual endpoint tail
witness; when a real next field is null there is no physical store to a
null node, and the virtual tail changes with the sequence. Every nonzero
entry/weakref denotes a distinct live record in an admitted graph/STW
scope. The map models one orientation of the real raw pointer words,
not arbitrary addresses.

Insertion splits one edge; unlink bypasses a node and clears its private
links; a directory unlink frees rather than writes the detached fields,
so the cleared detached row is just an inaccessible logical endpoint.
Relocation has three distinct write locations. Restoration splices the
old ordinary head after the last late entry while the global late head
becomes null. Exact endpoints, graph ownership, disjoint live identities
and correct reverse ownership are premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,suc
from pcc.proof.allocator_rehash_source import word
from pcc.proof.prelude import List,Cons,Nil

def initial_head()->Nat:
    return 0

def bypass(old:Fn[Nat,Nat],pred:Nat,node:Nat,q:Nat)->Nat:
    return word(lambda i:word(old,pred,old(node),i),node,0,q)

def insert(old:Fn[Nat,Nat],pred:Nat,node:Nat,q:Nat)->Nat:
    return word(lambda i:word(old,node,old(pred),i),pred,node,q)

def direct_relocate(old:Fn[Nat,Nat],previous:Nat,node:Nat,following:Nat,q:Nat)->Nat:
    return word(lambda i:word(lambda j:word(old,previous,old(node),j),node,old(following),i),
                following,node,q)

def restore_forward(old:Fn[Nat,Nat],main:Nat,late:Nat,tail:Nat,q:Nat)->Nat:
    return word(lambda i:word(lambda j:word(old,tail,old(main),j),main,old(late),i),
                late,0,q)

def restore_backward(prev:Fn[Nat,Nat],old_head:Nat,tail:Nat,q:Nat)->Nat:
    return prev(q) if old_head==0 else word(prev,old_head,tail,q)

def linearize(items:List[Nat])->list[Nat]:
    match items:
        case Nil(): return []
        case Cons(x,rest): return [x,*linearize(rest)]

def chain_size(items:List[Nat])->Nat:
    match items:
        case Nil(): return 0
        case Cons(_,rest): return suc(chain_size(rest))

def walk(next:Fn[Nat,Nat],current:Nat,bound:Nat)->list[Nat]:
    match bound:
        case 0: return []
        case _:
            node=next(current)
            if node==0: return []
            return [node,*walk(next,node,bound-1)]

def walk_end(next:Fn[Nat,Nat],current:Nat,bound:Nat)->Nat:
    match bound:
        case 0: return next(current)
        case _:
            node=next(current)
            if node==0: return 0
            return walk_end(next,node,bound-1)
