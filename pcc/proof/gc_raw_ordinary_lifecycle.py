"""Shared physical heap/registry history across admitted ordinary and raw cuts.

An ordinary segment changes count/slot words without changing allocation
residency. Raw initialized publication and completed terminal release
change the same registry identity and source heap together. Checked
count writes are separate from subsequent deallocation. Slab occupancy,
callback and borrowed-root transactions require additional cases.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,suc
from pcc.proof.prelude import Eq,Refl,And,Both,List,monus,trans,sym,cong
from pcc.proof.memory import Memory,Count
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.collection import Edge,inside
from pcc.proof.heap_safety import Heap,Acquire,Release,Allocate,Dispose,Root,perform
from pcc.proof.gc_source_mutator_history import (
    SourceHistory,NoSteps,NextStep,CachedBorrowRegistration,CachedBorrowWithdrawal,
    Retain,Drop,effect as source_effect,
)
from pcc.proof.gc_scheduler_alias_history import after_withdrawal
from pcc.proof.gc_registry_source_history import (
    Registry,Image,Residents,RegistryHistory,Stop,Next,HeaderFrame,
    BirthInput,ReleaseInput,initialized_created,released,effect,step_residents,
)
from pcc.proof.gc_ordinary_physical_history import Observation,Observed,PhysicalHistory,observed_history
from pcc.proof.gc_ordinary_registry_frame import history_storage_frame,same_storage_word
from pcc.proof.gc_checked_count_word_agreement import actual_checked_retain,actual_checked_drop
from pcc.proof.checked_count_words_source import checked_retain,checked_drop
from pcc.proof.gc_raw_birth_history import initialized_birth_history
from pcc.proof.gc_raw_terminal_history import terminal_history
from pcc.proof.gc_raw_terminal_heap_agreement import NoOutgoing


def join_sources(a:Heap,b:Heap,c:Heap,first:SourceHistory[a,b],last:SourceHistory[b,c])->SourceHistory[a,c]:
    match first:
        case NoSteps():return last
        case NextStep(event,admitted,rest):
            return NextStep(event,admitted,join_sources(source_effect(a,event),b,c,rest,last))
        case CachedBorrowRegistration(v,roots,own,roster,actual,rest):
            return CachedBorrowRegistration(v,roots,own,roster,actual,
                join_sources(perform(a,Root(v)),b,c,rest,last))
        case CachedBorrowWithdrawal(v,roots,own,roster,actual,rest):
            return CachedBorrowWithdrawal(v,roots,own,roster,actual,
                join_sources(after_withdrawal(a,v,roots,own,roster),b,c,rest,last))


def join_registries(a:Registry,b:Registry,c:Registry,first:RegistryHistory[a,b],last:RegistryHistory[b,c])->RegistryHistory[a,c]:
    match first:
        case Stop():return last
        case Next(action,admitted,rest):
            return Next(action,admitted,join_registries(effect(a,action),b,c,rest,last))


class JointObservation[h:Heap,r:Registry,edges:List[Edge]](Data):pass


@dataclass(frozen=True)
class JointObserved[h:Heap,r:Registry,edges:List[Edge]](JointObservation[h,r,edges]):
    heap:Observation[h,r.memory,edges]
    resident:Residents(r)


class Lifecycle[h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge]](Data):pass


@dataclass(frozen=True)
class LifecycleEnd[h:Heap,r:Registry,edges:List[Edge]](Lifecycle[h,r,edges,h,r,edges]):pass


@dataclass(frozen=True)
class OrdinarySegment[h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge]](
        Lifecycle[h,r,edges,end,final,final_edges]):
    middle:Heap
    memory:Memory
    next_edges:List[Edge]
    part:PhysicalHistory[h,r.memory,edges,middle,memory,next_edges]
    rest:Lifecycle[middle,Image(memory,r.block_of,r.read),next_edges,end,final,final_edges]


@dataclass(frozen=True)
class RawBirthStep[h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge]](
        Lifecycle[h,r,edges,end,final,final_edges]):
    size:Nat
    keys:Fn[Nat,Nat]
    slot:Nat
    key:Nat
    bits:Nat
    home:Fn[Nat,Nat]
    fresh:Eq[h.live(r.memory.next),False]
    valid:Eq[16<=size,True]
    cut:BirthInput[r,keys,size,slot,key,bits,home]
    rest:Lifecycle[perform(h,Allocate(r.memory.next)),initialized_created(r,keys,size,slot,key),edges,end,final,final_edges]


@dataclass(frozen=True)
class RawTerminalStep[h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge]](
        Lifecycle[h,r,edges,end,final,final_edges]):
    v:Nat
    bits:Nat
    origin:Nat
    home:Fn[Nat,Nat]
    live:Eq[h.live(v),True]
    zero:Eq[h.counts(v),0]
    unrooted:Eq[h.rooted(v),False]
    none:NoOutgoing(h.edges,v)
    cut:ReleaseInput[r,v,bits,origin,home]
    rest:Lifecycle[perform(h,Dispose(v)),released(r,v,bits,origin,home),edges,end,final,final_edges]


@dataclass(frozen=True)
class CheckedRetained[h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge]](
        Lifecycle[h,r,edges,end,final,final_edges]):
    v:Nat
    live:Eq[h.live(v),True]
    nonwrap:Eq[h.counts(v)<9223372036854775807,True]
    rest:Lifecycle[perform(h,Acquire(v)),Image(checked_retain(r.memory,v,h.counts(v)),r.block_of,r.read),edges,end,final,final_edges]


@dataclass(frozen=True)
class CheckedDropped[h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge]](
        Lifecycle[h,r,edges,end,final,final_edges]):
    v:Nat
    owned:Eq[1<=h.owners(v),True]
    positive:Eq[1<=h.counts(v),True]
    rest:Lifecycle[perform(h,Release(v)),Image(checked_drop(r.memory,v,h.counts(v)),r.block_of,r.read),edges,end,final,final_edges]


def lifecycle_observed(h:Heap,r:Registry,edges:List[Edge],end:Heap,final:Registry,final_edges:List[Edge],
        prior:JointObservation[h,r,edges],history:Lifecycle[h,r,edges,end,final,final_edges])->And[
            JointObservation[end,final,final_edges],And[SourceHistory[h,end],RegistryHistory[r,final]]]:
    match history:
        case LifecycleEnd():return Both(prior,Both(NoSteps(),Stop()))
        case OrdinarySegment(middle,memory,next_edges,part,rest):
            observed=observed_history(h,r.memory,edges,middle,memory,next_edges,prior.heap,part)
            action=HeaderFrame(memory)
            frame:Pi[Nat,lambda key:Eq[physical_live(memory,r.block_of,key),physical_live(r.memory,r.block_of,key)]]=lambda key:history_storage_frame(h,r.memory,edges,middle,memory,next_edges,prior.heap,part,r.block_of,key)
            nxt=Image(memory,r.block_of,r.read)
            registered:RegistryHistory[r,nxt]=Next(action,frame,Stop())
            after=lifecycle_observed(middle,nxt,next_edges,end,final,final_edges,
                JointObserved(observed.left,step_residents(r,action,frame,prior.resident)),rest)
            return Both(after.left,Both(join_sources(h,middle,end,observed.right,after.right.left),
                join_registries(r,nxt,final,registered,after.right.right)))
        case RawBirthStep(size,keys,slot,key,bits,home,fresh,valid,cut,rest):
            actual=initialized_birth_history(r,h,size,keys,slot,key,bits,home,prior.heap.good,prior.heap.words,prior.resident,fresh,valid,cut)
            middle=perform(h,Allocate(r.memory.next))
            nxt=initialized_created(r,keys,size,slot,key)
            observed:Observation[middle,nxt.memory,edges]=Observed(actual.right.right.right.left,actual.right.right.right.right.left,prior.heap.graph)
            after=lifecycle_observed(middle,nxt,edges,end,final,final_edges,JointObserved(observed,actual.right.right.left),rest)
            return Both(after.left,Both(join_sources(h,middle,end,actual.left,after.right.left),
                join_registries(r,nxt,final,actual.right.left,after.right.right)))
        case RawTerminalStep(v,bits,origin,home,live,zero,unrooted,none,cut,rest):
            actual=terminal_history(r,h,v,bits,origin,home,prior.heap.good,prior.heap.words,prior.resident,live,zero,unrooted,none,cut)
            middle=perform(h,Dispose(v))
            nxt=released(r,v,bits,origin,home)
            same=actual.right.right.right.right.right.right
            graph:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[inside(batch,edges,q),inside(batch,middle.edges,q)]]]=lambda batch:lambda q:trans(prior.heap.graph(batch)(q),cong(lambda es:inside(batch,es,q),sym(same)))
            observed:Observation[middle,nxt.memory,edges]=Observed(actual.right.right.right.right.left,actual.right.right.right.right.right.left,graph)
            after=lifecycle_observed(middle,nxt,edges,end,final,final_edges,
                JointObserved(observed,actual.right.right.right.left),rest)
            return Both(after.left,Both(join_sources(h,middle,end,actual.right.left,after.right.left),
                join_registries(r,nxt,final,actual.right.right.left,after.right.right)))
        case CheckedRetained(v,live,nonwrap,rest):
            memory=checked_retain(r.memory,v,h.counts(v))
            actual=actual_checked_retain(h,r.memory,v,prior.heap.words,prior.heap.good,live,nonwrap)
            action=HeaderFrame(memory)
            frame:Pi[Nat,lambda key:Eq[physical_live(memory,r.block_of,key),physical_live(r.memory,r.block_of,key)]]=lambda key:same_storage_word(r.memory,v,0,Count(nonneg(h.counts(v))),Count(nonneg(suc(h.counts(v)))),
                prior.heap.words(v)(live),Refl(),Refl(),r.block_of,key)
            middle=perform(h,Acquire(v))
            nxt=Image(memory,r.block_of,r.read)
            after=lifecycle_observed(middle,nxt,edges,end,final,final_edges,
                JointObserved(Observed(actual.left,actual.right,prior.heap.graph),step_residents(r,action,frame,prior.resident)),rest)
            return Both(after.left,Both(NextStep(Retain(v),live,after.right.left),Next(action,frame,after.right.right)))
        case CheckedDropped(v,owned,positive,rest):
            memory=checked_drop(r.memory,v,h.counts(v))
            actual=actual_checked_drop(h,r.memory,v,prior.heap.words,prior.heap.good,owned,positive)
            live=prior.heap.good.owned(v)(owned)
            action=HeaderFrame(memory)
            frame:Pi[Nat,lambda key:Eq[physical_live(memory,r.block_of,key),physical_live(r.memory,r.block_of,key)]]=lambda key:same_storage_word(r.memory,v,0,Count(nonneg(h.counts(v))),Count(nonneg(monus(h.counts(v),1))),
                prior.heap.words(v)(live),Refl(),Refl(),r.block_of,key)
            middle=perform(h,Release(v))
            nxt=Image(memory,r.block_of,r.read)
            after=lifecycle_observed(middle,nxt,edges,end,final,final_edges,
                JointObserved(Observed(actual.left,actual.right,prior.heap.graph),step_residents(r,action,frame,prior.resident)),rest)
            return Both(after.left,Both(NextStep(Drop(v),owned,after.right.left),Next(action,frame,after.right.right)))
