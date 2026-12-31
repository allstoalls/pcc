"""Actual managed-pointer query, specialized to a stable read snapshot.

Each value is the actual result/identity of its named source read. Lock
acquire/release is projected only as a heap frame in this stopped query.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import Done,Memory,Out,Ptr,World,bind,is_null,is_tagged,same_ptr
from pcc.proof.prelude import Tt
from pcc.proof.runtime import Data,Int,nonneg

class Provenance(Data):pass

@dataclass(frozen=True)
class Snapshot(Provenance):
    none:Ptr
    not_implemented:Ptr
    ellipsis:Ptr
    empty_tuple:Ptr
    yes:Ptr
    no:Ptr
    granule:Int
    object_seen:Int
    managed_seen:Int
    managed_contains:Int
    object_found:Ptr
    type_value:Int


def pointer_is_managed_no_lock(w: World, m: Memory, o: Ptr, snap: Provenance) -> Out[Int]:
    return (Done(m, nonneg(0)) if (is_null(o) or is_tagged(o)) else bind(Done(m, snap.none), lambda m: lambda t1: (Done(m, nonneg(1)) if same_ptr(o, t1) else bind(Done(m, snap.not_implemented), lambda m: lambda t2: (Done(m, nonneg(1)) if same_ptr(o, t2) else bind(Done(m, snap.ellipsis), lambda m: lambda t3: (Done(m, nonneg(1)) if same_ptr(o, t3) else (Done(m, nonneg(1)) if same_ptr(o, snap.empty_tuple) else bind(Done(m, snap.yes), lambda m: lambda t4: (Done(m, nonneg(1)) if same_ptr(o, t4) else bind(Done(m, snap.no), lambda m: lambda t5: (Done(m, nonneg(1)) if same_ptr(o, t5) else bind(Done(m, snap.granule), lambda m: lambda t6: (Done(m, nonneg(1)) if (t6 == nonneg(1)) else bind(Done(m, snap.managed_contains), lambda m: lambda t7: (Done(m, nonneg(1)) if (not (t7 == nonneg(0))) else bind(Done(m, snap.object_found), lambda m: lambda t8: (Done(m, nonneg(1)) if (not is_null(t8)) else bind(Done(m, snap.type_value), lambda m: lambda t9: (Done(m, nonneg(1)) if (not (t9 == nonneg(0))) else Done(m, nonneg(0))))))))))))))))))))))


def pcc_gc_pointer_is_managed(w: World, m: Memory, o: Ptr, snap: Provenance) -> Out[Int]:
    return (Done(m, nonneg(0)) if (is_null(o) or is_tagged(o)) else bind(Done(m, snap.granule), lambda m: lambda t1: (Done(m, nonneg(1)) if (t1 == nonneg(1)) else bind(Done(m, snap.object_seen), lambda m: lambda t2: (Done(m, nonneg(1)) if (not (t2 == nonneg(0))) else bind(Done(m, snap.managed_seen), lambda m: lambda t3: (Done(m, nonneg(1)) if (not (t3 == nonneg(0))) else bind(Done(m, snap.none), lambda m: lambda t4: bind((Done(m, True) if same_ptr(o, t4) else bind(Done(m, snap.yes), lambda m: lambda t5: bind((Done(m, True) if same_ptr(o, t5) else bind(Done(m, snap.no), lambda m: lambda t6: bind((Done(m, True) if same_ptr(o, t6) else bind(Done(m, snap.not_implemented), lambda m: lambda t7: bind((Done(m, True) if same_ptr(o, t7) else bind(Done(m, snap.ellipsis), lambda m: lambda t8: bind((Done(m, True) if same_ptr(o, t8) else Done(m, same_ptr(o, snap.empty_tuple))), lambda m: lambda t9: Done(m, t9)))), lambda m: lambda t10: Done(m, t10)))), lambda m: lambda t11: Done(m, t11)))), lambda m: lambda t12: Done(m, t12)))), lambda m: lambda t13: (Done(m, nonneg(1)) if t13 else bind(Done(m, Tt()), lambda m: lambda _: bind(pointer_is_managed_no_lock(w, m, o, snap), lambda m: lambda t14: bind(Done(m, t14), lambda m: lambda managed: bind(Done(m, Tt()), lambda m: lambda _: Done(m, managed)))))))))))))))
