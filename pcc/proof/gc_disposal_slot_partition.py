"""Construct the disposal reference split from the same physical Reads.

Reads enumerates strong slots once in source order. Role one is cleared
by the collector; the other strong slot role is the deallocation-owned
base. Borrowed role three and null/tagged words contribute neither list.
Addressless C-extension value discovery is a distinct path, not a slot.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,linear,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,trans,sym
from pcc.proof.memory import Memory,Slot,World,At,Field
from pcc.proof.collector_refinement import Layout,Reads,NoSlots,Weak,Plain,Strong,look
from pcc.proof.collector_clear import refs_to,tally_in
from pcc.proof.collector_settle import Split,into_object


def owned_words(k:Layout,m:Memory,slots:List[Slot],refs:List[Nat],r:Reads[k,m,slots,refs])->List[Nat]:
    match slots,r:
        case Nil(),NoSlots():return Nil()
        case Cons(Field(_,role),rest),Weak(_,more):
            return owned_words(k,m,rest,refs,more)
        case Cons(Field(_,role),rest),Plain(_,_,_,_,_,more):
            return owned_words(k,m,rest,refs,more)
        case Cons(Field(_,role),rest),Strong(_,_,_,more):
            match refs:
                case Cons(child,kids):
                    return Cons(child,owned_words(k,m,rest,kids,more)) if role==nonneg(1) else owned_words(k,m,rest,kids,more)


def base_words(k:Layout,m:Memory,slots:List[Slot],refs:List[Nat],r:Reads[k,m,slots,refs])->List[Nat]:
    match slots,r:
        case Nil(),NoSlots():return Nil()
        case Cons(Field(_,role),rest),Weak(_,more):
            return base_words(k,m,rest,refs,more)
        case Cons(Field(_,role),rest),Plain(_,_,_,_,_,more):
            return base_words(k,m,rest,refs,more)
        case Cons(Field(_,role),rest),Strong(_,_,_,more):
            match refs:
                case Cons(child,kids):
                    return base_words(k,m,rest,kids,more) if role==nonneg(1) else Cons(child,base_words(k,m,rest,kids,more))


def split_words(k:Layout,m:Memory,slots:List[Slot],refs:List[Nat],r:Reads[k,m,slots,refs],v:Nat)->Eq[
        refs_to(v,refs),refs_to(v,owned_words(k,m,slots,refs,r))+refs_to(v,base_words(k,m,slots,refs,r))]:
    match slots,r:
        case Nil(),NoSlots():return Refl()
        case Cons(Field(_,role),rest),Weak(_,more):
            return split_words(k,m,rest,refs,more,v)
        case Cons(Field(_,role),rest),Plain(_,_,_,_,_,more):
            return split_words(k,m,rest,refs,more,v)
        case Cons(Field(_,role),rest),Strong(_,_,_,more):
            match refs:
                case Cons(child,kids):
                    split=split_words(k,m,rest,kids,more,v)
                    match look(role==nonneg(1)),look(v==child):
                        case Inl(owns),Inl(same):return rewrite(owns,rewrite(same,linear(split)))
                        case Inl(owns),Inr(other):return rewrite(owns,rewrite(other,linear(split)))
                        case Inr(base),Inl(same):return rewrite(base,rewrite(same,linear(split)))
                        case Inr(base),Inr(other):return rewrite(base,rewrite(other,linear(split)))


def full_owned(w:World,k:Layout,m:Memory,refs:Fn[Nat,List[Nat]],
        reads:Pi[Nat,lambda u:Reads[k,m,w.slots_of(At(u,0)),refs(u)]])->Fn[Nat,List[Nat]]:
    return lambda u:owned_words(k,m,w.slots_of(At(u,0)),refs(u),reads(u))


def full_bases(w:World,k:Layout,m:Memory,refs:Fn[Nat,List[Nat]],
        reads:Pi[Nat,lambda u:Reads[k,m,w.slots_of(At(u,0)),refs(u)]])->Fn[Nat,List[Nat]]:
    return lambda u:base_words(k,m,w.slots_of(At(u,0)),refs(u),reads(u))


def split_from_same_reads(w:World,k:Layout,m:Memory,refs:Fn[Nat,List[Nat]],
        reads:Pi[Nat,lambda u:Reads[k,m,w.slots_of(At(u,0)),refs(u)]])->Split(
            refs,full_owned(w,k,m,refs,reads),full_bases(w,k,m,refs,reads)):
    return lambda u:lambda v:trans(into_object(u,refs(u),v),
        split_words(k,m,w.slots_of(At(u,0)),refs(u),reads(u),v))
