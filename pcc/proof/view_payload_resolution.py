"""Actual bytearray subclass storage identity from validated native layout.

The managed-pointer result is the actual registry read, and the ordinary
class geometry is the same sealed geometry used by GC scanning. No
payload identity is chosen independently of the physical class fields.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg,linear,impossible
from pcc.proof.prelude import Eq,Refl,Both,Inl,Inr,cong,trans,sym,absurd
from pcc.proof.memory import World,Memory,Ptr,At,Null,Link,Count,Done,Out,Unit
from pcc.proof.collector_refinement import Layout,look
from pcc.proof.collection import clash
from pcc.proof.integer import int_eq_true
from pcc.proof.class_slot_roles_source import physical_instance_size
from pcc.proof.view_payload_classifiers_source import ptr_is_instance,is_c_object
from pcc.proof.view_payload_classifiers import OrdinaryTag,InstanceTag,UserClassTag,ordinary_classifiers
from pcc.proof.view_payload_lookup_source import py_bytearray_payload
from pcc.proof.view_payload_lookup import actual_payload,absent_payload,empty_payload
from pcc.proof.view_prepare_scalar_source import export_storage,pcc_memoryview_gc_prepare_clear
from pcc.proof.view_prepare_scalar import other_base,actual_base,storage_of,scalar_view,scalar_call_equivalent
from pcc.proof.view_prepare_frame_source import PrepRow,prepare_one
from pcc.proof.view_prepare_frame import PreparedRow

def payload_call(w:World,count:Int,managed:Fn[Memory,Ptr,Out[Int]])->Fn[Memory,Ptr,Out[Ptr]]:
    return lambda m:lambda value:py_bytearray_payload(w,m,value,
        lambda next:lambda v:is_c_object(w,next,v,count),
        lambda next:lambda v:ptr_is_instance(w,next,v,managed))

def actual_native_payload(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,storage:Nat,tag:Int,count:Int,
        ordinary:OrdinaryTag[tag],managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(inst,0)),Done(m,nonneg(1))],obj_tag:Eq[m.heap(inst)(8),Count(tag)],
        cls_word:Eq[m.heap(inst)(16),Link(At(c,0))],cls_tag:Eq[m.heap(c)(8),Count(nonneg(10))],
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,True)))],
        payload_word:Eq[m.heap(inst)(24+(fields+1)*8),Link(At(storage,0))],
        bytearray_tag:Eq[m.heap(storage)(8),Count(nonneg(18))])->Eq[
        payload_call(w,count,managed)(m)(At(inst,0)),Done(m,At(storage,0))]:
    match ordinary_classifiers(w,m,inst,c,tag,count,ordinary,managed,registered,obj_tag,cls_word,cls_tag):
        case Both(native,validated):
            return actual_payload(w,m,inst,c,fields,storage,
                lambda next:lambda v:is_c_object(w,next,v,count),lambda next:lambda v:ptr_is_instance(w,next,v,managed),
                native,validated,cls_word,fields_word,size_word,payload_word,bytearray_tag)

def lower_excludes(tag:Int,small:Int,low:Eq[nonneg(104)<=tag,True],smaller:Eq[small<nonneg(104),True])->Eq[tag==small,False]:
    match look(tag==small):
        case Inr(other):return other
        case Inl(same):
            match int_eq_true(tag,small,same):
                case Refl():
                    incompatible:Eq[small<nonneg(104),False]=linear(low)
                    return absurd(clash(small<nonneg(104),smaller,incompatible))

def ordinary_dispatch(w:World,m:Memory,inst:Nat,tag:Int,count:Int,storage:Ptr,
        ordinary:OrdinaryTag[tag],managed:Fn[Memory,Ptr,Out[Int]],obj_tag:Eq[m.heap(inst)(8),Count(tag)],
        actual:Eq[payload_call(w,count,managed)(m)(At(inst,0)),Done(m,storage)])->Eq[
        export_storage(w,m,At(inst,0),payload_call(w,count,managed)),Done(m,storage)]:
    match ordinary:
        case InstanceTag():
            return other_base(w,m,inst,payload_call(w,count,managed),nonneg(11),storage,obj_tag,Refl(),Refl(),Refl(),actual)
        case UserClassTag(low,_):
            return other_base(w,m,inst,payload_call(w,count,managed),tag,storage,obj_tag,
                lower_excludes(tag,nonneg(18),low,Refl()),
                lower_excludes(tag,nonneg(17),low,Refl()),
                lower_excludes(tag,nonneg(0)-nonneg(1),low,Refl()),actual)

def ordinary_storage(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,storage:Nat,tag:Int,count:Int,
        ordinary:OrdinaryTag[tag],managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(inst,0)),Done(m,nonneg(1))],obj_tag:Eq[m.heap(inst)(8),Count(tag)],
        cls_word:Eq[m.heap(inst)(16),Link(At(c,0))],cls_tag:Eq[m.heap(c)(8),Count(nonneg(10))],
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,True)))],
        payload_word:Eq[m.heap(inst)(24+(fields+1)*8),Link(At(storage,0))],
        bytearray_tag:Eq[m.heap(storage)(8),Count(nonneg(18))])->Eq[
        export_storage(w,m,At(inst,0),payload_call(w,count,managed)),Done(m,At(storage,0))]:
    actual=actual_native_payload(w,m,inst,c,fields,storage,tag,count,ordinary,managed,registered,obj_tag,
        cls_word,cls_tag,fields_word,size_word,payload_word,bytearray_tag)
    return ordinary_dispatch(w,m,inst,tag,count,At(storage,0),ordinary,managed,obj_tag,actual)

def actual_subclass_scalar_call(k:Layout,w:World,m:Memory,row:PrepRow,after:Memory,scalar:PreparedRow[k,m,row,after],
        epoch:Int,held:Eq[epoch<nonneg(0),False],inst:Nat,c:Nat,fields:Nat,storage:Nat,tag:Int,count:Int,
        ordinary:OrdinaryTag[tag],managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(inst,0)),Done(m,nonneg(1))],obj_tag:Eq[m.heap(inst)(8),Count(tag)],
        cls_word:Eq[m.heap(inst)(16),Link(At(c,0))],cls_tag:Eq[m.heap(c)(8),Count(nonneg(10))],
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,True)))],
        payload_word:Eq[m.heap(inst)(24+(fields+1)*8),Link(At(storage,0))],
        bytearray_tag:Eq[m.heap(storage)(8),Count(nonneg(18))],
        same_base:Eq[actual_base(k,m,row,after,scalar),At(inst,0)],same_storage:Eq[storage_of(row),At(storage,0)])->Eq[
        pcc_memoryview_gc_prepare_clear(w,m,At(scalar_view(row),0),epoch,payload_call(w,count,managed)),prepare_one(m,row)]:
    resolved=trans(cong(lambda base:export_storage(w,m,base,payload_call(w,count,managed)),same_base),
        trans(ordinary_storage(w,m,inst,c,fields,storage,tag,count,ordinary,managed,registered,obj_tag,
            cls_word,cls_tag,fields_word,size_word,payload_word,bytearray_tag),
            sym(cong(lambda ptr:Done(m,ptr),same_storage))))
    return scalar_call_equivalent(k,w,m,row,after,scalar,epoch,held,payload_call(w,count,managed),resolved)


def actual_native_absent_payload(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,tag:Int,count:Int,
        ordinary:OrdinaryTag[tag],managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(inst,0)),Done(m,nonneg(1))],obj_tag:Eq[m.heap(inst)(8),Count(tag)],
        cls_word:Eq[m.heap(inst)(16),Link(At(c,0))],cls_tag:Eq[m.heap(c)(8),Count(nonneg(10))],
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,False)))])->Eq[
        export_storage(w,m,At(inst,0),payload_call(w,count,managed)),Done(m,Null())]:
    match ordinary_classifiers(w,m,inst,c,tag,count,ordinary,managed,registered,obj_tag,cls_word,cls_tag):
        case Both(native,validated):
            actual=absent_payload(w,m,inst,c,fields,
                lambda next:lambda v:is_c_object(w,next,v,count),lambda next:lambda v:ptr_is_instance(w,next,v,managed),
                native,validated,cls_word,fields_word,size_word)
            return ordinary_dispatch(w,m,inst,tag,count,Null(),ordinary,managed,obj_tag,actual)

def actual_native_empty_payload(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,tag:Int,count:Int,
        ordinary:OrdinaryTag[tag],managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(inst,0)),Done(m,nonneg(1))],obj_tag:Eq[m.heap(inst)(8),Count(tag)],
        cls_word:Eq[m.heap(inst)(16),Link(At(c,0))],cls_tag:Eq[m.heap(c)(8),Count(nonneg(10))],
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,True)))],
        empty_word:Eq[m.heap(inst)(24+(fields+1)*8),Link(Null())])->Eq[
        export_storage(w,m,At(inst,0),payload_call(w,count,managed)),Done(m,Null())]:
    match ordinary_classifiers(w,m,inst,c,tag,count,ordinary,managed,registered,obj_tag,cls_word,cls_tag):
        case Both(native,validated):
            actual=empty_payload(w,m,inst,c,fields,
                lambda next:lambda v:is_c_object(w,next,v,count),lambda next:lambda v:ptr_is_instance(w,next,v,managed),
                native,validated,cls_word,fields_word,size_word,empty_word)
            return ordinary_dispatch(w,m,inst,tag,count,Null(),ordinary,managed,obj_tag,actual)
