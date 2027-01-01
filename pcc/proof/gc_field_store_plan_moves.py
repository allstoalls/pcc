"""Prepared StorePlan count transitions and the deferred last-owner branch.

The retaining store publishes under the selected lock. If the prepared
old-value debit actually changes the header, the corresponding model
Release has completed before unlocking; finish may still run a finalizer.
If the last owner is handed to the collector FIFO, the model's displaced
external credit remains present until the FIFO releases it. The model
does not pretend the callback itself is atomic or already executed.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Bool,linear
from pcc.proof.prelude import Eq,Both,And,Refl
from pcc.proof.collection import Ref,Member
from pcc.proof.heap_safety import Heap,Sound,Release,Run,perform,run_good
from pcc.proof.collector_counted_heap import one
from pcc.proof.gc_mutator_field_moves import after_publish,after_finish,field_swap_publish,field_swap_finish,displaced_credit
from pcc.proof.deferred_drop_scope import transfer_requires_no_previous_queue_owner


def committed_state(h:Heap,s:Nat,old:Nat,new:Nat,deferred:Bool)->Heap:
    return after_publish(h,s,old,new) if deferred else after_finish(h,s,old,new)


def commit_run(h:Heap,s:Nat,old:Nat,new:Nat,deferred:Bool,
        source_live:Eq[h.live(s),True],new_live:Eq[h.live(new),True],
        old_edge:Member[Ref(s,old),h.edges])->Run[h,committed_state(h,s,old,new,deferred)]:
    match deferred:
        case True:return field_swap_publish(h,s,old,new,source_live,new_live,old_edge)
        case False:return field_swap_finish(h,s,old,new,source_live,new_live,old_edge)


def commit_sound(h:Heap,s:Nat,old:Nat,new:Nat,deferred:Bool,good:Sound[h],
        source_live:Eq[h.live(s),True],new_live:Eq[h.live(new),True],
        old_edge:Member[Ref(s,old),h.edges])->Sound[committed_state(h,s,old,new,deferred)]:
    return run_good(h,committed_state(h,s,old,new,deferred),
        commit_run(h,s,old,new,deferred,source_live,new_live,old_edge),good)


def queue_transfer_preserves_credit(h:Heap,s:Nat,old:Nat,new:Nat,logical:Nat,queued:Nat,
        physical:Eq[after_publish(h,s,old,new).owners(old),logical+queued],
        logical_owner:Eq[1<=logical,True],terminal:Eq[logical+queued,1])->And[
        Eq[logical,1],And[Eq[queued,0],Eq[after_publish(h,s,old,new).owners(old),1]]]:
    single=transfer_requires_no_previous_queue_owner(logical,queued,logical_owner,terminal)
    return Both(single.left,Both(single.right,linear(physical,terminal)))


def deferred_queue_drain(h:Heap,s:Nat,old:Nat,new:Nat)->Run[
        committed_state(h,s,old,new,True),committed_state(h,s,old,new,False)]:
    return one(after_publish(h,s,old,new),Release(old),displaced_credit(h,s,old,new))
