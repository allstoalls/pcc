"""Logical object identity liveness through the shared cell/raw history.

The logical roster grows at each completed birth, including reused cell
addresses with fresh allocation identities. A completed return retires
the allocation's storage but not the old logical identity. Ordinary
segments may not change the known cell identities except through
admitted cell cuts. An exact initial roster and admitted cut coverage
are still required.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn
from pcc.proof.prelude import List,Eq
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Allocate,Dispose,perform,with_one
from pcc.proof.gc_registry_source_history import Registry,Image
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement,publish_at,retire_at
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,lifecycle_observed
from pcc.proof.gc_legacy_cell_frame import legacy_cells
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,MixedEnd,Legacy,CellBirth,CellReturn,mixed_observed
from pcc.proof.gc_raw_live_identity import ObjectLive,birth_live_identity,retirement_live_identity
from pcc.proof.gc_lifecycle_live_identity import roster_after,lifecycle_live
from pcc.proof.raw_birth_header_source import birth_header
from pcc.proof.managed_registry_heap import retired_memory


def mixed_roster(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        history:Mixed[h,r,edges,cells,end,final,last,out],objects:Fn[Nat,Bool])->Fn[Nat,Bool]:
    match history:
        case MixedEnd():return objects
        case Legacy(middle,nxt,es,part,apart,rest):
            return mixed_roster(middle,nxt,es,cells,end,final,last,out,rest,
                roster_after(h,r,edges,middle,nxt,es,part,objects))
        case CellBirth(size,key,fresh,valid,private,distinct,raw_distinct,rest):
            return mixed_roster(perform(h,Allocate(r.memory.next)),Image(birth_header(r.memory,size),r.block_of,r.read),
                edges,publish_at(cells,key,r.memory.next),end,final,last,out,rest,with_one(objects,r.memory.next))
        case CellReturn(key,known,live,zero,unrooted,none,distinct,raw_distinct,rest):
            return mixed_roster(perform(h,Dispose(cells.block(key))),Image(retired_memory(r.memory,cells.block(key)),r.block_of,r.read),
                edges,retire_at(cells,key),end,final,last,out,rest,objects)


def mixed_live(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,end:Heap,final:Registry,last:List[Edge],out:CellTable,
        history:Mixed[h,r,edges,cells,end,final,last,out],initial:JointObservation[h,r,edges],
        agreement:CellAgreement(h,r.memory,cells),objects:Fn[Nat,Bool],prior:ObjectLive(h,r.memory,objects))->ObjectLive(
            end,final.memory,mixed_roster(h,r,edges,cells,end,final,last,out,history,objects)):
    match history:
        case MixedEnd():return prior
        case Legacy(middle,nxt,es,part,apart,rest):
            actual=lifecycle_observed(h,r,edges,middle,nxt,es,initial,part)
            cell=legacy_cells(h,r,edges,middle,nxt,es,part,initial,cells,agreement,apart)
            live=lifecycle_live(h,r,edges,middle,nxt,es,part,objects,initial,prior)
            return mixed_live(middle,nxt,es,cells,end,final,last,out,rest,actual.left,cell,
                roster_after(h,r,edges,middle,nxt,es,part,objects),live)
        case CellBirth(size,key,fresh,valid,private,distinct,raw_distinct,rest):
            middle=perform(h,Allocate(r.memory.next))
            nxt=Image(birth_header(r.memory,size),r.block_of,r.read)
            next_cells=publish_at(cells,key,r.memory.next)
            one:Mixed[h,r,edges,cells,middle,nxt,edges,next_cells]=CellBirth(size,key,fresh,valid,private,distinct,raw_distinct,MixedEnd())
            actual=mixed_observed(h,r,edges,cells,middle,nxt,edges,next_cells,initial,agreement,one)
            return mixed_live(middle,nxt,edges,next_cells,end,final,last,out,rest,actual.left,actual.right.left,
                with_one(objects,r.memory.next),lambda q:birth_live_identity(h,r.memory,size,objects,prior,q))
        case CellReturn(key,known,live,zero,unrooted,none,distinct,raw_distinct,rest):
            v=cells.block(key)
            middle=perform(h,Dispose(v))
            nxt=Image(retired_memory(r.memory,v),r.block_of,r.read)
            next_cells=retire_at(cells,key)
            one:Mixed[h,r,edges,cells,middle,nxt,edges,next_cells]=CellReturn(key,known,live,zero,unrooted,none,distinct,raw_distinct,MixedEnd())
            actual=mixed_observed(h,r,edges,cells,middle,nxt,edges,next_cells,initial,agreement,one)
            return mixed_live(middle,nxt,edges,next_cells,end,final,last,out,rest,actual.left,actual.right.left,
                objects,lambda q:retirement_live_identity(h,r.memory,v,objects,prior,q))
