"""Sealed instance geometry and exact scan count across arbitrary reservations."""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat, rewrite
from pcc.proof.prelude import Eq, Refl, Cons, Nil, List, Both, And
from pcc.proof.class_layout_seal_source import S, reserve, accepted, seal, size, scan_words, operations
from pcc.proof.class_slot_roles import physical_size_counts

def first_seal(fields:Nat,payload:Bool)->Eq[seal(S(fields,payload,False)),S(fields,payload,True)]:
    return Refl()

def reserve_sealed(fields:Nat,payload:Bool)->Eq[reserve(S(fields,payload,True)),S(fields,payload,True)]:
    match payload:
        case True:
            return Refl()
        case False:
            return Refl()

def reject_late_growth(fields:Nat)->And[
        Eq[accepted(S(fields,False,True)),False],
        Eq[reserve(S(fields,False,True)),S(fields,False,True)]]:
    return Both(Refl(),Refl())

def reserve_before_seal(fields:Nat)->And[
        Eq[accepted(S(fields,False,False)),True],
        Eq[seal(reserve(S(fields,False,False))),S(fields,True,True)]]:
    return Both(Refl(),Refl())

def existing_payload_always_admitted(fields:Nat, sealed:Bool)->And[
        Eq[accepted(S(fields,True,sealed)),True],
        Eq[reserve(S(fields,True,sealed)),S(fields,True,sealed)]]:
    return Both(Refl(),Refl())

def stable_after_seal(fields:Nat,payload:Bool,attempts:List[Bool])->Eq[
        operations(S(fields,payload,True),attempts),S(fields,payload,True)]:
    match attempts:
        case Nil():
            return Refl()
        case Cons(reserving,rest):
            match reserving:
                case True:
                    return rewrite(reserve_sealed(fields,payload),stable_after_seal(fields,payload,rest))
                case False:
                    return stable_after_seal(fields,payload,rest)

def stable_scan_words(fields:Nat,payload:Bool,attempts:List[Bool])->Eq[
        scan_words(operations(S(fields,payload,True),attempts)),
        fields+1+(1 if payload else 0)]:
    return rewrite(stable_after_seal(fields,payload,attempts),physical_size_counts(fields,payload))

def reclassification_size(oldfields:Nat,newfields:Nat,oldpayload:Bool,newpayload:Bool,
        oldsteps:List[Bool],newsteps:List[Bool],
        same:Eq[size(S(oldfields,oldpayload,True)),size(S(newfields,newpayload,True))])->Eq[
        size(operations(S(oldfields,oldpayload,True),oldsteps)),
        size(operations(S(newfields,newpayload,True),newsteps))]:
    return rewrite(stable_after_seal(oldfields,oldpayload,oldsteps),
                   rewrite(stable_after_seal(newfields,newpayload,newsteps),same))

from pcc.proof.prelude import cong, trans
from pcc.proof.class_slot_roles_source import instance_fields_count

def reclassification_scan_words(oldfields:Nat,newfields:Nat,oldpayload:Bool,newpayload:Bool,
        oldsteps:List[Bool],newsteps:List[Bool],
        fields_match:Eq[oldfields,newfields],
        size_match:Eq[size(S(oldfields,oldpayload,True)),size(S(newfields,newpayload,True))])->Eq[
        scan_words(operations(S(oldfields,oldpayload,True),oldsteps)),
        scan_words(operations(S(newfields,newpayload,True),newsteps))]:
    shape_match=cong(lambda n:instance_fields_count(n,size(S(oldfields,oldpayload,True))),fields_match)
    extent_match=cong(lambda n:instance_fields_count(newfields,n),size_match)
    return rewrite(stable_after_seal(oldfields,oldpayload,oldsteps),
                   rewrite(stable_after_seal(newfields,newpayload,newsteps),trans(shape_match,extent_match)))
