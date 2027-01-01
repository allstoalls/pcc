"""Compose raw, ordinary and exact-cell cuts in one physical history.

An admitted legacy segment is separated from the known cell allocation
identities at every raw birth or retirement. Cell birth/return explicitly
preserve the raw residents and update the same count/edge observation,
physical memory, cell roster, and source history. This covers completed
ordinary cuts, not private magazine shortcuts or arbitrary GC traces.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data
from pcc.proof.prelude import Eq,And,Both,List,trans,sym,cong,Refl
from pcc.proof.collection import Edge,inside
from pcc.proof.heap_safety import Heap,Allocate,Dispose,perform
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.gc_raw_terminal_heap_agreement import NoOutgoing,no_outgoing_survive
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement,publish_at,retire_at
from pcc.proof.gc_cell_lifecycle_source import Live,query_live
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,Stop
from pcc.proof.gc_source_mutator_history import SourceHistory,NoSteps
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved,Lifecycle,lifecycle_observed,join_sources,join_registries
from pcc.proof.gc_legacy_cell_frame import Separated,legacy_cells
from pcc.proof.gc_cell_registry_history import cell_birth_registry,cell_terminal_registry
from pcc.proof.raw_birth_header_source import birth_header
from pcc.proof.managed_registry_heap import retired_memory


class Mixed[h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable](Data):pass


@dataclass(frozen=True)
class MixedEnd[h:Heap,r:Registry,edges:List[Edge],cells:CellTable](Mixed[h,r,edges,cells,h,r,edges,cells]):pass


@dataclass(frozen=True)
class Legacy[h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable](
        Mixed[h,r,edges,cells,end,final,last,out]):
    middle:Heap
    nxt:Registry
    es:List[Edge]
    part:Lifecycle[h,r,edges,middle,nxt,es]
    apart:Separated(h,r,edges,middle,nxt,es,part,cells)
    rest:Mixed[middle,nxt,es,cells,end,final,last,out]


@dataclass(frozen=True)
class CellBirth[h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable](
        Mixed[h,r,edges,cells,end,final,last,out]):
    size:Nat
    key:Nat
    fresh:Eq[h.live(r.memory.next),False]
    valid:Eq[16<=size,True]
    private:Fn[Eq[cells.known(key),True],Eq[query_live(True,cells.state(key)),False]]
    distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==r.memory.next,False]]]]
    raw_distinct:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[r.block_of(r.read(q))==r.memory.next,False]]]
    rest:Mixed[perform(h,Allocate(r.memory.next)),Image(birth_header(r.memory,size),r.block_of,r.read),edges,
        publish_at(cells,key,r.memory.next),end,final,last,out]


@dataclass(frozen=True)
class CellReturn[h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable](
        Mixed[h,r,edges,cells,end,final,last,out]):
    key:Nat
    known:Eq[cells.known(key),True]
    live:Eq[cells.state(key),Live()]
    zero:Eq[h.counts(cells.block(key)),0]
    unrooted:Eq[h.rooted(cells.block(key)),False]
    none:NoOutgoing(h.edges,cells.block(key))
    distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==cells.block(key),False]]]]
    raw_distinct:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[r.block_of(r.read(q))==cells.block(key),False]]]
    rest:Mixed[perform(h,Dispose(cells.block(key))),Image(retired_memory(r.memory,cells.block(key)),r.block_of,r.read),edges,
        retire_at(cells,key),end,final,last,out]


def mixed_observed(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        prior:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        history:Mixed[h,r,edges,cells,end,final,last,out])->And[
            JointObservation[end,final,last],And[CellAgreement(end,final.memory,out),And[SourceHistory[h,end],RegistryHistory[r,final]]]]:
    match history:
        case MixedEnd():return Both(prior,Both(agreement,Both(NoSteps(),Stop())))
        case Legacy(middle,nxt,es,part,apart,rest):
            actual=lifecycle_observed(h,r,edges,middle,nxt,es,prior,part)
            cell=legacy_cells(h,r,edges,middle,nxt,es,part,prior,cells,agreement,apart)
            after=mixed_observed(middle,nxt,es,cells,end,final,last,out,actual.left,cell,rest)
            return Both(after.left,Both(after.right.left,Both(
                join_sources(h,middle,end,actual.right.left,after.right.right.left),
                join_registries(r,nxt,final,actual.right.right,after.right.right.right))))
        case CellBirth(size,key,fresh,valid,private,distinct,raw_distinct,rest):
            actual=cell_birth_registry(r,h,size,cells,key,agreement,prior.heap.good,prior.heap.words,prior.resident,
                fresh,valid,private,distinct,raw_distinct)
            middle=perform(h,Allocate(r.memory.next))
            nxt=Image(birth_header(r.memory,size),r.block_of,r.read)
            observed:JointObservation[middle,nxt,edges]=JointObserved(Observed(actual.right.right.right.left,
                actual.right.right.right.right.left,prior.heap.graph),actual.right.right.left)
            after=mixed_observed(middle,nxt,edges,publish_at(cells,key,r.memory.next),end,final,last,out,
                observed,actual.right.right.right.right.right,rest)
            return Both(after.left,Both(after.right.left,Both(
                join_sources(h,middle,end,actual.left,after.right.right.left),
                join_registries(r,nxt,final,actual.right.left,after.right.right.right))))
        case CellReturn(key,known,live,zero,unrooted,none,distinct,raw_distinct,rest):
            v=cells.block(key)
            actual=cell_terminal_registry(r,h,cells,key,agreement,prior.heap.good,prior.heap.words,prior.resident,
                known,live,zero,unrooted,none,distinct,raw_distinct)
            middle=perform(h,Dispose(v))
            nxt=Image(retired_memory(r.memory,v),r.block_of,r.read)
            same=no_outgoing_survive(h.edges,v,none)
            graph:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[inside(batch,edges,q),inside(batch,middle.edges,q)]]]=lambda batch:lambda q:trans(
                prior.heap.graph(batch)(q),cong(lambda es:inside(batch,es,q),sym(same)))
            observed:JointObservation[middle,nxt,edges]=JointObserved(Observed(actual.right.right.right.left,
                actual.right.right.right.right.left,graph),actual.right.right.left)
            after=mixed_observed(middle,nxt,edges,retire_at(cells,key),end,final,last,out,
                observed,actual.right.right.right.right.right,rest)
            return Both(after.left,Both(after.right.left,Both(
                join_sources(h,middle,end,actual.left,after.right.right.left),
                join_registries(r,nxt,final,actual.right.left,after.right.right.right))))
