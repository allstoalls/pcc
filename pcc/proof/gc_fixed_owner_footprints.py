"""Derive owner-inline footprints from stable fixed-role core visitors.

Borrowed/metadata roles are excluded by owned_at. The actual owned words
of ordinary instances, weak references and virtual channel core/endpoints
are within their respective object allocations.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,linear,impossible
from pcc.proof.prelude import Eq,Maybe,Just,And,Both,cong,sym
from pcc.proof.memory import Slot
from pcc.proof.core_slot_slices_source import trace,instance_slot,weak_slot,channel_core_slot,channel_endpoint_slot
from pcc.proof.gc_core_owned_addresses import instance_injective,weak_injective,channel_injective,endpoint_injective
from pcc.proof.gc_slot_ordinal_freshness import owned_at,distinct_actual_trace
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,AddressesOnce
from pcc.proof.gc_list_storage_identity import Inline
from pcc.proof.gc_single_backing_global_freshness import Within
from pcc.proof.gc_owned_trace_footprint import footprint_within,word_block


def instance_member(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(instance_slot(owner,i)),Just(Word(b,o))])->Eq[b,owner]:
    match i:
        case 0:return impossible(e)
        case _:return sym(cong(word_block,e))


def weak_member(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(weak_slot(owner,i)),Just(Word(b,o))])->Eq[b,owner]:
    match i:
        case 0:return impossible(e)
        case _:return sym(cong(word_block,e))


def channel_member(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(channel_core_slot(owner,i)),Just(Word(b,o))])->Eq[b,owner]:
    return sym(cong(word_block,e))


def endpoint_member(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(channel_endpoint_slot(owner,i)),Just(Word(b,o))])->Eq[b,owner]:
    return sym(cong(word_block,e))


def instance_footprint(owner:Nat,n:Nat)->And[
        AddressesOnce(owned_addresses(trace(lambda i:instance_slot(owner,i),0,n))),
        Within(Inline(owner),owned_addresses(trace(lambda i:instance_slot(owner,i),0,n)))]:
    return Both(distinct_actual_trace(lambda i:instance_slot(owner,i),n,0,n,linear(),instance_injective(owner,n)),
        footprint_within(lambda i:instance_slot(owner,i),Inline(owner),n,lambda i:lambda b:lambda o:lambda bound:lambda e:instance_member(owner,i,b,o,e)))


def weak_footprint(owner:Nat,n:Nat)->And[
        AddressesOnce(owned_addresses(trace(lambda i:weak_slot(owner,i),0,n))),
        Within(Inline(owner),owned_addresses(trace(lambda i:weak_slot(owner,i),0,n)))]:
    return Both(distinct_actual_trace(lambda i:weak_slot(owner,i),n,0,n,linear(),weak_injective(owner,n)),
        footprint_within(lambda i:weak_slot(owner,i),Inline(owner),n,lambda i:lambda b:lambda o:lambda bound:lambda e:weak_member(owner,i,b,o,e)))


def channel_footprint(owner:Nat,n:Nat)->And[
        AddressesOnce(owned_addresses(trace(lambda i:channel_core_slot(owner,i),0,n))),
        Within(Inline(owner),owned_addresses(trace(lambda i:channel_core_slot(owner,i),0,n)))]:
    return Both(distinct_actual_trace(lambda i:channel_core_slot(owner,i),n,0,n,linear(),channel_injective(owner,n)),
        footprint_within(lambda i:channel_core_slot(owner,i),Inline(owner),n,lambda i:lambda b:lambda o:lambda bound:lambda e:channel_member(owner,i,b,o,e)))


def endpoint_footprint(owner:Nat)->And[
        AddressesOnce(owned_addresses(trace(lambda i:channel_endpoint_slot(owner,i),0,1))),
        Within(Inline(owner),owned_addresses(trace(lambda i:channel_endpoint_slot(owner,i),0,1)))]:
    return Both(distinct_actual_trace(lambda i:channel_endpoint_slot(owner,i),1,0,1,linear(),endpoint_injective(owner)),
        footprint_within(lambda i:channel_endpoint_slot(owner,i),Inline(owner),1,lambda i:lambda b:lambda o:lambda bound:lambda e:endpoint_member(owner,i,b,o,e)))
