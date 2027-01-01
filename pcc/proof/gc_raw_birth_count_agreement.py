"""A successful fresh raw birth derives the new count and keeps old headers.

The memory identity is fresh and was not live in the source ownership
history. Registry publication is separate from this header projection.
No body reference, failed allocation, slab reuse, or reclaim is assumed.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,rewrite,linear
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,cong,sym,trans,subst,absurd
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.memory import Memory,At,Count,same_ptr
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.heap_safety import Heap,Sound,Allocate,perform,Run,Then,Stop,run_good
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_refcount_word_agreement import CountWords,flipped_false
from pcc.proof.gc_snapshot_owner_agreement import counted_live
from pcc.proof.managed_registry_heap import born_memory
from pcc.proof.raw_birth_header_source import birth_header


def unallocated_count(h:Heap,v:Nat,good:Sound[h],fresh:Eq[h.live(v),False])->Eq[h.counts(v),0]:
    match look(1<=h.counts(v)):
        case Inl(positive):return absurd(true_is_false(h.live(v),counted_live(h,v,good,positive),fresh))
        case Inr(zero):return linear(zero)


def new_header(h:Heap,m:Memory,size:Nat,good:Sound[h],fresh:Eq[h.live(m.next),False])->Eq[
        birth_header(m,size).heap(m.next)(0),Count(nonneg(perform(h,Allocate(m.next)).counts(m.next))) ]:
    old=unallocated_count(h,m.next,good,fresh)
    exact:Eq[Count(nonneg(1)),Count(nonneg(perform(h,Allocate(m.next)).counts(m.next)))]=rewrite(nat_eq_refl(m.next),rewrite(old,Refl()))
    return trans(put_here(born_memory(m,size),m.next,0,Count(nonneg(1))),exact)


def birth_words(h:Heap,m:Memory,size:Nat,good:Sound[h],fresh:Eq[h.live(m.next),False],words:CountWords(h,m),
        q:Nat,live:Eq[perform(h,Allocate(m.next)).live(q),True])->Eq[
        birth_header(m,size).heap(q)(0),Count(nonneg(perform(h,Allocate(m.next)).counts(q))) ]:
    match look(q==m.next):
        case Inl(yes):
            return subst(lambda v:Eq[birth_header(m,size).heap(v)(0),Count(nonneg(perform(h,Allocate(m.next)).counts(v)))],
                sym(nat_eq_true(q,m.next,yes)),new_header(h,m,size,good,fresh))
        case Inr(no):
            apart:Eq[same_ptr(At(q,0),At(m.next,0)),False]=rewrite(no,Refl())
            same_live:Eq[perform(h,Allocate(m.next)).live(q),h.live(q)]=rewrite(flipped_false(q,m.next,no),Refl())
            old:Eq[h.live(q),True]=trans(sym(same_live),live)
            unchanged:Eq[born_memory(m,size).heap(q)(0),m.heap(q)(0)]=rewrite(no,Refl())
            same:Eq[Count(nonneg(h.counts(q))),Count(nonneg(perform(h,Allocate(m.next)).counts(q)))]=rewrite(flipped_false(q,m.next,no),Refl())
            return trans(put_away(born_memory(m,size),m.next,0,Count(nonneg(1)),q,0,apart),
                trans(unchanged,trans(words(q)(old),same)))


def actual_birth_words(h:Heap,m:Memory,size:Nat,good:Sound[h],fresh:Eq[h.live(m.next),False],
        valid_size:Eq[16<=size,True],words:CountWords(h,m))->And[
            Sound[perform(h,Allocate(m.next))],CountWords(perform(h,Allocate(m.next)),birth_header(m,size))]:
    run:Run[h,perform(h,Allocate(m.next))]=Then(Allocate(m.next),fresh,Stop())
    return Both(run_good(h,perform(h,Allocate(m.next)),run,good),
        lambda q:lambda live:birth_words(h,m,size,good,fresh,words,q,live))
