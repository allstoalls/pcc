"""Relate admitted raw allocation identities to actual live header storage.

Object identity is the logical allocation block, not its reusable
machine address. The object roster is monotone over these identities;
retirement clears its storage. Non-object blocks are excluded from the
roster. The relation composes only when the roster comes from the
actual successful object publications, not an arbitrary live bitmap.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,cong,sym,trans,subst
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.memory import Memory,At,Count,same_ptr,is_gone
from pcc.proof.heap_safety import Heap,Allocate,Dispose,perform,with_one
from pcc.proof.collector_refinement import look,and_false
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.managed_registry_heap import born_memory,retired_memory
from pcc.proof.raw_birth_header_source import birth_header


def ObjectLive(h:Heap,m:Memory,objects:Fn[Nat,Bool])->Type:
    return Pi[Nat,lambda q:Eq[h.live(q),objects(q) and not is_gone(m.heap(q)(0))]]


def birth_live_identity(h:Heap,m:Memory,size:Nat,objects:Fn[Nat,Bool],
        prior:ObjectLive(h,m,objects),q:Nat)->Eq[
            perform(h,Allocate(m.next)).live(q),
            with_one(objects,m.next)(q) and not is_gone(birth_header(m,size).heap(q)(0))]:
    match look(q==m.next):
        case Inl(yes):
            same=nat_eq_true(q,m.next,yes)
            live:Eq[perform(h,Allocate(m.next)).live(m.next),True]=rewrite(nat_eq_refl(m.next),Refl())
            word=put_here(born_memory(m,size),m.next,0,Count(nonneg(1)))
            rhs:Eq[with_one(objects,m.next)(m.next) and not is_gone(birth_header(m,size).heap(m.next)(0)),True]=rewrite(
                nat_eq_refl(m.next),Refl())
            return subst(lambda v:Eq[perform(h,Allocate(m.next)).live(v),
                with_one(objects,m.next)(v) and not is_gone(birth_header(m,size).heap(v)(0))],sym(same),trans(live,sym(rhs)))
        case Inr(other):
            opposite=flipped_false(q,m.next,other)
            apart:Eq[same_ptr(At(q,0),At(m.next,0)),False]=rewrite(other,Refl())
            carved_unchanged:Eq[born_memory(m,size).heap(q)(0),m.heap(q)(0)]=rewrite(other,Refl())
            memory_same=trans(put_away(born_memory(m,size),m.next,0,Count(nonneg(1)),q,0,apart),carved_unchanged)
            return rewrite(opposite,trans(prior(q),sym(cong(lambda word:objects(q) and not is_gone(word),memory_same))))


def retirement_live_identity(h:Heap,m:Memory,v:Nat,objects:Fn[Nat,Bool],
        prior:ObjectLive(h,m,objects),q:Nat)->Eq[
            perform(h,Dispose(v)).live(q),objects(q) and not is_gone(retired_memory(m,v).heap(q)(0))]:
    match look(q==v):
        case Inl(yes):
            same=nat_eq_true(q,v,yes)
            live:Eq[perform(h,Dispose(v)).live(v),False]=rewrite(nat_eq_refl(v),Refl())
            gone:Eq[is_gone(retired_memory(m,v).heap(v)(0)),True]=rewrite(nat_eq_refl(v),Refl())
            rhs:Eq[objects(v) and not is_gone(retired_memory(m,v).heap(v)(0)),False]=trans(cong(lambda b:objects(v) and not b,gone),and_false(objects(v)))
            return subst(lambda x:Eq[perform(h,Dispose(v)).live(x),
                objects(x) and not is_gone(retired_memory(m,v).heap(x)(0))],sym(same),trans(live,sym(rhs)))
        case Inr(other):
            opposite=flipped_false(q,v,other)
            memory_same:Eq[retired_memory(m,v).heap(q)(0),m.heap(q)(0)]=rewrite(other,Refl())
            return rewrite(opposite,trans(prior(q),sym(cong(lambda word:objects(q) and not is_gone(word),memory_same))))
