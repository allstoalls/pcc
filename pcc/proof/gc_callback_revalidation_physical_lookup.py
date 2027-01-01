"""Relate callback revalidation's logical index reads to physical queries.

The primary side address or shard cells are the admitted allocator
resolution for a stopped-world object. The source projection then reads
the actual side word, or traverses the stable hash table. The result is
bound to the current World index and to the particular callback row:
index miss, mismatched saved node, owner or hold, or accepted identity.
The full allocator and shard selection history remains a separate cut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,Type,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Cons,Nil,Unit,cong,trans,sym
from pcc.proof.memory import Memory,World,Ptr,At,Null,Done,Link,Count,Flags,cell
from pcc.proof.runtime import nonneg
from pcc.proof.collector_refinement import reads_ptr
from pcc.proof.allocator_hash_probe_source import Probe,Hit,Vacancy
from pcc.proof.allocator_probe_roster_source import roster_from,power_two,occupancy
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.primary_index_find_source import primary_find
from pcc.proof.primary_index_find import primary_side,primary_hash,answer,key_ptr
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured
from pcc.proof.gc_callback_revalidation_short_circuit import (
    ReadCase,ReadEmpty,ReadMissing,ReadChanged,ReadCleared,ReadWrongOwner,ReadNoOwner,ReadNoHold,ReadAccepted,
)


class Lookup[w:World,m:Memory,q:Nat](Data):pass


@dataclass(frozen=True)
class Looked[w:World,m:Memory,q:Nat](Lookup[w,m,q]):
    side:Ptr
    slots_cell:Ptr
    cap_cell:Ptr
    bits:Nat
    home:Nat
    ended:Eq[primary_find(m,At(q,0),side,slots_cell,cap_cell,bits,home),Done(m,w.node_of(At(q,0)))]


def side_read(w:World,m:Memory,q:Nat,b:Nat,o:Nat,slots_cell:Ptr,cap_cell:Ptr,bits:Nat,home:Nat,node:Ptr,
        word:Eq[m.heap(b)(o),Link(node)],same:Eq[node,w.node_of(At(q,0))])->Lookup[w,m,q]:
    return Looked(At(b,o),slots_cell,cap_cell,bits,home,trans(
        primary_side(m,q,b,o,slots_cell,cap_cell,bits,home,node,word),cong(lambda p:Done(m,p),same)))


def no_shard_table(w:World,m:Memory,q:Nat,slots_cell:Ptr,cap_cell:Ptr,bits:Nat,home:Nat,
        word:Eq[cell(m,slots_cell,0),Link(Null())],same:Eq[Null(),w.node_of(At(q,0))])->Lookup[w,m,q]:
    found:Eq[primary_find(m,At(q,0),Null(),slots_cell,cap_cell,bits,home),Done(m,Null())]=rewrite(
        reads_ptr(m,slots_cell,0,Null(),word),Refl())
    return Looked(Null(),slots_cell,cap_cell,bits,home,trans(found,cong(lambda p:Done(m,p),same)))


class HashAlignment[w:World,q:Nat,values:Fn[Nat,Ptr],result:Probe](Data):pass


@dataclass(frozen=True)
class HitAligned[w:World,q:Nat,values:Fn[Nat,Ptr],i:Nat](HashAlignment[w,q,values,Hit(i)]):
    actual:Eq[values(i),w.node_of(At(q,0))]


@dataclass(frozen=True)
class MissAligned[w:World,q:Nat,values:Fn[Nat,Ptr],i:Nat](HashAlignment[w,q,values,Vacancy(i)]):
    actual:Eq[Null(),w.node_of(At(q,0))]


def hash_alignment(w:World,m:Memory,q:Nat,values:Fn[Nat,Ptr],result:Probe,
        same:HashAlignment[w,q,values,result])->Eq[answer(m,result,values),Done(m,w.node_of(At(q,0)))]:
    match result,same:
        case Hit(i),HitAligned(actual):return cong(lambda p:Done(m,p),actual)
        case Vacancy(i),MissAligned(actual):return cong(lambda p:Done(m,p),actual)


def hash_read(w:World,m:Memory,q:Nat,slots:Nat,slots_cell:Ptr,cap_cell:Ptr,bits:Nat,home:Nat,read:Fn[Nat,Nat],values:Fn[Nat,Ptr],
        slot_word:Eq[cell(m,slots_cell,0),Link(At(slots,0))],
        cap_word:Eq[cell(m,cap_cell,0),Count(nonneg(power_two(bits)))],
        keys:Pi[Nat,lambda i:Eq[cell(m,At(slots,0),i*16),Link(key_ptr(read(i)))]],
        payload:Pi[Nat,lambda i:Fn[Eq[read(i)==q,True],Eq[cell(m,At(slots,0),i*16+8),Link(values(i))]]],
        inside:Eq[home<power_two(bits),True],nonfull:Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        no_marker:Pi[Nat,lambda i:Eq[read(i)==1,False]],
        alignment:HashAlignment[w,q,values,managed_probe(roster_from(bits,home,0,power_two(bits)),read,q)])->Lookup[w,m,q]:
    actual=primary_hash(m,q,slots,slots_cell,cap_cell,bits,home,read,values,slot_word,cap_word,keys,payload,inside,nonfull,no_marker)
    return Looked(Null(),slots_cell,cap_cell,bits,home,trans(actual.left,
        hash_alignment(w,m,q,values,managed_probe(roster_from(bits,home,0,power_two(bits)),read,q),alignment)))


def Required(w:World,m:Memory,record:Record)->Type:
    match record:
        case EmptyRecord():return Unit
        case Captured(q,_,_,_,_,_):return Lookup[w,m,q]


def current_of(record:Record)->Ptr:
    match record:
        case EmptyRecord():return Null()
        case Captured(_,_,node,_,_,_):return key_ptr(node)


def index_read(w:World,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,node:Nat,owner:Nat,held:Bool,retire:Bool,
        zero:Bool,f:Flags,read:ReadCase[w,m,desk,start,b,i,Captured(q,saved,node,owner,held,retire),zero,f],
        physical:Lookup[w,m,q])->Eq[
            primary_find(m,At(q,0),physical.side,physical.slots_cell,physical.cap_cell,physical.bits,physical.home),
            Done(m,key_ptr(node))]:
    match read:
        case ReadMissing(_,miss):return trans(physical.ended,cong(lambda p:Done(m,p),miss))
        case ReadChanged(_,found,nonnull,_,_):return rewrite(nonnull,trans(physical.ended,cong(lambda p:Done(m,p),found)))
        case ReadCleared(_,found,nonnull,_):return rewrite(nonnull,trans(physical.ended,cong(lambda p:Done(m,p),found)))
        case ReadWrongOwner(_,found,nonnull,_,_,_):return rewrite(nonnull,trans(physical.ended,cong(lambda p:Done(m,p),found)))
        case ReadNoOwner(_,found,nonnull,_,_,_):return rewrite(nonnull,trans(physical.ended,cong(lambda p:Done(m,p),found)))
        case ReadNoHold(_,found,nonnull,_,_,_,_):return rewrite(nonnull,trans(physical.ended,cong(lambda p:Done(m,p),found)))
        case ReadAccepted(_,found,nonnull,_,_,_,_,_,_,_):return rewrite(nonnull,trans(physical.ended,cong(lambda p:Done(m,p),found)))
