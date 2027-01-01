"""Derive the freed-object index exclusion from actual registry-cut history.

A completed retirement and the final registry history must describe the
same memory image and allocation identity. Resident liveness is now a
derived history invariant, starting from the empty index. An address
reused for a new block does not satisfy the old block identity premise.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,Unit,Inl,Inr,trans,cong,absurd
from pcc.proof.memory import Memory,Flags,Out
from pcc.proof.prelude import List,Maybe
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_plan import Job
from pcc.proof.collector_dispose import Retired
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.allocator_bind_probe_result import found
from pcc.proof.gc_registry_source_history import Registry,RegistryHistory,empty_registry,empty_residents,positive_after_history
from pcc.proof.gc_retired_registry_bridge import freed_storage_absent


def retired_identity_absent_from_history(j:Job,g:Fn[Nat,Flags],items:List[Maybe[Nat]],h:Heap,out:Out[Unit],
        retired:Retired[j,g,items,h,out],initial:Memory,initial_keys:Fn[Nat,Nat],final:Registry,
        history:RegistryHistory[empty_registry(initial,initial_keys),final],same:Eq[final.memory,retired.after],
        roster:list[Nat],key:Nat,v:Nat,identity:Eq[final.block_of(key),v],freed:Eq[j.freed(v),True])->Eq[
        found(managed_probe(roster,final.read,key)),False]:
    match look(found(managed_probe(roster,final.read,key))):
        case Inr(absent):return absent
        case Inl(hit):
            live=positive_after_history(empty_registry(initial,initial_keys),final,history,empty_residents(initial,initial_keys),
                roster,key,hit)
            observed=trans(cong(lambda m:physical_live(m,final.block_of,key),same),freed_storage_absent(j,g,items,h,out,retired,
                final.block_of,key,v,identity,freed))
            return absurd(true_is_false(physical_live(final.memory,final.block_of,key),live,observed))
