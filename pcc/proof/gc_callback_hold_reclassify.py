"""Reclassify a dropped callback hold without changing its physical count.

The original record retains one owner even when its current node lookup
fails. That reference is no longer the valid candidate's held bit; it is
an ordinary outstanding credit, released by the saved-record suffix.
The two abstract accounting moves are a proof of the net transfer, not
two runtime refcount writes.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,linear,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import look
from pcc.proof.heap_safety import Heap,Run,Then,Stop,Sound,Acquire,Release,Unhold,perform,run_good,raised
from pcc.proof.gc_mutator_field_moves import retained_positive
from pcc.proof.callback_hold_ownership_source import Captured,Dropped,classify,valid
from pcc.proof.callback_hold_ownership import unvalidated_retains_original


def reclassified(h:Heap,v:Nat)->Heap:
    return perform(perform(h,Acquire(v)),Unhold(v))


def reclassified_run(h:Heap,v:Nat,live:Eq[h.live(v),True],held:Eq[h.held(v),True])->Run[h,reclassified(h,v)]:
    return Then(Acquire(v),live,Then(Unhold(v),held,Stop()))


def reclassified_count(h:Heap,v:Nat,q:Nat)->Eq[reclassified(h,v).counts(q),h.counts(q)]:
    match look(v==q):
        case Inl(same):return rewrite(same,linear())
        case Inr(other):return rewrite(other,Refl())


def reclassified_owner(h:Heap,v:Nat)->Eq[reclassified(h,v).owners(v),h.owners(v)+1]:
    return rewrite(nat_eq_refl(v),Refl())


def reclassified_no_hold(h:Heap,v:Nat)->Eq[reclassified(h,v).held(v),False]:
    return rewrite(nat_eq_refl(v),Refl())


def reclassified_sound(h:Heap,v:Nat,good:Sound[h],live:Eq[h.live(v),True],held:Eq[h.held(v),True])->Sound[reclassified(h,v)]:
    return run_good(h,reclassified(h,v),reclassified_run(h,v,live,held),good)


def dropped_record_transfer(h:Heap,obj:Nat,saved:Nat,current:Nat,owner:Nat,old_held:Bool,retire:Bool,
        rejected:Eq[valid(Captured(obj,saved,current,owner,old_held,retire)),False],
        live:Eq[h.live(obj),True],held:Eq[h.held(obj),True])->And[
        Eq[classify(Captured(obj,saved,current,owner,old_held,retire)),Dropped(obj)],
        Run[h,reclassified(h,obj)]]:
    return Both(unvalidated_retains_original(obj,saved,current,owner,old_held,retire,rejected).right.right,
        reclassified_run(h,obj,live,held))


def returned(h:Heap,v:Nat)->Heap:
    return perform(reclassified(h,v),Release(v))


def returned_run(h:Heap,v:Nat,live:Eq[h.live(v),True],held:Eq[h.held(v),True])->Run[h,returned(h,v)]:
    return Then(Acquire(v),live,Then(Unhold(v),held,Then(Release(v),retained_positive(h.owners,v),Stop())))
