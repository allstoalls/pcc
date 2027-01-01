"""Complete source revalidation loop count and actual short-circuit reads."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Type,suc,linear
from pcc.proof.prelude import Eq,And,List,Cons,Nil
from pcc.proof.memory import World
from pcc.proof.collector_batch import length
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_callback_revalidation_observed_run import Run,End,Row,next_registry
from pcc.proof.gc_callback_revalidation_short_circuit import ReadCase


def SourceReads(w:World,h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,count:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end])->Type:
    match records,run:
        case Nil(),End():return Eq[i,count]
        case Cons(record,rest),Row(zero,f,step,tail):
            return And[Eq[i<count,True],And[ReadCase[w,r.memory,desk,start,b,i,record,zero,f],
                SourceReads(w,h,next_registry(r,desk,start,b,i,record,zero,f),desk,start,b,suc(i),count,rest,end,tail)]]



def complete_count(w:World,h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,count:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],reads:SourceReads(w,h,r,desk,start,b,i,count,records,end,run))->Eq[i+length(original_objects(records)),count]:
    match records,run:
        case Nil(),End():return linear(reads)
        case Cons(record,rest),Row(zero,f,step,tail):
            return linear(complete_count(w,h,next_registry(r,desk,start,b,i,record,zero,f),desk,start,b,suc(i),count,rest,end,tail,reads.right.right))
