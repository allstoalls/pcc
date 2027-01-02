"""Selected actual set and virtual-channel post-visit metadata resets.

The set's mapped entries are canonical allocation/offset pointers. Its
loop writes NULL to the key then zero to the hash at each capacity
position, including absent and dummy keys. The channel branch changes
only numeric metadata; it does not change capacity or an owning slot.
The actual signed loop count is interpreted as its nonnegative part,
with physical fitting source arithmetic an admission.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Count,Out,Done,Fault,store,bind,is_null,load_ptr,load_i64
from pcc.proof.integer import pos


def set_reset_rows(m:Memory,b:Nat,start:Nat,i:Nat,n:Nat)->Out[Unit]:
    match n:
        case 0:return Done(m,Tt())
        case _:
            return bind(store(m,At(b,0),start+i*16+8,Link(Null())),lambda one:lambda _:
                bind(store(one,At(b,0),start+i*16,Count(nonneg(0))),lambda two:lambda _:
                    set_reset_rows(two,b,start,i+1,n-1)))


def set_reset_entries(m:Memory,obj:Nat,entries:Ptr)->Out[Unit]:
    match entries:
        case At(b,start):
            return bind(load_i64(m,At(obj,0),24),lambda now:lambda capacity:set_reset_rows(now,b,start,0,pos(capacity)))
        case _:
            return Done(m,Tt()) if is_null(entries) else Fault()


def set_reset_lengths(m:Memory,obj:Nat)->Out[Unit]:
    return bind(store(m,At(obj,0),16,Count(nonneg(0))),lambda one:lambda _:
        store(one,At(obj,0),32,Count(nonneg(0))))


def set_clear_metadata(m:Memory,obj:Nat)->Out[Unit]:
    return bind(load_ptr(m,At(obj,0),40),lambda now:lambda entries:
        bind(set_reset_entries(now,obj,entries),lambda one:lambda _:set_reset_lengths(one,obj)))


def core_metadata(m:Memory,obj:Nat)->Out[Unit]:
    return bind(store(m,At(obj,0),32,Count(nonneg(0))),lambda first:lambda _:
        bind(store(first,At(obj,0),40,Count(nonneg(0))),lambda second:lambda _:
            store(second,At(obj,0),48,Count(nonneg(0)))))


def endpoint_metadata(m:Memory,obj:Nat)->Out[Unit]:
    return store(m,At(obj,0),32,Count(nonneg(1)))


def channel_clear_metadata(m:Memory,obj:Nat)->Out[Unit]:
    return bind(load_i64(m,At(obj,0),16),lambda now:lambda kind:
        core_metadata(now,obj) if kind==nonneg(0) else
        endpoint_metadata(now,obj) if kind==nonneg(1) or kind==nonneg(2) else Done(now,Tt()))
