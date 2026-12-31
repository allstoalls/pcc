"""Actual native instance and C-extension guards with explicit registry read."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Int,Bool,Fn,Data,nonneg,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr
from pcc.proof.memory import World,Memory,Ptr,At,Link,Count,Done,Out
from pcc.proof.collector_refinement import reads_count,reads_ptr,step,look
from pcc.proof.integer import int_eq_true
from pcc.proof.view_payload_classifiers_source import (
    pcc_capi_is_cext_type_tag,is_c_object,ptr_can_have_header,ptr_is_class_of_validated_instance,ptr_is_instance,
)

def below_cext(w:World,m:Memory,tag:Int,count:Int,below:Eq[tag<nonneg(65536),True])->Eq[
        pcc_capi_is_cext_type_tag(w,m,tag,count),Done(m,nonneg(0))]:
    negative:Eq[nonneg(0)<=tag-nonneg(65536),False]=linear(below)
    return rewrite(negative,Refl())

def native_object(w:World,m:Memory,v:Nat,tag:Int,count:Int,word:Eq[m.heap(v)(8),Count(tag)],
        below:Eq[tag<nonneg(65536),True])->Eq[is_c_object(w,m,At(v,0),count),Done(m,nonneg(0))]:
    return step(reads_count(m,At(v,0),8,tag,word),step(below_cext(w,m,tag,count,below),Refl()))

def managed_header(w:World,m:Memory,v:Nat,managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(v,0)),Done(m,nonneg(1))])->Eq[
        ptr_can_have_header(w,m,At(v,0),managed),Done(m,True)]:
    return step(registered,Refl())

def valid_class(w:World,m:Memory,c:Nat,tag:Eq[m.heap(c)(8),Count(nonneg(10))])->Eq[
        ptr_is_class_of_validated_instance(w,m,At(c,0)),Done(m,True)]:
    return step(reads_count(m,At(c,0),8,nonneg(10),tag),Refl())

def core_instance(w:World,m:Memory,v:Nat,c:Nat,managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(v,0)),Done(m,nonneg(1))],
        obj_tag:Eq[m.heap(v)(8),Count(nonneg(11))],class_word:Eq[m.heap(v)(16),Link(At(c,0))],
        cls_tag:Eq[m.heap(c)(8),Count(nonneg(10))])->Eq[ptr_is_instance(w,m,At(v,0),managed),Done(m,True)]:
    return rewrite(managed_header(w,m,v,managed,registered),
        rewrite(reads_count(m,At(v,0),8,nonneg(11),obj_tag),
        rewrite(reads_ptr(m,At(v,16),0,At(c,0),class_word),rewrite(valid_class(w,m,c,cls_tag),Refl()))))

def not_core(tag:Int,low:Eq[nonneg(104)<=tag,True])->Eq[tag==nonneg(11),False]:
    match look(tag==nonneg(11)):
        case Inr(other):return other
        case Inl(same):
            match int_eq_true(tag,nonneg(11),same):
                case Refl():return impossible(low)

def class_instance(w:World,m:Memory,v:Nat,c:Nat,tag:Int,managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(v,0)),Done(m,nonneg(1))],low:Eq[nonneg(104)<=tag,True],
        obj_tag:Eq[m.heap(v)(8),Count(tag)],class_word:Eq[m.heap(v)(16),Link(At(c,0))],
        cls_tag:Eq[m.heap(c)(8),Count(nonneg(10))])->Eq[ptr_is_instance(w,m,At(v,0),managed),Done(m,True)]:
    other=not_core(tag,low)
    not_builtin:Eq[tag<nonneg(104),False]=linear(low)
    return rewrite(managed_header(w,m,v,managed,registered),
        rewrite(reads_count(m,At(v,0),8,tag,obj_tag),rewrite(other,rewrite(not_builtin,
        rewrite(reads_ptr(m,At(v,16),0,At(c,0),class_word),rewrite(valid_class(w,m,c,cls_tag),Refl()))))))

class OrdinaryTag[tag:Int](Data):pass
@dataclass(frozen=True)
class InstanceTag(OrdinaryTag[nonneg(11)]):pass
@dataclass(frozen=True)
class UserClassTag[tag:Int](OrdinaryTag[tag]):
    low:Eq[nonneg(104)<=tag,True]
    high:Eq[tag<nonneg(65536),True]

def ordinary_classifiers(w:World,m:Memory,v:Nat,c:Nat,tag:Int,count:Int,
        ordinary:OrdinaryTag[tag],managed:Fn[Memory,Ptr,Out[Int]],
        registered:Eq[managed(m)(At(v,0)),Done(m,nonneg(1))],
        obj_tag:Eq[m.heap(v)(8),Count(tag)],class_word:Eq[m.heap(v)(16),Link(At(c,0))],
        cls_tag:Eq[m.heap(c)(8),Count(nonneg(10))])->And[
        Eq[is_c_object(w,m,At(v,0),count),Done(m,nonneg(0))],
        Eq[ptr_is_instance(w,m,At(v,0),managed),Done(m,True)]]:
    match ordinary:
        case InstanceTag():
            return Both(native_object(w,m,v,nonneg(11),count,obj_tag,Refl()),
                core_instance(w,m,v,c,managed,registered,obj_tag,class_word,cls_tag))
        case UserClassTag(low,high):
            return Both(native_object(w,m,v,tag,count,obj_tag,high),
                class_instance(w,m,v,c,tag,managed,registered,low,obj_tag,class_word,cls_tag))
