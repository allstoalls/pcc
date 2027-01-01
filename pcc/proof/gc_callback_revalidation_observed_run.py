"""Replay source revalidation metadata over one maintained heap observation.

Each row supplies its actual source read/branch and raw geometry. The
post-row registry memory is the output of the source projection, not
a new arbitrary heap. The sequence preserves logical ownership, count
word agreement, graph agreement and raw registry residency.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,suc
from pcc.proof.prelude import Eq,And,Both,List,Nil,Cons,Refl
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Count,Flags,State,same_ptr
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_batch import held_flag
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,valid
from pcc.proof.callback_revalidation_writes_source import revalidate_write
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,Stop
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,join_registries
from pcc.proof.gc_callback_revalidation_observed_frame import empty_observed,rejected_observed,accepted_observed


def next_registry(r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags)->Registry:
    return Image(revalidate_write(r.memory,desk,start,b,i,row,zero,f),r.block_of,r.read)


class Step[h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags](Data):pass


@dataclass(frozen=True)
class EmptyStep[h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,zero:Bool,f:Flags](
        Step[h,r,desk,start,b,i,EmptyRecord(),zero,f]):
    object_word:Eq[r.memory.heap(b)(i*16),Link(Null())]
    old:Ptr
    row_word:Eq[r.memory.heap(desk)(start+i*8),Link(old)]
    array_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(desk,start+i*8)),False]]]


@dataclass(frozen=True)
class RejectedStep[h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags](
        Step[h,r,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f]):
    object_word:Eq[r.memory.heap(b)(i*16),Link(At(q,0))]
    rejected:Eq[valid(Captured(q,saved,current,owner,held,retire)),False]
    old:Ptr
    row_word:Eq[r.memory.heap(desk)(start+i*8),Link(old)]
    old_state:Nat
    state_word:Eq[r.memory.heap(b)(i*16+8),Count(nonneg(old_state))]
    distinct:Eq[same_ptr(At(b,i*16+8),At(desk,start+i*8)),False]
    array_apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(desk,start+i*8)),False]]]
    record_apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(b,i*16+8)),False]]]


@dataclass(frozen=True)
class AcceptedStep[h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,zero:Bool,f:Flags](
        Step[h,r,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f]):
    object_word:Eq[r.memory.heap(b)(i*16),Link(At(q,0))]
    accepted:Eq[valid(Captured(q,saved,current,owner,held,retire)),True]
    k:Layout
    indexed:Eq[k.node(q),current]
    tracked:Eq[k.tracked(q),True]
    saved_word:Eq[r.memory.heap(desk)(start+i*8),Link(At(saved,0))]
    owner_word:Eq[r.memory.heap(current)(0),Link(At(owner,0))]
    flag:Eq[r.memory.heap(current)(16),State(f)]
    held_bit:Eq[held_flag(f),held]
    state:Nat
    state_word:Eq[r.memory.heap(b)(i*16+8),Count(nonneg(state))]
    zero_bit:Eq[state==1,zero]
    node_apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(current,16)),False]]]


def observed_step(h:Heap,r:Registry,edges:List[Edge],desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags,
        step:Step[h,r,desk,start,b,i,row,zero,f],prior:JointObservation[h,r,edges])->And[
            JointObservation[h,next_registry(r,desk,start,b,i,row,zero,f),edges],
            RegistryHistory[r,next_registry(r,desk,start,b,i,row,zero,f)]]:
    match row,step:
        case EmptyRecord(),EmptyStep(object_word,old,row_word,array_apart):
            return empty_observed(h,r,edges,desk,start,b,i,old,row_word,array_apart,prior)
        case Captured(q,saved,current,owner,held,retire),RejectedStep(object_word,rejected,old,row_word,old_state,state_word,
                distinct,array_apart,record_apart):
            return rejected_observed(h,r,edges,desk,start,b,i,q,saved,current,owner,held,retire,zero,f,rejected,old,old_state,
                row_word,state_word,distinct,array_apart,record_apart,prior)
        case Captured(q,saved,current,owner,held,retire),AcceptedStep(object_word,accepted,k,indexed,tracked,saved_word,owner_word,
                flag,held_bit,state,state_word,zero_bit,node_apart):
            return accepted_observed(h,r,edges,desk,start,b,i,q,saved,current,owner,held,retire,zero,f,accepted,flag,node_apart,prior)


class Run[h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry](Data):pass


@dataclass(frozen=True)
class End[h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat](Run[h,r,desk,start,b,i,Nil(),r]):pass


@dataclass(frozen=True)
class Row[h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,record:Record,rest:List[Record],end:Registry](
        Run[h,r,desk,start,b,i,Cons(record,rest),end]):
    zero:Bool
    flags:Flags
    step:Step[h,r,desk,start,b,i,record,zero,flags]
    tail:Run[h,next_registry(r,desk,start,b,i,record,zero,flags),desk,start,b,suc(i),rest,end]


def observed_run(h:Heap,r:Registry,edges:List[Edge],desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],prior:JointObservation[h,r,edges])->And[
            JointObservation[h,end,edges],RegistryHistory[r,end]]:
    match records,run:
        case Nil(),End():return Both(prior,Stop())
        case Cons(record,rest),Row(zero,f,step,tail):
            cut=observed_step(h,r,edges,desk,start,b,i,record,zero,f,step,prior)
            middle=next_registry(r,desk,start,b,i,record,zero,f)
            after=observed_run(h,middle,edges,desk,start,b,suc(i),rest,end,tail,cut.left)
            return Both(after.left,join_registries(r,middle,end,cut.right,after.right))
