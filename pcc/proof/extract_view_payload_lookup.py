"""Translate actual native payload lookup on a valid ordinary class geometry.
Instance and C-object classifier calls retain explicit source-call interfaces;
the class size/count projection is restricted to nonnegative ordinary shape.
"""
from pathlib import Path
import sys
from pcc.proof import extract
from pcc.proof import extract_view_prepare_scalar as scalar
ROOT=scalar.ROOT
HEADER='''"""Actual native bytearray payload lookup with typed class geometry."""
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


'''
class Numeric(extract.Function):
    def word_kind(self,name,value):
        return "Int" if name=="count" else None

def translate(root=ROOT):
    root=Path(root)
    scalar.translate(root)
    module=extract.collector_module()
    module.functions["_is_c_object"]=(("Ptr",),"Int",False)
    module.functions["_ptr_is_instance"]=(("Ptr",),"Bool",False)
    module.functions["instance_storage_slot_count"]=(("Ptr",),"Int",False)
    module.exported["_instance_storage_slot_count"]="instance_storage_slot_count"
    found=module.parse(str(root/"py_class.py"))
    for name in ("_instance_builtin_payload_slot","py_bytearray_payload"):
        Numeric(module,found[name]).write()
    slot,payload=module.lines
    if payload.count("_is_c_object(w, m, value)")!=1 or payload.count("_ptr_is_instance(w, m, value)")!=1:
        raise ValueError("wrong native payload classifier calls")
    payload=payload.replace("value: Ptr) -> Out[Ptr]:","value: Ptr, c_object: Fn[Memory,Ptr,Out[Int]], instance: Fn[Memory,Ptr,Out[Bool]]) -> Out[Ptr]:",1)
    payload=payload.replace("_is_c_object(w, m, value)","c_object(m)(value)").replace("_ptr_is_instance(w, m, value)","instance(m)(value)")
    return HEADER+"\n\n".join([slot,payload])

if __name__=="__main__":
    sys.stdout.write(translate())
