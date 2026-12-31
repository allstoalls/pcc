"""Actual scalar memoryview preparation and storage dispatch."""
from __future__ import annotations
from pcc.proof.memory import (
    Count,Done,Fault,Link,Memory,Null,Out,Ptr,World,bind,is_null,is_tagged,item,
    load_i64,load_number,load_ptr,store,
)
from pcc.proof.prelude import Tt,Unit
from pcc.proof.runtime import Int,Fn,nonneg
from pcc.proof.positive_export_admission_source import pcc_memoryview_gc_has_exports


def tag(w: World, m: Memory, value: Ptr) -> Out[Int]:
    return (Done(m, (nonneg(0) - nonneg(1))) if is_null(value) else (Done(m, nonneg(2)) if is_tagged(value) else bind(load_number(m, value, 8), lambda m: lambda t1: Done(m, t1))))


def export_storage(w: World, m: Memory, base: Ptr, payload: Fn[Memory,Ptr,Out[Ptr]]) -> Out[Ptr]:
    return bind(tag(w, m, base), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda tag: (Done(m, base) if (tag == nonneg(18)) else (bind(payload(m)(base), lambda m: lambda t2: Done(m, t2)) if ((not (tag == nonneg(17))) and (not (tag == (nonneg(0) - nonneg(1))))) else Done(m, Null())))))


def pcc_memoryview_gc_prepare_clear(w: World, m: Memory, view: Ptr, epoch: Int, payload: Fn[Memory,Ptr,Out[Ptr]]) -> Out[Unit]:
    return bind(Done(m, epoch), lambda m: lambda t1: bind((Done(m, True) if (t1 < nonneg(0)) else bind(pcc_memoryview_gc_has_exports(w, m, view), lambda m: lambda t2: Done(m, (not (t2 == nonneg(0)))))), lambda m: lambda t3: (Fault() if t3 else bind(load_ptr(m, item(view, nonneg(16)), 0), lambda m: lambda t4: bind(Done(m, t4), lambda m: lambda base: (Done(m, Tt()) if is_null(base) else bind(export_storage(w, m, base, payload), lambda m: lambda t5: bind(Done(m, t5), lambda m: lambda storage: (bind(load_i64(m, storage, 40), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda exports: (Fault() if (exports <= nonneg(0)) else bind(store(m, storage, 40, Count((exports - nonneg(1)))), lambda m: lambda _: bind(store(m, view, 32, Link(Null())), lambda m: lambda _: Done(m, Tt())))))) if (not is_null(storage)) else bind(store(m, view, 32, Link(Null())), lambda m: lambda _: Done(m, Tt())))))))))))
