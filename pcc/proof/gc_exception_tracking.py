"""Checked registration effect before the completed EXC owner escapes."""
from __future__ import annotations

from pcc.proof.gc_exception_tracking_source import exception_finish_registration
from pcc.proof.ordinary_func_tracking import OrdinaryInput, actual_registration, registered, registered_header
from pcc.proof.full_func_header_alloc_source import full_flags_offset
from pcc.proof.memory import At, Count, Done, Memory, Ptr, World, cell
from pcc.proof.prelude import And, Both, Eq, Refl, Tt
from pcc.proof.runtime import Nat, nonneg


def successful_registration(w:World,m:Memory,owner:Nat,d:Nat,first:Nat,chunk:Nat,k:Nat,old:Ptr,
        fresh:Eq[cell(m,At(owner,full_flags_offset()),0),Count(nonneg(0))],
        before:OrdinaryInput[m,owner,d,first,chunk,k,old])->And[
        Eq[exception_finish_registration(w,m,At(owner,0),True),Done(registered(m,owner,d,chunk,k),Tt())],
        Eq[cell(registered(m,owner,d,chunk,k),At(owner,full_flags_offset()),0),Count(nonneg(131074))]]:
    return Both(actual_registration(w,m,owner,d,first,chunk,k,old,fresh,before),
                registered_header(m,owner,d,chunk,k,before.chunk_apart))


def unsuccessful_no_registration(w:World,m:Memory,obj:Ptr)->Eq[
        exception_finish_registration(w,m,obj,False),Done(m,Tt())]:
    return Refl()
