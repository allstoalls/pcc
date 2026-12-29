"""The actual nonempty tuple cut and omitted-owner registration."""
from __future__ import annotations

from pcc.proof.gc_tuple_publication_source import tuple_child_eligible,tuple_membership,tuple_registration,nested_membership
from pcc.proof.gc_private_scan_source import stopped_request
from pcc.proof.ordinary_func_tracking import OrdinaryInput,actual_registration,registered,registered_header
from pcc.proof.full_func_header_alloc_source import full_flags_offset
from pcc.proof.memory import At,Count,Done,Memory,Ptr,World,cell
from pcc.proof.prelude import Eq,And,Both,Refl,Tt
from pcc.proof.runtime import Nat,Bool,nonneg,rewrite

def native_thread_eligible(length:Nat)->Eq[tuple_child_eligible(27,length),True]:
    return Refl()

def tuple_chain_unbounded(depth:Nat)->Eq[nested_membership(depth),True]:
    match depth:
        case 0:
            return Refl()
        case _:
            return rewrite(tuple_chain_unbounded(depth-1),Refl())

def tracked_tuple_never_loses_membership(tag:Nat,length:Nat)->Eq[tuple_membership(True,tag,length),True]:
    return Refl()

def tracked_tuple_requires_stop(flag:Bool)->Eq[stopped_request(7,flag,False,True,True),True]:
    return Refl()

def fresh_tuple_thread_registration(w:World,m:Memory,owner:Nat,d:Nat,first:Nat,chunk:Nat,k:Nat,old:Ptr,
        fresh:Eq[cell(m,At(owner,full_flags_offset()),0),Count(nonneg(0))],
        before:OrdinaryInput[m,owner,d,first,chunk,k,old])->And[
        Eq[tuple_registration(w,m,At(owner,0),False,27,0),Done(registered(m,owner,d,chunk,k),Tt())],
        Eq[cell(registered(m,owner,d,chunk,k),At(owner,full_flags_offset()),0),Count(nonneg(131074))]]:
    return Both(actual_registration(w,m,owner,d,first,chunk,k,old,fresh,before),
                registered_header(m,owner,d,chunk,k,before.chunk_apart))
