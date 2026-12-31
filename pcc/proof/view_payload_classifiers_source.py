"""Actual payload classifiers. Managed-index and C type count snapshots
are explicit source-read interfaces, not ownership assumptions."""
from __future__ import annotations
from pcc.proof.memory import (
    Done,Memory,Out,Ptr,World,bind,is_null,is_tagged,item,load_number,load_ptr,
)
from pcc.proof.runtime import Bool,Int,Fn,nonneg


def ptr_can_have_header(w: World, m: Memory, o: Ptr, managed: Fn[Memory,Ptr,Out[Int]]) -> Out[Bool]:
    return bind(managed(m)(o), lambda m: lambda t1: Done(m, (not (t1 == nonneg(0)))))


def ptr_is_class_of_validated_instance(w: World, m: Memory, cls: Ptr) -> Out[Bool]:
    return bind(Done(m, cls), lambda m: lambda cls: (Done(m, False) if is_null(cls) else bind(load_number(m, cls, 8), lambda m: lambda t1: Done(m, (t1 == nonneg(10))))))


def ptr_is_instance(w: World, m: Memory, o: Ptr, managed: Fn[Memory,Ptr,Out[Int]]) -> Out[Bool]:
    return bind(Done(m, o), lambda m: lambda o: bind(ptr_can_have_header(w, m, o, managed), lambda m: lambda t1: (Done(m, False) if (not t1) else bind(load_number(m, o, 8), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda tag: ((Done(m, False) if (tag < nonneg(104)) else bind(load_ptr(m, item(o, nonneg(16)), 0), lambda m: lambda t3: bind(Done(m, t3), lambda m: lambda cls: (Done(m, False) if is_null(cls) else bind(ptr_is_class_of_validated_instance(w, m, cls), lambda m: lambda t4: Done(m, t4)))))) if (not (tag == nonneg(11))) else bind(load_ptr(m, item(o, nonneg(16)), 0), lambda m: lambda t5: bind(Done(m, t5), lambda m: lambda cls: (Done(m, False) if is_null(cls) else bind(ptr_is_class_of_validated_instance(w, m, cls), lambda m: lambda t6: Done(m, t6)))))))))))


def pcc_capi_is_cext_type_tag(w: World, m: Memory, type_tag: Int, cext_count: Int) -> Out[Int]:
    return bind(Done(m, cext_count), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda count: bind(Done(m, (type_tag - nonneg(65536))), lambda m: lambda offset: (Done(m, nonneg(1)) if ((nonneg(0) <= offset) and (offset < count)) else Done(m, nonneg(0))))))


def is_c_object(w: World, m: Memory, value: Ptr, cext_count: Int) -> Out[Int]:
    return (Done(m, nonneg(0)) if (is_null(value) or is_tagged(value)) else bind(load_number(m, value, 8), lambda m: lambda t1: bind(pcc_capi_is_cext_type_tag(w, m, t1, cext_count), lambda m: lambda t2: Done(m, t2))))
