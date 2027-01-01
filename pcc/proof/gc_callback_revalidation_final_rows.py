"""Derive the disposal array witness from the actual metadata-write run.

Each row establishes its correct final pointer and owner. Later rows
cannot modify those words under explicit per-write address separation.
The same completed registry memory, not a separately supplied disposal
snapshot, therefore contains all revalidated records.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Type,Fn,suc,nonneg,rewrite
from pcc.proof.prelude import Eq,Unit,And,List,Nil,Cons,Refl,trans,sym,cong
from pcc.proof.memory import Memory,Cell,At,Link,Null,Count,Flags,State,Bits,flags_or,same_ptr
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.collector_plan import Job
from pcc.proof.collector_refinement import Layout
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured
from pcc.proof.callback_revalidation_writes_source import blank
from pcc.proof.gc_callback_revalidation_accepted_rows import accepted_words
from pcc.proof.gc_callback_revalidation_observed_run import Step,EmptyStep,RejectedStep,AcceptedStep,Run,End,Row,next_registry
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,RecordsEnd,RecordsEmpty,RecordsDropped,RecordsKept


def StepAvoid(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags,
        step:Step[h,r,desk,start,b,i,row,zero,f],a:Nat,o:Nat)->Type:
    match row,step:
        case EmptyRecord(),EmptyStep(_,_,_,_):
            return Eq[same_ptr(At(a,o),At(desk,start+i*8)),False]
        case Captured(_,_,_,_,_,_),RejectedStep(_,_,_,_,_,_,_,_,_):
            return And[Eq[same_ptr(At(a,o),At(desk,start+i*8)),False],Eq[same_ptr(At(a,o),At(b,i*16+8)),False]]
        case Captured(_,_,node,_,_,_),AcceptedStep(_,_,_,_,_,_,_,_,_,_,_,_,_):
            return Eq[same_ptr(At(a,o),At(node,16)),False]


def RunAvoid(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],a:Nat,o:Nat)->Type:
    match records,run:
        case Nil(),End():return Unit
        case Cons(record,rest),Row(zero,f,step,tail):
            return And[StepAvoid(h,r,desk,start,b,i,record,zero,f,step,a,o),
                RunAvoid(h,next_registry(r,desk,start,b,i,record,zero,f),desk,start,b,suc(i),rest,end,tail,a,o)]


def step_frame(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags,
        step:Step[h,r,desk,start,b,i,row,zero,f],a:Nat,o:Nat,apart:StepAvoid(h,r,desk,start,b,i,row,zero,f,step,a,o))->Eq[
            next_registry(r,desk,start,b,i,row,zero,f).memory.heap(a)(o),r.memory.heap(a)(o)]:
    match row,step:
        case EmptyRecord(),EmptyStep(_,_,_,_):
            return put_away(r.memory,desk,start+i*8,Link(Null()),a,o,apart)
        case Captured(q,saved,current,owner,held,retire),RejectedStep(_,rejected,_,_,_,_,_,_,_):
            return rewrite(rejected,trans(put_away(blank(r.memory,desk,start,i),b,i*16+8,Count(nonneg(2)),a,o,apart.right),
                put_away(r.memory,desk,start+i*8,Link(Null()),a,o,apart.left)))
        case Captured(q,saved,current,owner,held,retire),AcceptedStep(_,accepted,_,_,_,_,_,_,_,_,_,_,_):
            match zero:
                case False:return rewrite(accepted,Refl())
                case True:return rewrite(accepted,put_away(r.memory,current,16,State(flags_or(f,Bits(False,False,False,True,False,False,False))),a,o,apart))


def run_frame(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],a:Nat,o:Nat,apart:RunAvoid(h,r,desk,start,b,i,records,end,run,a,o))->Eq[
            end.memory.heap(a)(o),r.memory.heap(a)(o)]:
    match records,run:
        case Nil(),End():return Refl()
        case Cons(record,rest),Row(zero,f,step,tail):
            return trans(run_frame(h,next_registry(r,desk,start,b,i,record,zero,f),desk,start,b,suc(i),rest,end,tail,a,o,apart.right),
                step_frame(h,r,desk,start,b,i,record,zero,f,step,a,o,apart.left))


def RowGeometry(h:Heap,r:Registry,job:Job,b:Nat,i:Nat,record:Record,rest:List[Record],end:Registry,zero:Bool,f:Flags,
        step:Step[h,r,job.desk,job.start,b,i,record,zero,f],
        tail:Run[h,next_registry(r,job.desk,job.start,b,i,record,zero,f),job.desk,job.start,b,suc(i),rest,end])->Type:
    middle=next_registry(r,job.desk,job.start,b,i,record,zero,f)
    array=RunAvoid(h,middle,job.desk,job.start,b,suc(i),rest,end,tail,job.desk,job.start+i*8)
    match record,step:
        case EmptyRecord(),EmptyStep(_,_,_,_):return array
        case Captured(_,_,_,_,_,_),RejectedStep(_,_,_,_,_,_,_,_,_):
            return And[Eq[same_ptr(At(job.desk,job.start+i*8),At(b,i*16+8)),False],array]
        case Captured(q,saved,current,owner,held,retire),AcceptedStep(_,_,k,_,_,_,_,_,_,_,_,_,_):
            return And[Eq[k,job.s.k],And[Eq[same_ptr(At(job.desk,job.start+i*8),At(current,16)),False],
                And[Eq[same_ptr(At(current,0),At(current,16)),False],
                And[Eq[same_ptr(At(b,i*16),At(current,16)),False],
                    And[array,RunAvoid(h,middle,job.desk,job.start,b,suc(i),rest,end,tail,current,0)]]]]]


def Geometry(h:Heap,r:Registry,job:Job,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,job.desk,job.start,b,i,records,end])->Type:
    match records,run:
        case Nil(),End():return Unit
        case Cons(record,rest),Row(zero,f,step,tail):
            return And[RowGeometry(h,r,job,b,i,record,rest,end,zero,f,step,tail),
                Geometry(h,next_registry(r,job.desk,job.start,b,i,record,zero,f),job,b,suc(i),rest,end,tail)]


def final_words(h:Heap,r:Registry,job:Job,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,job.desk,job.start,b,i,records,end],geometry:Geometry(h,r,job,b,i,records,end,run),
        memory:Eq[end.memory,job.s.base])->RecordsWords[job,i,records]:
    match records,run:
        case Nil(),End():return RecordsEnd()
        case Cons(record,rest),Row(zero,f,step,tail):
            middle=next_registry(r,job.desk,job.start,b,i,record,zero,f)
            after=final_words(h,middle,job,b,suc(i),rest,end,tail,geometry.right,memory)
            head=geometry.left
            array_word:Fn[Memory,Cell]=lambda m:m.heap(job.desk)(job.start+i*8)
            array_start=sym(cong(array_word,memory))
            match record,step:
                case EmptyRecord(),EmptyStep(_,_,_,_):
                    row=trans(array_start,trans(run_frame(h,middle,job.desk,job.start,b,suc(i),rest,end,tail,job.desk,job.start+i*8,head),
                        put_here(r.memory,job.desk,job.start+i*8,Link(Null()))))
                    return RecordsEmpty(row,after)
                case Captured(q,saved,current,owner,held,retire),RejectedStep(_,rejected,_,_,_,_,_,_,_):
                    written=trans(put_away(blank(r.memory,job.desk,job.start,i),b,i*16+8,Count(nonneg(2)),job.desk,job.start+i*8,head.left),
                        put_here(r.memory,job.desk,job.start+i*8,Link(Null())))
                    written_middle:Eq[middle.memory.heap(job.desk)(job.start+i*8),Link(Null())]=rewrite(rejected,written)
                    row=trans(array_start,trans(run_frame(h,middle,job.desk,job.start,b,suc(i),rest,end,tail,job.desk,job.start+i*8,head.right),
                        written_middle))
                    return RecordsDropped(rejected,row,after)
                case Captured(q,saved,current,owner,held,retire),AcceptedStep(object_word,accepted,k,indexed,tracked,saved_word,owner_word,_,_,_,_,_,_):
                    words=accepted_words(r.memory,k,job.desk,job.start,b,i,q,saved,current,owner,held,retire,zero,f,
                        accepted,indexed,saved_word,owner_word,object_word,head.right.left,head.right.right.left,head.right.right.right.left)
                    row=trans(array_start,trans(run_frame(h,middle,job.desk,job.start,b,suc(i),rest,end,tail,job.desk,job.start+i*8,
                        head.right.right.right.right.left),words.left))
                    object_word_at:Fn[Memory,Cell]=lambda m:m.heap(current)(0)
                    owned=trans(sym(cong(object_word_at,memory)),
                        trans(run_frame(h,middle,job.desk,job.start,b,suc(i),rest,end,tail,current,0,head.right.right.right.right.right),words.right.left))
                    node_of:Fn[Layout,Nat]=lambda layout:layout.node(q)
                    aligned=trans(sym(cong(node_of,head.left)),indexed)
                    owner_aligned=trans(cong(lambda n:job.s.base.heap(n)(0),aligned),owned)
                    node_word:Fn[Layout,Cell]=lambda layout:Link(At(layout.node(q),0))
                    row_aligned=trans(row,cong(node_word,head.left))
                    tracking:Fn[Layout,Bool]=lambda layout:layout.tracked(q)
                    known=trans(sym(cong(tracking,head.left)),tracked)
                    return RecordsKept(accepted,known,row_aligned,owner_aligned,after)
