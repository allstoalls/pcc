"""Connect exact raw-key retirement to the actual collector memory model.

The key-to-block map is the allocation-identity witness. Distinct surviving
keys must map to storage distinct from the retiring allocation; an address
alone cannot establish this. The source-bound unregister/release and exact
table removal prove the resulting heap invariant under that witness.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Tt,sym,trans
from pcc.proof.memory import Mem,Memory,At,Done,cleared,is_gone
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_growth import frees
from pcc.proof.raw_unregister_lifetime_source import admitted_release
from pcc.proof.allocator_hash_probe_source import Hit
from pcc.proof.allocator_probe_roster_source import power_two,occupancy,roster_from
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_remove_registry import removed_words,selected_identity_absent
from pcc.proof.managed_registry_live_transitions import released_live,remove_and_release_preserves_residents

def physical_live(m: Memory,block_of: Fn[Nat,Nat],key: Nat)->Bool:
    return not is_gone(m.heap(block_of(key))(0))

def retired_memory(m: Memory,block: Nat)->Memory:
    return Mem(cleared(m.heap,block),m.globals,m.next)

def retired_storage_gone(m: Memory,block: Nat,block_of: Fn[Nat,Nat],key: Nat,
        same: Eq[block_of(key),block])->Eq[physical_live(retired_memory(m,block),block_of,key),False]:
    return rewrite(same,rewrite(nat_eq_refl(block),Refl()))

def other_storage_unchanged(m: Memory,block: Nat,block_of: Fn[Nat,Nat],key: Nat,
        apart: Eq[block_of(key)==block,False])->Eq[
        physical_live(retired_memory(m,block),block_of,key),physical_live(m,block_of,key)]:
    return rewrite(apart,Refl())

def other_live_unchanged(live: Fn[Nat,Bool],retired: Nat,key: Nat,apart: Eq[key==retired,False])->Eq[
        released_live(live,retired,key),live(key)]:
    return rewrite(apart,Refl())

def survivor_physical_storage(m: Memory,block: Nat,block_of: Fn[Nat,Nat],
        bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        inside: Eq[origin<power_two(bits),True],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        selected: Eq[read(origin)==0,False],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        residents: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[physical_live(m,block_of,read(q)),True]]],
        separated: Pi[Nat,lambda key:Fn[Eq[key==read(origin),False],Eq[block_of(key)==block,False]]],
        query: Nat,bound: Eq[query<power_two(bits),True],
        nonzero: Eq[removed_words(bits,origin,read,home,query)==0,False])->Eq[
        physical_live(retired_memory(m,block),block_of,removed_words(bits,origin,read,home,query)),True]:
    key=removed_words(bits,origin,read,home,query)
    live: Fn[Nat,Bool]=lambda k:physical_live(m,block_of,k)
    other=selected_identity_absent(bits,origin,read,home,inside,nonfull,selected,hits,query,bound)
    preserved=remove_and_release_preserves_residents(bits,origin,read,home,live,inside,nonfull,selected,hits,residents,query,bound,nonzero)
    prior=trans(sym(other_live_unchanged(live,read(origin),key,other)),preserved)
    return trans(other_storage_unchanged(m,block,block_of,key,separated(key)(other)),prior)

def raw_heap_retirement(m: Memory,block: Nat,live_block: Eq[is_gone(m.heap(block)(0)),False],
        block_of: Fn[Nat,Nat],bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        inside: Eq[origin<power_two(bits),True],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        selected: Eq[read(origin)==0,False],identity: Eq[block_of(read(origin)),block],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        residents: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[physical_live(m,block_of,read(q)),True]]],
        separated: Pi[Nat,lambda key:Fn[Eq[key==read(origin),False],Eq[block_of(key)==block,False]]])->And[
        Eq[admitted_release(m,At(block,0),nonneg(1)),Done(retired_memory(m,block),Tt())],
        And[Eq[physical_live(retired_memory(m,block),block_of,read(origin)),False],
            Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[removed_words(bits,origin,read,home,q)==0,False],
            Eq[physical_live(retired_memory(m,block),block_of,removed_words(bits,origin,read,home,q)),True]]]]]]:
    return Both(frees(m,block,live_block),Both(retired_storage_gone(m,block,block_of,read(origin),identity),
        lambda q:lambda b:lambda nz:survivor_physical_storage(m,block,block_of,bits,origin,read,home,
            inside,nonfull,selected,hits,residents,separated,q,b,nz)))

from pcc.proof.runtime import suc
from pcc.proof.memory import carved
from pcc.proof.managed_registry_live_transitions import update_resident_live
from pcc.proof.allocator_rehash_source import word

def born_memory(m: Memory,size: Nat)->Memory:
    return Mem(carved(m.heap,m.next,size),m.globals,suc(m.next))

def fresh_storage_live(m: Memory,size: Nat,block_of: Fn[Nat,Nat],key: Nat,
        extent: Eq[8<=size,True],identity: Eq[block_of(key),m.next])->Eq[
        physical_live(born_memory(m,size),block_of,key),True]:
    return rewrite(identity,rewrite(nat_eq_refl(m.next),rewrite(extent,Refl())))

def old_storage_unchanged_at_birth(m: Memory,size: Nat,block_of: Fn[Nat,Nat],key: Nat,
        apart: Eq[block_of(key)==m.next,False])->Eq[
        physical_live(born_memory(m,size),block_of,key),physical_live(m,block_of,key)]:
    return rewrite(apart,Refl())

def raw_birth_registry(m: Memory,size: Nat,block_of: Fn[Nat,Nat],read: Fn[Nat,Nat],slot: Nat,key: Nat,
        extent: Eq[8<=size,True],identity: Eq[block_of(key),m.next],
        residents: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[physical_live(m,block_of,read(q)),True]]],
        separated: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[block_of(read(q))==m.next,False]]],
        query: Nat,nonzero: Eq[word(read,slot,key,query)==0,False])->Eq[
        physical_live(born_memory(m,size),block_of,word(read,slot,key,query)),True]:
    live: Fn[Nat,Bool]=lambda k:physical_live(born_memory(m,size),block_of,k)
    before: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[live(read(q)),True]]]=lambda q:lambda nz:trans(
        old_storage_unchanged_at_birth(m,size,block_of,read(q),separated(q)(nz)),residents(q)(nz))
    return update_resident_live(read,slot,key,live,before,fresh_storage_live(m,size,block_of,key,extent,identity),query,nonzero)
