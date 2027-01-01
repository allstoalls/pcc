"""A rejected private allocation is absent from the managed registry history.

The actual insertion-failure cut returns the raw block and leaves the
index unchanged. The fresh block was not previously allocated; therefore
the birth/rollback sequence is a header-frame transition for every
numeric key's old allocation identity. No new residency is assumed.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,trans
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.memory import Memory,Done,Null,At,is_gone
from pcc.proof.collector_refinement import look
from pcc.proof.managed_registry_heap import born_memory,retired_memory,physical_live,other_storage_unchanged,old_storage_unchanged_at_birth
from pcc.proof.raw_alloc_rollback import failed_raw_release
from pcc.proof.raw_alloc_rollback_source import raw_rollback
from pcc.proof.gc_registry_source_history import Registry,HeaderFrame,Residents,Admitted,effect,step_residents


def rollback_image(m:Memory,size:Nat)->Memory:
    return retired_memory(born_memory(m,size),m.next)


def fresh_raw_live(m:Memory,size:Nat,extent:Eq[8<=size,True])->Eq[is_gone(born_memory(m,size).heap(m.next)(0)),False]:
    return rewrite(nat_eq_refl(m.next),rewrite(extent,Refl()))


def actual_rollback(m:Memory,size:Nat,extent:Eq[8<=size,True])->Eq[
        raw_rollback(born_memory(m,size),At(m.next,0),nonneg(0),0-nonneg(1)),Done(rollback_image(m,size),Null())]:
    return failed_raw_release(born_memory(m,size),m.next,fresh_raw_live(m,size,extent))


def rollback_frame(m:Memory,size:Nat,keys:Fn[Nat,Nat],fresh:Eq[is_gone(m.heap(m.next)(0)),True],q:Nat)->Eq[
        physical_live(rollback_image(m,size),keys,q),physical_live(m,keys,q)]:
    match look(keys(q)==m.next):
        case Inl(same):
            return rewrite(nat_eq_true(keys(q),m.next,same),rewrite(nat_eq_refl(m.next),rewrite(fresh,Refl())))
        case Inr(other):
            return trans(other_storage_unchanged(born_memory(m,size),m.next,keys,q,other),
                old_storage_unchanged_at_birth(m,size,keys,q,other))


def rejected_birth_preserves_registry(r:Registry,size:Nat,extent:Eq[8<=size,True],
        fresh:Eq[is_gone(r.memory.heap(r.memory.next)(0)),True],residents:Residents(r))->And[
        Eq[raw_rollback(born_memory(r.memory,size),At(r.memory.next,0),nonneg(0),0-nonneg(1)),
            Done(rollback_image(r.memory,size),Null())],
        Residents(effect(r,HeaderFrame(rollback_image(r.memory,size))))]:
    step=HeaderFrame(rollback_image(r.memory,size))
    frame:Admitted(r,step)=lambda q:rollback_frame(r.memory,size,r.block_of,fresh,q)
    return Both(actual_rollback(r.memory,size,extent),step_residents(r,step,frame,residents))
