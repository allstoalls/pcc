"""Source callback record-state stores preserve the same heap observation.

The state word is raw collector metadata; each admitted write is a
Count-to-Count write outside every object header. Its source run
preserves the actual count/edge observation, registry residency and
the complete cell/object liveness relation. Order within the record
state-write projection remains the source order.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Bool,Data,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,trans,sym,cong
from pcc.proof.memory import At,Count,same_ptr
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,Stop
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,join_registries
from pcc.proof.gc_callback_revalidation_observed_frame import metadata_write
from pcc.proof.gc_ordinary_registry_frame import same_storage_word
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.callback_record_state_source import record_state
from pcc.proof.gc_callback_record_identity_words import Change,SetState,after


class StateRun[h:Heap,r:Registry,b:Nat,changes:List[Change]](Data):pass


@dataclass(frozen=True)
class StateEnd[h:Heap,r:Registry,b:Nat](StateRun[h,r,b,Nil()]):pass


@dataclass(frozen=True)
class StateNext[h:Heap,r:Registry,b:Nat,row:Nat,value:Nat,rest:List[Change]](
        StateRun[h,r,b,Cons(SetState(row,value),rest)]):
    old:Nat
    word:Eq[r.memory.heap(b)(row*16+8),Count(nonneg(old))]
    apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(b,row*16+8)),False]]]
    tail:StateRun[h,Image(record_state(r.memory,b,row,value),r.block_of,r.read),b,rest]


def finished(r:Registry,b:Nat,changes:List[Change])->Registry:
    return Image(after(r.memory,b,changes),r.block_of,r.read)


def state_observed(h:Heap,r:Registry,edges:List[Edge],b:Nat,changes:List[Change],
        run:StateRun[h,r,b,changes],prior:JointObservation[h,r,edges])->And[
            JointObservation[h,finished(r,b,changes),edges],RegistryHistory[r,finished(r,b,changes)]]:
    match r,changes,run:
        case Image(m,keys,read),Nil(),StateEnd():return Both(prior,Stop())
        case Image(m,keys,read),Cons(SetState(row,value),rest),StateNext(old,word,apart,tail):
            cut=metadata_write(h,r,edges,b,row*16+8,Count(nonneg(old)),Count(nonneg(value)),word,Refl(),Refl(),apart,prior)
            middle=Image(record_state(m,b,row,value),keys,read)
            nxt=state_observed(h,middle,edges,b,rest,tail,cut.left)
            return Both(nxt.left,join_registries(r,middle,finished(r,b,changes),cut.right,nxt.right))


def state_storage(h:Heap,r:Registry,b:Nat,changes:List[Change],run:StateRun[h,r,b,changes],
        keys:Fn[Nat,Nat],key:Nat)->Eq[physical_live(after(r.memory,b,changes),keys,key),physical_live(r.memory,keys,key)]:
    match changes,run:
        case Nil(),StateEnd():return Refl()
        case Cons(SetState(row,value),rest),StateNext(old,word,apart,tail):
            middle=Image(record_state(r.memory,b,row,value),r.block_of,r.read)
            return trans(state_storage(h,middle,b,rest,tail,keys,key),
                same_storage_word(r.memory,b,row*16+8,Count(nonneg(old)),Count(nonneg(value)),word,Refl(),Refl(),keys,key))


def state_cells(h:Heap,r:Registry,b:Nat,changes:List[Change],run:StateRun[h,r,b,changes],
        cells:CellTable,prior:CellAgreement(h,r.memory,cells))->CellAgreement(h,after(r.memory,b,changes),cells):
    return lambda q:lambda known:Both(prior(q)(known).left,
        trans(state_storage(h,r,b,changes,run,cells.block,q),prior(q)(known).right))


def state_objects(h:Heap,r:Registry,b:Nat,changes:List[Change],run:StateRun[h,r,b,changes],
        objects:Fn[Nat,Bool],prior:ObjectLive(h,r.memory,objects))->ObjectLive(h,after(r.memory,b,changes),objects):
    return lambda q:trans(prior(q),sym(cong(lambda live:objects(q) and live,
        state_storage(h,r,b,changes,run,lambda x:x,q))))
