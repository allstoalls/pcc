"""Counted physical root-slot ownership implies every named root is live.

The counted slot multiset comes from the actual root publication reads.
A single owner cannot silently stand in for two independently counted
slots: the ledger includes every occurrence. A temporary producer or
displaced credit is counted separately from those slots.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,nonneg,linear
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,cong,trans,sym
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import Member,First,Later,inside,tally,tally_hit,tally_more
from pcc.proof.collector_verdict import join,from_object
from pcc.proof.materialized_census import as_batch
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.gc_root_publication_ledger import Ledger,credits,all_sources
from pcc.proof.gc_root_owner_witnesses import Protection,CountedCredit,RootSlots,RootEnd,RootNamed,protected_slots
from pcc.proof.gc_actual_root_roster_live import SlotsLive


def root_has_count(refs:List[Nat],v:Nat,here:Member[v,refs])->Eq[
        1<=inside(all_sources,join(from_object(0,refs),Nil()),v),True]:
    match refs,here:
        case Cons(_,rest),First():
            return tally_hit(v==v,inside(all_sources,join(from_object(0,rest),Nil()),v),nat_eq_refl(v))
        case Cons(q,rest),Later(tail):
            return tally_more(q==v,inside(all_sources,join(from_object(0,rest),Nil()),v),root_has_count(rest,v,tail))


def counted_slot_credit(h:Heap,refs:List[Nat],temporary:Nat,other:Fn[Nat,Nat],ledger:Ledger(h,refs,temporary,other),
        v:Nat,here:Member[v,refs])->Protection[h,v]:
    some=tally_more(temporary==v,inside(all_sources,join(from_object(0,refs),Nil()),v),root_has_count(refs,v,here))
    total:Eq[1<=credits(refs,temporary,other,v),True]=linear(some)
    return CountedCredit(trans(cong(lambda n:1<=n,ledger(v)),total))


def counted_roster(h:Heap,refs:List[Nat],credits_for:Pi[Nat,lambda v:Fn[Member[v,refs],Protection[h,v]]])->RootSlots[h,as_batch(refs)]:
    match refs:
        case Nil():return RootEnd()
        case Cons(v,rest):
            return RootNamed(credits_for(v)(First()),counted_roster(h,rest,lambda q:lambda member:credits_for(q)(Later(member))))


def actual_roots_from_ledger(h:Heap,refs:List[Nat],temporary:Nat,other:Fn[Nat,Nat],ledger:Ledger(h,refs,temporary,other),
        good:Sound[h])->SlotsLive(h.live,as_batch(refs)):
    roots=counted_roster(h,refs,lambda v:lambda here:counted_slot_credit(h,refs,temporary,other,ledger,v,here))
    return protected_slots(h,as_batch(refs),good,roots)
