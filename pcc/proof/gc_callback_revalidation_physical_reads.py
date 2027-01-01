"""Every revalidation row obtains its current node from the physical query.

The exact source read witness now carries the selected side/hash lookup
for each nonempty captured object. The loop count is unchanged. The
logical short-circuit record and the actual primary query result are
derived over the same current memory at every admitted source row.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Type,suc
from pcc.proof.prelude import Eq,And,Both,Unit,Tt,List,Cons,Nil
from pcc.proof.memory import World,At,Done
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_callback_revalidation_observed_run import Run,End,Row,next_registry
from pcc.proof.gc_callback_revalidation_short_circuit import ReadCase
from pcc.proof.gc_callback_revalidation_source_reads import SourceReads
from pcc.proof.gc_callback_revalidation_physical_lookup import Required,index_read
from pcc.proof.primary_index_find_source import primary_find
from pcc.proof.primary_index_find import key_ptr


def PhysicalReads(w:World,h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,count:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end])->Type:
    match records,run:
        case Nil(),End():return Eq[i,count]
        case Cons(record,rest),Row(zero,f,step,tail):
            return And[Eq[i<count,True],And[ReadCase[w,r.memory,desk,start,b,i,record,zero,f],And[
                Required(w,r.memory,record),PhysicalReads(w,h,next_registry(r,desk,start,b,i,record,zero,f),
                    desk,start,b,suc(i),count,rest,end,tail)]]]


def source_reads(w:World,h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,count:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],reads:PhysicalReads(w,h,r,desk,start,b,i,count,records,end,run))->SourceReads(
            w,h,r,desk,start,b,i,count,records,end,run):
    match records,run:
        case Nil(),End():return reads
        case Cons(record,rest),Row(zero,f,step,tail):
            return Both(reads.left,Both(reads.right.left,source_reads(w,h,next_registry(r,desk,start,b,i,record,zero,f),
                desk,start,b,suc(i),count,rest,end,tail,reads.right.right.right)))


def QueryResults(w:World,h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,count:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],reads:PhysicalReads(w,h,r,desk,start,b,i,count,records,end,run))->Type:
    match records,run:
        case Nil(),End():return Unit
        case Cons(record,rest),Row(zero,f,step,tail):
            later=QueryResults(w,h,next_registry(r,desk,start,b,i,record,zero,f),desk,start,b,suc(i),count,rest,end,tail,reads.right.right.right)
            match record:
                case EmptyRecord():return later
                case Captured(q,saved,node,owner,held,retire):
                    physical=reads.right.right.left
                    return And[Eq[primary_find(r.memory,At(q,0),physical.side,physical.slots_cell,physical.cap_cell,physical.bits,physical.home),
                        Done(r.memory,key_ptr(node))],later]


def actual_queries(w:World,h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,count:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],reads:PhysicalReads(w,h,r,desk,start,b,i,count,records,end,run))->QueryResults(
            w,h,r,desk,start,b,i,count,records,end,run,reads):
    match records,run:
        case Nil(),End():return Tt()
        case Cons(record,rest),Row(zero,f,step,tail):
            later=actual_queries(w,h,next_registry(r,desk,start,b,i,record,zero,f),desk,start,b,suc(i),count,rest,end,tail,reads.right.right.right)
            match record:
                case EmptyRecord():return later
                case Captured(q,saved,node,owner,held,retire):
                    return Both(index_read(w,r.memory,desk,start,b,i,q,saved,node,owner,held,retire,zero,f,
                        reads.right.left,reads.right.right.left),later)
