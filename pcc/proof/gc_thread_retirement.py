"""Thread exclusion, handoff and terminal ownership projection."""
from __future__ import annotations
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.gc_thread_retirement_source import thread_mark,handoff_count,thread_note,thread_count,thread_registration
from pcc.proof.gc_private_scan_source import stopped_request
from pcc.proof.prelude import Eq,And,Both,Refl
from pcc.proof.runtime import Nat,Bool,nonneg,linear, rewrite

def deferred_thread()->Eq[deferred_kind(nonneg(27)),True]:
    return Refl()

def thread_scan_stop(flag:Bool)->Eq[stopped_request(27,flag,False,True,True),True]:
    return Refl()

def active_handoff_positive(other:Nat)->Eq[1<=handoff_count(other,True),True]:
    return linear()

def reachable_thread_unmarked()->Eq[thread_mark(False,True),False]:
    return Refl()

def exact_thread_completion(target:Nat)->Eq[thread_count(thread_mark(True,True),thread_note(target,target,0)),1]:
    return rewrite(nat_eq_refl(target),Refl())

def unrelated_thread_not_counted(target:Nat,actual:Nat,different:Eq[target==actual,False])->Eq[
        thread_count(thread_mark(True,True),thread_note(target,actual,0)),0]:
    return rewrite(different,Refl())


from pcc.proof.ordinary_func_tracking import OrdinaryInput,actual_registration,registered,registered_header
from pcc.proof.full_func_header_alloc_source import full_flags_offset
from pcc.proof.memory import At,Count,Done,Memory,Ptr,World,cell
from pcc.proof.prelude import Tt

def successful_thread_registration(w:World,m:Memory,owner:Nat,d:Nat,first:Nat,chunk:Nat,k:Nat,old:Ptr,
        fresh:Eq[cell(m,At(owner,full_flags_offset()),0),Count(nonneg(0))],
        before:OrdinaryInput[m,owner,d,first,chunk,k,old])->And[
        Eq[thread_registration(w,m,At(owner,0),True),Done(registered(m,owner,d,chunk,k),Tt())],
        Eq[cell(registered(m,owner,d,chunk,k),At(owner,full_flags_offset()),0),Count(nonneg(131074))]]:
    return Both(actual_registration(w,m,owner,d,first,chunk,k,old,fresh,before),
                registered_header(m,owner,d,chunk,k,before.chunk_apart))

def failed_thread_registration(w:World,m:Memory,obj:Ptr)->Eq[thread_registration(w,m,obj,False),Done(m,Tt())]:
    return Refl()
