"""Actual dictionary metadata reset, after a handled clear visit.

Offsets use allocation identity plus displacement: entries can point
inside the same backing as indices. The natural loop lengths are the
nonnegative parts of the actual signed used/capacity loads. The selected
backing route here is canonical At, not NULL or a tagged value.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg,negsuc
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import Memory,Ptr,At,Count,Out,Done,Fault,store,bind,is_null,load_ptr,load_i64
from pcc.proof.integer import pos


def reset_counts(m:Memory,b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int)->Out[Unit]:
    match n:
        case 0:return Done(m,Tt())
        case _:
            return bind(store(m,At(b,0),start+i*stride,Count(value)),lambda mid:lambda _:reset_counts(mid,b,start,stride,i+1,n-1,value))


def dict_reset_entries(m:Memory,obj:Nat,e:Ptr)->Out[Unit]:
    match e:
        case At(b,start):
            return bind(load_i64(m,At(obj,0),48),lambda now:lambda used:reset_counts(now,b,start,24,0,pos(used),nonneg(0)))
        case _:
            return Done(m,Tt()) if is_null(e) else Fault()


def dict_reset_indices(m:Memory,obj:Nat,e:Ptr)->Out[Unit]:
    match e:
        case At(b,start):
            return bind(load_i64(m,At(obj,0),24),lambda now:lambda capacity:reset_counts(now,b,start,8,0,pos(capacity),negsuc(0)))
        case _:
            return Done(m,Tt()) if is_null(e) else Fault()


def dict_reset_lengths(m:Memory,obj:Nat)->Out[Unit]:
    return bind(store(m,At(obj,0),16,Count(nonneg(0))),lambda mid:lambda _:store(mid,At(obj,0),48,Count(nonneg(0))))


def dict_after_entries(m:Memory,obj:Nat)->Out[Unit]:
    return bind(load_ptr(m,At(obj,0),32),lambda now:lambda indices:
        bind(dict_reset_indices(now,obj,indices),lambda mid:lambda _:dict_reset_lengths(mid,obj)))


def dict_clear_metadata(m:Memory,obj:Nat)->Out[Unit]:
    return bind(load_i64(m,At(obj,0),24),lambda now:lambda capacity:
        Done(now,Tt()) if capacity==nonneg(1) else
        bind(load_ptr(now,At(obj,0),40),lambda mid:lambda entries:
            bind(dict_reset_entries(mid,obj,entries),lambda after:lambda _:dict_after_entries(after,obj))))
