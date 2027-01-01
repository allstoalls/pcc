"""Actual short-circuit identity reads for every revalidation decision.

The metadata run previously carried a rejected boolean. This witness
ties it to one of the real source tests: fresh index miss, different
saved node, different owner, or absent hold. Null saved/owner pointers
are represented separately from nonnull block identities. The accepted
case needs the same actual index/read/hold facts. These are stable-world
read witnesses; connecting all index storage mutations remains separate.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data,Fn,Type,rewrite,suc,nonneg,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,Unit,List,Nil,Cons,sym,trans,cong,Empty,Inl,Inr
from pcc.proof.memory import Memory,World,At,Null,Link,Flags,State,Count
from pcc.proof.collector_batch import held_flag,length
from pcc.proof.collector_refinement import and_false,look,distinct
from pcc.proof.arithmetic import nat_eq_refl,both,not_of_false
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,valid
from pcc.proof.callback_hold_ownership import checked_current


class ReadCase[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,record:Record,zero:Bool,f:Flags](Data):pass


@dataclass(frozen=True)
class ReadEmpty[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,zero:Bool,f:Flags](
        ReadCase[w,m,desk,start,b,i,EmptyRecord(),zero,f]):
    obj:Eq[m.heap(b)(i*16),Link(Null())]


@dataclass(frozen=True)
class ReadMissing[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,owner:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags](
        ReadCase[w,m,desk,start,b,i,Captured(q,saved,0,owner,held,retire),zero,f]):
    obj:Eq[m.heap(b)(i*16),Link(At(q,0))]
    miss:Eq[w.node_of(At(q,0)),Null()]


@dataclass(frozen=True)
class ReadChanged[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,node:Nat,owner:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags](
        ReadCase[w,m,desk,start,b,i,Captured(q,saved,node,owner,held,retire),zero,f]):
    obj:Eq[m.heap(b)(i*16),Link(At(q,0))]
    indexed:Eq[w.node_of(At(q,0)),At(node,0)]
    nonnull:Eq[node==0,False]
    row:Eq[m.heap(desk)(start+i*8),Link(At(saved,0))]
    changed:Eq[node==saved,False]


@dataclass(frozen=True)
class ReadCleared[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,node:Nat,owner:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags](
        ReadCase[w,m,desk,start,b,i,Captured(q,0,node,owner,held,retire),zero,f]):
    obj:Eq[m.heap(b)(i*16),Link(At(q,0))]
    indexed:Eq[w.node_of(At(q,0)),At(node,0)]
    nonnull:Eq[node==0,False]
    row:Eq[m.heap(desk)(start+i*8),Link(Null())]


@dataclass(frozen=True)
class ReadWrongOwner[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,node:Nat,owner:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags](
        ReadCase[w,m,desk,start,b,i,Captured(q,node,node,owner,held,retire),zero,f]):
    obj:Eq[m.heap(b)(i*16),Link(At(q,0))]
    indexed:Eq[w.node_of(At(q,0)),At(node,0)]
    nonnull:Eq[node==0,False]
    row:Eq[m.heap(desk)(start+i*8),Link(At(node,0))]
    actual:Eq[m.heap(node)(0),Link(At(owner,0))]
    changed:Eq[owner==q,False]


@dataclass(frozen=True)
class ReadNoOwner[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,node:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags](
        ReadCase[w,m,desk,start,b,i,Captured(q,node,node,0,held,retire),zero,f]):
    obj:Eq[m.heap(b)(i*16),Link(At(q,0))]
    indexed:Eq[w.node_of(At(q,0)),At(node,0)]
    nonnull:Eq[node==0,False]
    row:Eq[m.heap(desk)(start+i*8),Link(At(node,0))]
    actual:Eq[m.heap(node)(0),Link(Null())]
    changed:Eq[0==q,False]


@dataclass(frozen=True)
class ReadNoHold[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,node:Nat,retire:Bool,zero:Bool,f:Flags](
        ReadCase[w,m,desk,start,b,i,Captured(q,node,node,q,False,retire),zero,f]):
    obj:Eq[m.heap(b)(i*16),Link(At(q,0))]
    indexed:Eq[w.node_of(At(q,0)),At(node,0)]
    nonnull:Eq[node==0,False]
    row:Eq[m.heap(desk)(start+i*8),Link(At(node,0))]
    actual:Eq[m.heap(node)(0),Link(At(q,0))]
    flags:Eq[m.heap(node)(16),State(f)]
    no_hold:Eq[held_flag(f),False]


@dataclass(frozen=True)
class ReadAccepted[w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,node:Nat,retire:Bool,zero:Bool,f:Flags](
        ReadCase[w,m,desk,start,b,i,Captured(q,node,node,q,True,retire),zero,f]):
    obj:Eq[m.heap(b)(i*16),Link(At(q,0))]
    indexed:Eq[w.node_of(At(q,0)),At(node,0)]
    nonnull:Eq[node==0,False]
    row:Eq[m.heap(desk)(start+i*8),Link(At(node,0))]
    actual:Eq[m.heap(node)(0),Link(At(q,0))]
    flags:Eq[m.heap(node)(16),State(f)]
    hold:Eq[held_flag(f),True]
    state:Nat
    state_word:Eq[m.heap(b)(i*16+8),Count(nonneg(state))]
    zero_bit:Eq[state==1,zero]


def decision(w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,record:Record,zero:Bool,f:Flags,
        observed:ReadCase[w,m,desk,start,b,i,record,zero,f])->Bool:
    match observed:
        case ReadAccepted(_,_,_,_,_,_,_,_,_,_):return True
        case _:return False


def rejected(record:Record,contradiction:Fn[Eq[valid(record),True],Empty])->Eq[False,valid(record)]:
    match look(valid(record)):
        case Inr(no):return sym(no)
        case Inl(yes):
            bad=contradiction(yes)
            return impossible(bad)


def missing_hold(q:Nat,node:Nat,retire:Bool,yes:Eq[valid(Captured(q,node,node,q,False,retire)),True])->Empty:
    bad=checked_current(q,node,node,q,False,retire,yes).right.right.right
    return impossible(bad)


def actual_decision(w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,record:Record,zero:Bool,f:Flags,
        observed:ReadCase[w,m,desk,start,b,i,record,zero,f])->Eq[
            decision(w,m,desk,start,b,i,record,zero,f,observed),valid(record)]:
    match record,observed:
        case EmptyRecord(),ReadEmpty(_):return Refl()
        case Captured(_,_,0,_,_,_),ReadMissing(_,_):return Refl()
        case Captured(q,saved,node,owner,held,retire),ReadChanged(_,_,nonnull,_,changed):
            return rejected(Captured(q,saved,node,owner,held,retire),lambda yes:distinct(
                node,saved,changed,checked_current(q,saved,node,owner,held,retire,yes).right.left))
        case Captured(q,0,node,owner,held,retire),ReadCleared(_,_,nonnull,_):
            return rejected(Captured(q,0,node,owner,held,retire),lambda yes:distinct(
                node,0,nonnull,checked_current(q,0,node,owner,held,retire,yes).right.left))
        case Captured(q,_,node,owner,held,retire),ReadWrongOwner(_,_,nonnull,_,_,changed):
            return rejected(Captured(q,node,node,owner,held,retire),lambda yes:distinct(
                owner,q,changed,checked_current(q,node,node,owner,held,retire,yes).right.right.left))
        case Captured(q,_,node,0,held,retire),ReadNoOwner(_,_,nonnull,_,_,changed):
            return rejected(Captured(q,node,node,0,held,retire),lambda yes:distinct(
                0,q,changed,checked_current(q,node,node,0,held,retire,yes).right.right.left))
        case Captured(q,_,node,_,False,retire),ReadNoHold(_,_,nonnull,_,_,_,_):
            return rejected(Captured(q,node,node,q,False,retire),lambda yes:missing_hold(q,node,retire,yes))
        case Captured(q,_,node,_,True,retire),ReadAccepted(_,_,nonnull,_,_,_,_,_,_,_):
            return sym(both(not_of_false(node==0,nonnull),both(nat_eq_refl(node),both(nat_eq_refl(q),Refl()))))
