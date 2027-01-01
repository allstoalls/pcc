"""A physically retired identity is absent already at the pre-release cut.

The actual clear/free/drain prefix has ended object storage before any
survivor or dropped-hold release. Given the source registry history and
the same logical incarnation, its resident invariant rules out an old
positive raw hit. The same storage fact rules out a LIVE cell entry
whose completed physical roster is aligned with this prefix.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,trans,sym,cong,absurd
from pcc.proof.memory import Memory
from pcc.proof.collector_dispose import Deal,two_true
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.gc_disposal_pre_release import BeforeRelease
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.allocator_bind_probe_result import found
from pcc.proof.gc_registry_source_history import Registry,RegistryHistory,empty_registry,empty_residents,positive_after_history
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_cell_lifecycle_source import query_live


def prefix_freed(d:Deal,prefix:BeforeRelease[d],keys:Fn[Nat,Nat],key:Nat,v:Nat,
        identity:Eq[keys(key),v],freed:Eq[d.j.freed(v),True])->Eq[physical_live(prefix.memory,keys,key),False]:
    return rewrite(identity,rewrite(prefix.freed(v)(0)(freed),Refl()))


def prefix_survivor(d:Deal,prefix:BeforeRelease[d],keys:Fn[Nat,Nat],key:Nat,v:Nat,
        identity:Eq[keys(key),v],thing:Eq[d.j.s.thing(v),True],kept:Eq[d.j.freed(v),False])->Eq[physical_live(prefix.memory,keys,key),True]:
    return rewrite(identity,rewrite(prefix.owed.counted(v)(two_true(d.j.s.thing(v),d.j.freed(v),thing,kept)),Refl()))


def actual_pre_release_absent(d:Deal,prefix:BeforeRelease[d],initial:Memory,initial_keys:Fn[Nat,Nat],r:Registry,
        history:RegistryHistory[empty_registry(initial,initial_keys),r],same:Eq[r.memory,prefix.memory],
        roster:list[Nat],key:Nat,v:Nat,identity:Eq[r.block_of(key),v],freed:Eq[d.j.freed(v),True])->Eq[
            found(managed_probe(roster,r.read,key)),False]:
    match look(found(managed_probe(roster,r.read,key))):
        case Inr(absent):return absent
        case Inl(hit):
            live=positive_after_history(empty_registry(initial,initial_keys),r,history,empty_residents(initial,initial_keys),roster,key,hit)
            gone=trans(cong(lambda m:physical_live(m,r.block_of,key),same),prefix_freed(d,prefix,r.block_of,key,v,identity,freed))
            return absurd(true_is_false(physical_live(r.memory,r.block_of,key),live,gone))


def actual_pre_release_cell_not_live(d:Deal,prefix:BeforeRelease[d],cells:CellTable,key:Nat,
        known:Eq[cells.known(key),True],cell:Eq[physical_live(prefix.memory,cells.block,key),query_live(True,cells.state(key))],
        v:Nat,identity:Eq[cells.block(key),v],freed:Eq[d.j.freed(v),True])->Eq[query_live(True,cells.state(key)),False]:
    return trans(sym(cell),prefix_freed(d,prefix,cells.block,key,v,identity,freed))
