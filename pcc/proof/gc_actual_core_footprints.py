"""Construct footprint witnesses for actual stable core visitors.

Each layout carries the owner and its exact raw backing, if any. The
list item pointer and dictionary entry pointer are normalized to the
allocation identity. A shared empty dict has no owning table words. The existing allocation
inventory must still prove the Backing relation; no distinct raw
allocations are asserted simply because their object identities differ.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data,Fn,impossible
from pcc.proof.prelude import And,Both,List,Maybe,Nil,Cons,Eq,Refl
from pcc.proof.memory import Slot
from pcc.proof.core_slot_slices_source import tuple_slot,set_slot,dict_slot,trace
from pcc.proof.gc_core_owned_addresses import tuple_addresses_unique,set_addresses_unique,dictionary_addresses_unique
from pcc.proof.gc_disposal_physical_slot_freshness import owned_addresses,AddressesOnce,WordAddress
from pcc.proof.gc_list_storage_identity import Storage,Inline,External,Backing
from pcc.proof.gc_single_backing_global_freshness import Footprint,Words,Footprints,FootEnd,FootCons,Within
from pcc.proof.gc_owned_trace_footprint import normalized_list_visit,normalized_list_unique,normalized_list_within,tuple_within,set_within
from pcc.proof.gc_dict_table_footprint import combined_dict_slot,combined_unique,combined_within


class Layout(Data):pass


@dataclass(frozen=True)
class ListLayout(Layout):
    storage:Storage
    count:Nat


@dataclass(frozen=True)
class TupleLayout(Layout):
    owner:Nat
    count:Nat


@dataclass(frozen=True)
class SetLayout(Layout):
    owner:Nat
    entries:Nat
    mapped:Bool
    occupied:Fn[Nat,Bool]
    count:Nat


@dataclass(frozen=True)
class DictLayout(Layout):
    owner:Nat
    backing:Nat
    capacity:Nat
    mapped:Bool
    occupied:Fn[Nat,Bool]
    count:Nat
    extent:Eq[count<=2*capacity,True]


@dataclass(frozen=True)
class SharedDictLayout(Layout):
    owner:Nat


def storage(layout:Layout)->Storage:
    match layout:
        case ListLayout(s,_):return s
        case TupleLayout(owner,_):return Inline(owner)
        case SetLayout(owner,entries,_,_,_):return External(owner,entries)
        case DictLayout(owner,backing,_,_,_,_,_):return External(owner,backing)
        case SharedDictLayout(owner):return Inline(owner)


def slots(layout:Layout)->List[Slot]:
    match layout:
        case ListLayout(s,n):return trace(lambda i:normalized_list_visit(s,i),0,n)
        case TupleLayout(owner,n):return trace(lambda i:tuple_slot(owner,i),0,n)
        case SetLayout(_,entries,mapped,occupied,n):return trace(lambda i:set_slot(entries,mapped,occupied,i),0,n)
        case DictLayout(_,backing,capacity,mapped,occupied,n,_):return trace(lambda i:combined_dict_slot(backing,capacity,mapped,occupied,i),0,n)
        case SharedDictLayout(_):return Nil()


def shared_empty_within(owner:Nat,b:Nat,o:Nat,here:Eq[False,True])->Eq[b,owner]:
    return impossible(here)


def geometry(layout:Layout)->And[AddressesOnce(owned_addresses(slots(layout))),Within(storage(layout),owned_addresses(slots(layout)))]:
    match layout:
        case ListLayout(s,n):return Both(normalized_list_unique(s,n),normalized_list_within(s,n))
        case TupleLayout(owner,n):return Both(tuple_addresses_unique(owner,n),tuple_within(owner,n))
        case SetLayout(owner,entries,mapped,occupied,n):return Both(set_addresses_unique(entries,mapped,occupied,n),set_within(owner,entries,mapped,occupied,n))
        case DictLayout(owner,backing,capacity,mapped,occupied,n,_):return Both(
            combined_unique(backing,capacity,mapped,occupied,n),combined_within(owner,backing,capacity,mapped,occupied,n))
        case SharedDictLayout(owner):return Both(Refl(),lambda b:lambda o:lambda here:shared_empty_within(owner,b,o,here))


def roster(layouts:List[Layout])->List[Footprint]:
    match layouts:
        case Nil():return Nil()
        case Cons(layout,rest):return Cons(Words(storage(layout),owned_addresses(slots(layout))),roster(rest))


class Backings[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],layouts:List[Layout]](Data):pass


@dataclass(frozen=True)
class BackingEnd[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]]](Backings[thing,raw_owner,Nil()]):pass


@dataclass(frozen=True)
class BackingNext[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],layout:Layout,rest:List[Layout]](
        Backings[thing,raw_owner,Cons(layout,rest)]):
    backing:Backing[thing,raw_owner,storage(layout)]
    more:Backings[thing,raw_owner,rest]


def footprints(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],layouts:List[Layout],
        backings:Backings[thing,raw_owner,layouts])->Footprints[thing,raw_owner,roster(layouts)]:
    match layouts,backings:
        case Nil(),BackingEnd():return FootEnd()
        case Cons(layout,rest),BackingNext(backing,more):
            g=geometry(layout)
            return FootCons(backing,g.left,g.right,footprints(thing,raw_owner,rest,more))
