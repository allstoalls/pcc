"""Composition cut at actual successful raw unregister and physical release.

This is not the full lifetime theorem: the terminal owner must hold the
same allocation across the preceding lease checks and graph-lock releases;
the exact key and physical block correspondence are explicit premises.
"""
from __future__ import annotations

from pcc.proof.runtime import Int, Nat, Fn, Pi, nonneg
from pcc.proof.prelude import And, Both, Eq, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.memory import At, Done, Mem, Memory, Out, Ptr, free, cleared, is_gone
from pcc.proof.collector_growth import frees
from pcc.proof.allocator_hash_probe_source import Hit
from pcc.proof.allocator_probe_roster_source import power_two, occupancy, roster_from
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_remove_registry import selected_identity_absent, removed_words

from pcc.proof.raw_unregister_lifetime_source import admitted_release

def raw_retire_cut(m: Memory,block: Nat,live: Eq[is_gone(m.heap(block)(0)),False],
        bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        inside: Eq[origin<power_two(bits),True],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        selected: Eq[read(origin)==0,False],
        address_of: Fn[Nat,Nat],same_key: Eq[read(origin),address_of(block)],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]]) -> And[
        Eq[admitted_release(m,At(block,0),nonneg(1)),Done(Mem(cleared(m.heap,block),m.globals,m.next),Tt())],
        Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],
            Eq[removed_words(bits,origin,read,home,q)==address_of(block),False]]]]:
    return Both(frees(m,block,live),
        lambda q:lambda b:trans(sym(cong(lambda key:removed_words(bits,origin,read,home,q)==key,same_key)),
            selected_identity_absent(bits,origin,read,home,inside,nonfull,selected,hits,q,b)))

def failed_retire_quarantines(m: Memory,obj: Ptr) -> Eq[
        admitted_release(m,obj,0-nonneg(1)),Done(m,Tt())]:
    return Refl()
