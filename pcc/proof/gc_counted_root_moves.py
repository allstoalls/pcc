"""Counted root publication and ownership-transfer refinement.

A counted root is part of Heap.owners, not Heap.edges. A retaining
replacement takes one credit before publication and drops the displaced
credit afterwards. A transfer changes the location of an existing
credit, not its count. An uncounted return slot is deliberately not
modeled here. Source witnesses distinguish reference-count preparation
from finalization and the special deferred-last-owner branch.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,linear,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import look
from pcc.proof.heap_safety import Heap,Sound,Acquire,Release,Run,Then,Stop,perform,raised,run_good
from pcc.proof.gc_mutator_field_moves import retained_positive,raise_preserves_positive


def root_replaced(h:Heap,old:Nat,new:Nat)->Heap:
    return perform(perform(h,Acquire(new)),Release(old))


def root_retain_publish(h:Heap,new:Nat,live:Eq[h.live(new),True])->Run[h,perform(h,Acquire(new))]:
    return Then(Acquire(new),live,Stop())


def root_retaining_replace(h:Heap,old:Nat,new:Nat,live:Eq[h.live(new),True],
        owned:Eq[1<=h.owners(old),True])->Run[h,root_replaced(h,old,new)]:
    return Then(Acquire(new),live,Then(Release(old),raise_preserves_positive(h.owners,new,old,owned),Stop()))


def root_transferred(h:Heap,old:Nat)->Heap:
    return perform(h,Release(old))


def root_transfer_replace(h:Heap,old:Nat,new:Nat,owned:Eq[1<=h.owners(old),True],
        producer:Eq[1<=h.owners(new),True])->Run[h,root_transferred(h,old)]:
    return Then(Release(old),owned,Stop())


def root_same_retaining(h:Heap)->Run[h,h]:
    return Stop()


def root_transfer_same_retains_owner(h:Heap,v:Nat,two:Eq[2<=h.owners(v),True])->Eq[
        1<=root_transferred(h,v).owners(v),True]:
    return rewrite(nat_eq_refl(v),linear(two))


def root_transfer_different_retains_owner(h:Heap,old:Nat,new:Nat,
        different:Eq[old==new,False],producer:Eq[1<=h.owners(new),True])->Eq[
        1<=root_transferred(h,old).owners(new),True]:
    return rewrite(different,producer)


def root_replacement_sound(h:Heap,old:Nat,new:Nat,good:Sound[h],live:Eq[h.live(new),True],
        owned:Eq[1<=h.owners(old),True])->Sound[root_replaced(h,old,new)]:
    return run_good(h,root_replaced(h,old,new),root_retaining_replace(h,old,new,live,owned),good)
