"""Construct normalized footprints across the ordinary managed layouts.

Core external buffers, fixed owner fields, classes and admitted
descriptor layouts use the source-bound slot geometry. The allocation
inventory still supplies actual Backing witnesses. Extension traversals
with arbitrary external code require their separate ownership contract.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data,Fn
from pcc.proof.prelude import And,Both,List,Maybe,Nil,Cons,Refl,absurd
from pcc.proof.memory import Slot
from pcc.proof.core_slot_slices_source import trace,instance_slot,weak_slot,channel_core_slot,channel_endpoint_slot,list_slot
from pcc.proof.class_slot_roles_source import class_slot,class_total
from pcc.proof.described_repeated_slots_source import described_total,described_visit
from pcc.proof.described_repeated_slots import AdmittedGeometry
from pcc.proof.gc_counted_descriptor_owned_addresses import Shape,counted_slot,total
from pcc.proof.gc_fixed_owner_footprints import instance_footprint,weak_footprint,channel_footprint,endpoint_footprint
from pcc.proof.gc_layout_owner_footprints import class_footprint,counted_footprint,described_footprint
from pcc.proof.gc_actual_core_footprints import Layout,storage,slots,geometry
from pcc.proof.gc_list_storage_identity import Storage,Inline,External,Backing
from pcc.proof.gc_disposal_physical_slot_freshness import owned_addresses,AddressesOnce
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.gc_remaining_inline_geometry import Family,total as family_total,slot as family_slot,remaining_footprint
from pcc.proof.gc_continuation_backing_footprint import continuation_footprint
from pcc.proof.gc_single_backing_global_freshness import Footprint,Words,Footprints,FootEnd,FootCons,Within


class Managed(Data):pass


@dataclass(frozen=True)
class Core(Managed):
    layout:Layout


@dataclass(frozen=True)
class Instance(Managed):
    owner:Nat
    count:Nat


@dataclass(frozen=True)
class Weak(Managed):
    owner:Nat
    count:Nat


@dataclass(frozen=True)
class Channel(Managed):
    owner:Nat
    count:Nat


@dataclass(frozen=True)
class Endpoint(Managed):
    owner:Nat


@dataclass(frozen=True)
class Class(Managed):
    owner:Nat
    bases:Nat
    mro:Nat
    methods:Nat
    bm:Bool
    mm:Bool
    fm:Bool
    nb:Nat
    nm:Nat
    nf:Nat


@dataclass(frozen=True)
class Counted(Managed):
    owner:Nat
    shape:Shape
    real:Fn[Nat,Bool]
    elements:Nat


@dataclass(frozen=True)
class Described(Managed):
    owner:Nat
    read:Fn[Nat,Nat]
    descriptor_bytes:Nat
    prefix:Nat
    stride:Nat
    fixed:Nat
    each:Nat
    repeats:Nat
    admitted:AdmittedGeometry[read,descriptor_bytes,prefix,stride,fixed,each,repeats]


@dataclass(frozen=True)
class Remaining(Managed):
    owner:Nat
    family:Family


@dataclass(frozen=True)
class Continuation(Managed):
    owner:Nat
    slots:Nat
    count:Nat


@dataclass(frozen=True)
class Leaf(Managed):
    owner:Nat


def managed_storage(layout:Managed)->Storage:
    match layout:
        case Core(core):return storage(core)
        case Instance(owner,_):return Inline(owner)
        case Weak(owner,_):return Inline(owner)
        case Channel(owner,_):return Inline(owner)
        case Endpoint(owner):return Inline(owner)
        case Class(owner,_,_,_,_,_,_,_,_,_):return Inline(owner)
        case Counted(owner,_,_,_):return Inline(owner)
        case Described(owner,_,_,_,_,_,_,_,_):return Inline(owner)
        case Remaining(owner,_):return Inline(owner)
        case Continuation(owner,buffer,_):return External(owner,buffer)
        case Leaf(owner):return Inline(owner)


def managed_slots(layout:Managed)->List[Slot]:
    match layout:
        case Core(core):return slots(core)
        case Instance(owner,n):return trace(lambda i:instance_slot(owner,i),0,n)
        case Weak(owner,n):return trace(lambda i:weak_slot(owner,i),0,n)
        case Channel(owner,n):return trace(lambda i:channel_core_slot(owner,i),0,n)
        case Endpoint(owner):return trace(lambda i:channel_endpoint_slot(owner,i),0,1)
        case Class(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf):
            return trace(lambda i:class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i),0,class_total(nb,nm,nf))
        case Counted(owner,shape,real,elements):
            return trace(lambda i:counted_slot(shape,owner,real,i),0,total(shape,elements))
        case Described(owner,read,_,prefix,stride,fixed,each,repeats,_):
            return described_visit(read,owner,prefix,stride,fixed,each,repeats,0,described_total(fixed,each,repeats))
        case Remaining(owner,family):return trace(lambda i:family_slot(family,owner,i),0,family_total(family))
        case Continuation(_,buffer,n):return trace(lambda i:list_slot(buffer,True,i),0,n)
        case Leaf(_):return Nil()


def managed_geometry(layout:Managed)->And[
        AddressesOnce(owned_addresses(managed_slots(layout))),Within(managed_storage(layout),owned_addresses(managed_slots(layout)))]:
    match layout:
        case Core(core):return geometry(core)
        case Instance(owner,n):return instance_footprint(owner,n)
        case Weak(owner,n):return weak_footprint(owner,n)
        case Channel(owner,n):return channel_footprint(owner,n)
        case Endpoint(owner):return endpoint_footprint(owner)
        case Class(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf):return class_footprint(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf)
        case Counted(owner,shape,real,elements):return counted_footprint(shape,owner,real,elements)
        case Described(owner,read,descriptor_bytes,prefix,stride,fixed,each,repeats,admitted):
            return described_footprint(read,owner,descriptor_bytes,prefix,stride,fixed,each,repeats,admitted)
        case Remaining(owner,family):return remaining_footprint(family,owner)
        case Continuation(owner,buffer,n):return continuation_footprint(owner,buffer,True,n)
        case Leaf(_):return Both(Refl(),lambda b:lambda o:lambda absent:absurd(true_is_false(False,absent,Refl())))


def managed_roster(layouts:List[Managed])->List[Footprint]:
    match layouts:
        case Nil():return Nil()
        case Cons(layout,rest):return Cons(Words(managed_storage(layout),owned_addresses(managed_slots(layout))),managed_roster(rest))


class ManagedBacking[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],layouts:List[Managed]](Data):pass


@dataclass(frozen=True)
class ManagedEnd[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]]](ManagedBacking[thing,raw_owner,Nil()]):pass


@dataclass(frozen=True)
class ManagedNext[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],layout:Managed,rest:List[Managed]](
        ManagedBacking[thing,raw_owner,Cons(layout,rest)]):
    backing:Backing[thing,raw_owner,managed_storage(layout)]
    more:ManagedBacking[thing,raw_owner,rest]


def managed_footprints(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],layouts:List[Managed],
        admitted:ManagedBacking[thing,raw_owner,layouts])->Footprints[thing,raw_owner,managed_roster(layouts)]:
    match layouts,admitted:
        case Nil(),ManagedEnd():return FootEnd()
        case Cons(layout,rest),ManagedNext(backing,more):
            shape=managed_geometry(layout)
            return FootCons(backing,shape.left,shape.right,managed_footprints(thing,raw_owner,rest,more))
