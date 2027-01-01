"""Connect physical retirement to managed-pointer registry liveness.

The actual collector Retired witness makes freed storage Gone and
survivor headers readable. The actual managed registry probe invariant
allows a positive hit only for a physically live allocation identity.
Their composition excludes a stale registered hit on each freed object.
The final registry resident witness is supplied by the real unregister
and raw-release transitions, not an assumption that a numeric address
alone identifies old storage after reuse.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,Unit,Inl,Inr,absurd,cong,sym,trans
from pcc.proof.memory import Gone,Count,Flags,Out,is_gone
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_plan import Job
from pcc.proof.collector_dispose import Retired
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.managed_registry_live import found_resident_is_live
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.allocator_bind_probe_result import found


def freed_storage_absent(j:Job,g:Fn[Nat,Flags],items:List[Maybe[Nat]],h:Heap,out:Out[Unit],
        retired:Retired[j,g,items,h,out],block_of:Fn[Nat,Nat],key:Nat,v:Nat,
        mapped:Eq[block_of(key),v],freed:Eq[j.freed(v),True])->Eq[physical_live(retired.after,block_of,key),False]:
    return rewrite(mapped,rewrite(retired.freed(v)(0)(freed),Refl()))


def surviving_storage_live(j:Job,g:Fn[Nat,Flags],items:List[Maybe[Nat]],h:Heap,out:Out[Unit],
        retired:Retired[j,g,items,h,out],block_of:Fn[Nat,Nat],key:Nat,v:Nat,
        mapped:Eq[block_of(key),v],thing:Eq[j.s.thing(v),True],kept:Eq[j.freed(v),False])->Eq[
        physical_live(retired.after,block_of,key),True]:
    return rewrite(mapped,rewrite(retired.counted(v)(thing)(kept),Refl()))


def retired_managed_hit_absent(j:Job,g:Fn[Nat,Flags],items:List[Maybe[Nat]],h:Heap,out:Out[Unit],
        retired:Retired[j,g,items,h,out],block_of:Fn[Nat,Nat],key:Nat,v:Nat,
        mapped:Eq[block_of(key),v],freed:Eq[j.freed(v),True],
        roster:list[Nat],read:Fn[Nat,Nat],
        residents:Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[physical_live(retired.after,block_of,read(q)),True]]])->Eq[
        found(managed_probe(roster,read,key)),False]:
    live:Fn[Nat,Bool]=lambda k:physical_live(retired.after,block_of,k)
    match look(found(managed_probe(roster,read,key))):
        case Inl(yes):
            present=found_resident_is_live(roster,read,key,live,residents,yes)
            return absurd(true_is_false(live(key),present,freed_storage_absent(j,g,items,h,out,retired,block_of,key,v,mapped,freed)))
        case Inr(no):return no
