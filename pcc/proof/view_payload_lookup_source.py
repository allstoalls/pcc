"""Actual native bytearray payload lookup with typed class geometry."""
from __future__ import annotations
from pcc.proof.memory import (
    Done,Fault,Memory,Null,Out,Ptr,World,bind,is_null,is_tagged,item,load_ptr,load_number,
)
from pcc.proof.runtime import Bool,Int,Fn,nonneg
from pcc.proof.class_slot_roles_source import instance_fields_count


def storage_count_done(m:Memory,fields:Int,size:Int)->Out[Int]:
    match fields,size:
        case nonneg(f),nonneg(s):return Done(m,nonneg(instance_fields_count(f,s)))
        case _,_:return Fault()


def instance_storage_slot_count(w:World,m:Memory,cls:Ptr)->Out[Int]:
    return bind(load_number(m,cls,72),lambda m:lambda fields:
        bind(load_number(m,cls,88),lambda m:lambda size:storage_count_done(m,fields,size)))


def instance_builtin_payload_slot(w: World, m: Memory, inst: Ptr, cls: Ptr) -> Out[Ptr]:
    return bind(load_number(m, cls, 72), lambda m: lambda t1: bind(Done(m, (t1 + nonneg(1))), lambda m: lambda count: bind((bind(Done(m, nonneg(1)), lambda m: lambda count: Done(m, count)) if (count < nonneg(1)) else Done(m, count)), lambda m: lambda count: bind(instance_storage_slot_count(w, m, cls), lambda m: lambda t2: (Done(m, Null()) if (t2 <= count) else Done(m, item(inst, (nonneg(24) + (count * nonneg(8))))))))))


def py_bytearray_payload(w: World, m: Memory, value: Ptr, c_object: Fn[Memory,Ptr,Out[Int]], instance: Fn[Memory,Ptr,Out[Bool]]) -> Out[Ptr]:
    return bind((Done(m, True) if is_null(value) else bind((Done(m, True) if is_tagged(value) else bind(c_object(m)(value), lambda m: lambda t1: bind((Done(m, True) if (not (t1 == nonneg(0))) else bind(instance(m)(value), lambda m: lambda t2: Done(m, (not t2)))), lambda m: lambda t3: Done(m, t3)))), lambda m: lambda t4: Done(m, t4))), lambda m: lambda t5: (Done(m, Null()) if t5 else bind(load_ptr(m, item(value, nonneg(16)), 0), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda cls: bind(instance_builtin_payload_slot(w, m, value, cls), lambda m: lambda t7: bind(Done(m, t7), lambda m: lambda slot_: (bind(load_ptr(m, slot_, 0), lambda m: lambda t8: bind(Done(m, t8), lambda m: lambda payload: bind((bind((bind(load_number(m, payload, 8), lambda m: lambda t9: Done(m, (t9 == nonneg(18)))) if (not is_tagged(payload)) else Done(m, False)), lambda m: lambda t10: Done(m, t10)) if (not is_null(payload)) else Done(m, False)), lambda m: lambda t11: (Done(m, payload) if t11 else Done(m, Null()))))) if (not is_null(slot_)) else Done(m, Null()))))))))
