"""Actual ordinary-instance payload lookup and sealed geometry."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,nonneg,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl
from pcc.proof.memory import Memory,World,Ptr,At,Null,Tagged,Link,Count,Done,Out,is_null,is_tagged
from pcc.proof.collector_refinement import reads_ptr,reads_count,step
from pcc.proof.class_slot_roles_source import physical_instance_size
from pcc.proof.class_slot_roles import physical_size_counts
from pcc.proof.view_payload_lookup_source import instance_storage_slot_count,instance_builtin_payload_slot,py_bytearray_payload

def exact_count(w:World,m:Memory,c:Nat,fields:Nat,payload:Bool,
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,payload)))])->Eq[
        instance_storage_slot_count(w,m,At(c,0)),Done(m,nonneg(fields+1+(1 if payload else 0)))]:
    return rewrite(reads_count(m,At(c,0),72,nonneg(fields),fields_word),
        rewrite(reads_count(m,At(c,0),88,nonneg(physical_instance_size(fields,payload)),size_word),
        rewrite(physical_size_counts(fields,payload),Refl())))

def present_slot(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,True)))])->Eq[
        instance_builtin_payload_slot(w,m,At(inst,0),At(c,0)),
        Done(m,At(inst,24+(fields+1)*8))]:
    beyond:Eq[nonneg(fields+2)<=nonneg(fields+1),False]=linear()
    offset:Eq[0+(24+(fields+1)*8),24+(fields+1)*8]=linear()
    return rewrite(reads_count(m,At(c,0),72,nonneg(fields),fields_word),
        rewrite(exact_count(w,m,c,fields,True,fields_word,size_word),
            rewrite(beyond,rewrite(offset,Refl()))))

def absent_slot(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,False)))])->Eq[
        instance_builtin_payload_slot(w,m,At(inst,0),At(c,0)),Done(m,Null())]:
    clamped:Eq[nonneg(fields+1)<=nonneg(fields+1),True]=linear()
    return rewrite(reads_count(m,At(c,0),72,nonneg(fields),fields_word),
        rewrite(exact_count(w,m,c,fields,False,fields_word,size_word),rewrite(clamped,Refl())))

def actual_payload(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,storage:Nat,
        c_object:Fn[Memory,Ptr,Out[Int]],instance:Fn[Memory,Ptr,Out[Bool]],
        native:Eq[c_object(m)(At(inst,0)),Done(m,nonneg(0))],
        validated:Eq[instance(m)(At(inst,0)),Done(m,True)],
        cls_word:Eq[m.heap(inst)(16),Link(At(c,0))],
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,True)))],
        payload_word:Eq[m.heap(inst)(24+(fields+1)*8),Link(At(storage,0))],
        bytearray_tag:Eq[m.heap(storage)(8),Count(nonneg(18))])->Eq[
        py_bytearray_payload(w,m,At(inst,0),c_object,instance),Done(m,At(storage,0))]:
    return rewrite(native,rewrite(validated,
        rewrite(reads_ptr(m,At(inst,16),0,At(c,0),cls_word),
        rewrite(present_slot(w,m,inst,c,fields,fields_word,size_word),
        rewrite(reads_ptr(m,At(inst,24+(fields+1)*8),0,At(storage,0),payload_word),
        rewrite(reads_count(m,At(storage,0),8,nonneg(18),bytearray_tag),Refl()))))))

def absent_payload(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,
        c_object:Fn[Memory,Ptr,Out[Int]],instance:Fn[Memory,Ptr,Out[Bool]],
        native:Eq[c_object(m)(At(inst,0)),Done(m,nonneg(0))],
        validated:Eq[instance(m)(At(inst,0)),Done(m,True)],
        cls_word:Eq[m.heap(inst)(16),Link(At(c,0))],
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,False)))])->Eq[
        py_bytearray_payload(w,m,At(inst,0),c_object,instance),Done(m,Null())]:
    return rewrite(native,rewrite(validated,
        rewrite(reads_ptr(m,At(inst,16),0,At(c,0),cls_word),
        rewrite(absent_slot(w,m,inst,c,fields,fields_word,size_word),Refl()))))

def empty_payload(w:World,m:Memory,inst:Nat,c:Nat,fields:Nat,
        c_object:Fn[Memory,Ptr,Out[Int]],instance:Fn[Memory,Ptr,Out[Bool]],
        native:Eq[c_object(m)(At(inst,0)),Done(m,nonneg(0))],
        validated:Eq[instance(m)(At(inst,0)),Done(m,True)],
        cls_word:Eq[m.heap(inst)(16),Link(At(c,0))],
        fields_word:Eq[m.heap(c)(72),Count(nonneg(fields))],
        size_word:Eq[m.heap(c)(88),Count(nonneg(physical_instance_size(fields,True)))],
        payload_word:Eq[m.heap(inst)(24+(fields+1)*8),Link(Null())])->Eq[
        py_bytearray_payload(w,m,At(inst,0),c_object,instance),Done(m,Null())]:
    return rewrite(native,rewrite(validated,
        rewrite(reads_ptr(m,At(inst,16),0,At(c,0),cls_word),
        rewrite(present_slot(w,m,inst,c,fields,fields_word,size_word),
        rewrite(reads_ptr(m,At(inst,24+(fields+1)*8),0,Null(),payload_word),Refl())))))

def null_or_tagged_payload(w:World,m:Memory,value:Ptr,
        c_object:Fn[Memory,Ptr,Out[Int]],instance:Fn[Memory,Ptr,Out[Bool]],
        no_header:Eq[is_null(value) or is_tagged(value),True])->Eq[
        py_bytearray_payload(w,m,value,c_object,instance),Done(m,Null())]:
    match value:
        case Null():return Refl()
        case Tagged(_):return Refl()
        case _:
            return impossible(no_header)
