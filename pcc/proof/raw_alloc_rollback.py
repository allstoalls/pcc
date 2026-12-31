"""Failure of ordinary private raw publication preserves the managed index.

The source projection uses the existing allocator memory model for the
private block. The allocation's freshness, lifetime and the registration
cut are premises. No arbitrary external registration failure frees memory.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat, Fn, nonneg
from pcc.proof.prelude import And, Both, Eq, Refl, cong
from pcc.proof.memory import At, Done, Null, Mem, Memory, Out, Ptr, free, cleared, is_gone, bind
from pcc.proof.collector_growth import frees
from pcc.proof.raw_alloc_rollback_source import raw_rollback
from pcc.proof.managed_pointer_insert_source import admission, final_word, final_count
from pcc.proof.managed_pointer_insert import failed_growth_does_not_insert
from pcc.proof.allocator_hash_probe_source import Probe, Vacancy


def released(m: Memory, block: Nat) -> Memory:
    return Mem(cleared(m.heap, block), m.globals, m.next)


def failed_raw_release(m: Memory, block: Nat, live: Eq[is_gone(m.heap(block)(0)), False]) -> Eq[
        raw_rollback(m, At(block, 0), nonneg(0), 0 - nonneg(1)),
        Done(released(m, block), Null())]:
    return cong(lambda step: bind(step, lambda m: lambda _: Done(m, Null())), frees(m, block, live))


def bad_cell_quarantined(m: Memory, block: Nat) -> Eq[
        raw_rollback(m, At(block,0), 0 - nonneg(1), 0 - nonneg(1)), Done(m, Null())]:
    return Refl()


def initial_table_failure(m: Memory, block: Nat, live: Eq[is_gone(m.heap(block)(0)), False],
        read: Fn[Nat,Nat], key: Nat, q: Nat, count: Nat, initial: Probe, after: Probe) -> And[
        Eq[raw_rollback(m, At(block,0), nonneg(0), 0 - nonneg(1)), Done(released(m,block),Null())],
        And[Eq[final_word(read,admission(True,False,initial,False,False,after),key,q), read(q)],
            Eq[final_count(count,admission(True,False,initial,False,False,after)),count]]]:
    return Both(failed_raw_release(m,block,live), Both(Refl(),Refl()))


def growth_failure(m: Memory, block: Nat, live: Eq[is_gone(m.heap(block)(0)), False],
        read: Fn[Nat,Nat], key: Nat, q: Nat, count: Nat, slot: Nat, after: Probe) -> And[
        Eq[raw_rollback(m, At(block,0), nonneg(0), 0 - nonneg(1)), Done(released(m,block),Null())],
        And[Eq[final_word(read,admission(True,True,Vacancy(slot),True,False,after),key,q),read(q)],
            Eq[final_count(count,admission(True,True,Vacancy(slot),True,False,after)),count]]]:
    return Both(failed_raw_release(m,block,live), failed_growth_does_not_insert(slot,after,read,key,q,count))
