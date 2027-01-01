"""Actual metadata revalidation preserves all completed object identities.

Each source row writes only non-Gone metadata cells. The same source
row run therefore frames physical liveness for any object-storage key,
not just a raw pointer-registry resident. This transports the complete
cell/allocated-object observations into the post-revalidation cut.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Bool,nonneg,rewrite,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Both,trans,sym,cong
from pcc.proof.memory import At,Null,Link,Count,Flags,State,Bits,flags_or
from pcc.proof.heap_safety import Heap
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.gc_ordinary_registry_frame import same_storage_word
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured
from pcc.proof.callback_revalidation_writes_source import blank
from pcc.proof.gc_callback_revalidation_observed_run import (
    Step,EmptyStep,RejectedStep,AcceptedStep,Run,End,Row,next_registry,
)


def step_storage(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags,
        step:Step[h,r,desk,start,b,i,row,zero,f],keys:Fn[Nat,Nat],key:Nat)->Eq[
            physical_live(next_registry(r,desk,start,b,i,row,zero,f).memory,keys,key),physical_live(r.memory,keys,key)]:
    match row,step:
        case EmptyRecord(),EmptyStep(object_word,old,row_word,array_apart):
            return same_storage_word(r.memory,desk,start+i*8,Link(old),Link(Null()),row_word,Refl(),Refl(),keys,key)
        case Captured(q,saved,current,owner,held,retire),RejectedStep(object_word,rejected,old,row_word,old_state,state_word,
                distinct,array_apart,record_apart):
            first=same_storage_word(r.memory,desk,start+i*8,Link(old),Link(Null()),row_word,Refl(),Refl(),keys,key)
            middle=blank(r.memory,desk,start,i)
            still=trans(put_away(r.memory,desk,start+i*8,Link(Null()),b,i*16+8,distinct),state_word)
            second=same_storage_word(middle,b,i*16+8,Count(nonneg(old_state)),Count(nonneg(2)),still,Refl(),Refl(),keys,key)
            return rewrite(rejected,trans(second,first))
        case Captured(q,saved,current,owner,held,retire),AcceptedStep(object_word,accepted,k,indexed,tracked,saved_word,owner_word,
                flag,held_bit,state,state_word,zero_bit,node_apart):
            match zero:
                case False:return rewrite(accepted,Refl())
                case True:return rewrite(accepted,same_storage_word(r.memory,current,16,State(f),
                    State(flags_or(f,Bits(False,False,False,True,False,False,False))),flag,Refl(),Refl(),keys,key))


def run_storage(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],keys:Fn[Nat,Nat],key:Nat)->Eq[
            physical_live(end.memory,keys,key),physical_live(r.memory,keys,key)]:
    match records,run:
        case Nil(),End():return Refl()
        case Cons(record,rest),Row(zero,f,step,tail):
            middle=next_registry(r,desk,start,b,i,record,zero,f)
            return trans(run_storage(h,middle,desk,start,b,suc(i),rest,end,tail,keys,key),
                step_storage(h,r,desk,start,b,i,record,zero,f,step,keys,key))


def run_cells(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],cells:CellTable,prior:CellAgreement(h,r.memory,cells))->CellAgreement(
            h,end.memory,cells):
    return lambda q:lambda known:Both(prior(q)(known).left,
        trans(run_storage(h,r,desk,start,b,i,records,end,run,cells.block,q),prior(q)(known).right))


def run_objects(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],objects:Fn[Nat,Bool],prior:ObjectLive(h,r.memory,objects))->ObjectLive(
            h,end.memory,objects):
    return lambda q:trans(prior(q),sym(cong(lambda live:objects(q) and live,
        run_storage(h,r,desk,start,b,i,records,end,run,lambda x:x,q))))
