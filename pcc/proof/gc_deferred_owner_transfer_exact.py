"""Actual last-drop deferral changes custody, not the physical count.

The ordinary owner is consumed by the logical Release, but the source
may_defer path appends its original owner to the private queue and does
not execute the physical decrement. Adding the queue overlay to the
logical state makes every physical owner/count agree with the preceding
state, including the source last-count=1 case. No callback is counted
as having executed here.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Inl,Inr,trans,cong,monus
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.collector_clear import refs_to
from pcc.proof.callback_hold_ownership import append,refs_append
from pcc.proof.heap_safety import Heap,Sound,Release,Run,Then,Stop,perform,lowered,run_good
from pcc.proof.collection import into
from pcc.proof.gc_private_tail_count_step import header_positive
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.gc_deferred_owner_heap_overlay import queued,QueueLive,queued_sound
from pcc.proof.deferred_drop_scope_source import may_defer


def conserved(f:Fn[Nat,Nat],rows:List[Nat],u:Nat,v:Nat,positive:Eq[1<=f(u),True])->Eq[
        lowered(f,u)(v)+refs_to(v,append(rows,Cons(u,Nil()))),f(v)+refs_to(v,rows)]:
    split=cong(lambda n:lowered(f,u)(v)+n,refs_append(v,rows,Cons(u,Nil())))
    match look(v==u):
        case Inl(yes):
            match nat_eq_true(v,u,yes):
                case Refl():return trans(split,rewrite(nat_eq_refl(u),linear(positive)))
        case Inr(no):return trans(split,rewrite(no,rewrite(flipped_false(v,u,no),linear())))


def appended_live(h:Heap,rows:List[Nat],u:Nat,good:Sound[h],owned:Eq[1<=h.owners(u),True],live:QueueLive(h,rows),
        v:Nat,some:Eq[1<=refs_to(v,append(rows,Cons(u,Nil()))),True])->Eq[perform(h,Release(u)).live(v),True]:
    match look(v==u):
        case Inl(yes):
            match nat_eq_true(v,u,yes):
                case Refl():return good.owned(u)(owned)
        case Inr(no):
            singleton:Eq[refs_to(v,Cons(u,Nil())),0]=rewrite(no,Refl())
            split=trans(refs_append(v,rows,Cons(u,Nil())),cong(lambda n:refs_to(v,rows)+n,singleton))
            return live(v)(linear(some,split))


def actual_deferred_transfer(h:Heap,rows:List[Nat],u:Nat,good:Sound[h],live:QueueLive(h,rows),
        ordinary:Eq[1<=h.owners(u),True],last:Eq[queued(h,rows).counts(u),1])->And[
        Eq[may_defer(True,True,queued(h,rows).counts(u)),True],
        And[Sound[queued(perform(h,Release(u)),append(rows,Cons(u,Nil())))],
            And[Eq[h.counts(u),1],Eq[refs_to(u,rows),0]]]]:
    positive=header_positive(h.counts(u),h.owners(u),into(h.edges,u),h.held(u),ordinary,good.exact(u))
    run:Run[h,perform(h,Release(u))]=Then(Release(u),ordinary,Stop())
    logical=run_good(h,perform(h,Release(u)),run,good)
    after=queued_sound(perform(h,Release(u)),append(rows,Cons(u,Nil())),logical,
        lambda v:lambda some:appended_live(h,rows,u,good,ordinary,live,v,some))
    return Both(rewrite(last,Refl()),Both(after,Both(linear(positive,last),linear(positive,last))))


def physical_words_unchanged(h:Heap,rows:List[Nat],u:Nat,good:Sound[h],ordinary:Eq[1<=h.owners(u),True],v:Nat)->And[
        Eq[queued(perform(h,Release(u)),append(rows,Cons(u,Nil()))).counts(v),queued(h,rows).counts(v)],
        Eq[queued(perform(h,Release(u)),append(rows,Cons(u,Nil()))).owners(v),queued(h,rows).owners(v)]]:
    positive=header_positive(h.counts(u),h.owners(u),into(h.edges,u),h.held(u),ordinary,good.exact(u))
    return Both(conserved(h.counts,rows,u,v,positive),conserved(h.owners,rows,u,v,ordinary))
