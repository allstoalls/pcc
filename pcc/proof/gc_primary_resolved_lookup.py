"""Connect the actual exact-cell resolver to the tracked-index query.

A stable mapped descriptor supplies the slab offset, stride, reciprocal
and side-array storage. The usual fast resolver equals the general
exact quotient. The primary source therefore reads the very same
eight-byte side word. Cold/no exact-cell fallback is a distinct source
case; it is never treated as an unconditionally empty hash table.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data
from pcc.proof.prelude import Eq,And,Both,Maybe,Just,Nothing,cong,trans,sym
from pcc.proof.memory import Memory,World,Ptr,At,Null,Done,Link
from pcc.proof.side_slot_source import usual_side_slot
from pcc.proof.allocator_side_cell_source import existing_side_slot
from pcc.proof.allocator_side_cell import exact_side_slot
from pcc.proof.side_slot import same_slot
from pcc.proof.primary_index_find_source import primary_find
from pcc.proof.gc_callback_revalidation_physical_lookup import Lookup,side_read


def address_of(slot:Maybe[Ptr])->Ptr:
    match slot:
        case Just(p):return p
        case Nothing():return Null()


class Resolved[w:World,m:Memory,obj:Nat,side:Ptr](Data):pass


@dataclass(frozen=True)
class FromResolver[w:World,m:Memory,obj:Nat,side:Ptr](Resolved[w,m,obj,side]):
    lookup:Lookup[w,m,obj]
    same:Eq[lookup.side,side]
    ended:Eq[primary_find(m,At(obj,0),side,lookup.slots_cell,lookup.cap_cell,lookup.bits,lookup.home),
        Done(m,w.node_of(At(obj,0)))]


def bind_resolver(w:World,m:Memory,obj:Nat,side:Ptr,lookup:Lookup[w,m,obj],
        same:Eq[lookup.side,side])->Resolved[w,m,obj,side]:
    return FromResolver(lookup,same,trans(sym(cong(lambda p:primary_find(m,At(obj,0),p,
        lookup.slots_cell,lookup.cap_cell,lookup.bits,lookup.home),same)),lookup.ended))


def usual_exact_read(w:World,m:Memory,obj:Nat,stride:Nat,count:Nat,prefix:Nat,offset:Nat,k:Nat,reciprocal:Nat,
        block:Nat,start:Nat,slots_cell:Ptr,cap_cell:Ptr,bits:Nat,home:Nat,node:Ptr,
        positive:Eq[0<stride,True],sizes:Eq[stride<=65536,True],
        front:Eq[prefix==48 or prefix==32,True],short:Eq[prefix<=48,True],
        inside:Eq[offset<65536,True],room:Eq[k<count,True],exact:Eq[offset,prefix+k*stride],
        word:Eq[m.heap(block)(start+k*8),Link(node)],same_node:Eq[node,w.node_of(At(obj,0))])->Resolved[
            w,m,obj,address_of(usual_side_slot(stride,count,prefix,offset,reciprocal,block,start,0))]:
    exact_address=trans(same_slot(stride,count,prefix,offset,reciprocal,block,start,0,positive,sizes,front,short),
        exact_side_slot(stride,count,prefix,offset,k,block,start,0,positive,front,inside,room,exact))
    resolved=side_read(w,m,obj,block,start+k*8,slots_cell,cap_cell,bits,home,node,word,same_node)
    return bind_resolver(w,m,obj,address_of(usual_side_slot(stride,count,prefix,offset,reciprocal,block,start,0)),
        resolved,sym(cong(address_of,exact_address)))
