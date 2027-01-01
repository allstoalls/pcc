"""Derive revalidation input identities from its actual source read run.

Revalidation reads each captured object word, and writes only candidate
array words, state words or an accepted node's flags. The private record
block is disjoint from the array and all accepted nodes. The state
offsets are disjoint from every object offset. Replaying those frames
backwards yields the original objects in the same pre-revalidation
memory, not a separately supplied reread of the saved record array.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Type,Bool,nonneg,suc,rewrite
from pcc.proof.prelude import Eq,Refl,And,Unit,List,Nil,Cons,Maybe,trans,sym
from pcc.proof.memory import Memory,At,Null,Link,Count,Flags,State,Bits,flags_or,same_ptr
from pcc.proof.collector_refinement import and_false
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.root_transfer import put_away
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,callback_object
from pcc.proof.gc_revalidated_batch_once import original_objects
from pcc.proof.callback_revalidation_writes_source import blank
from pcc.proof.gc_callback_record_capture import object_ptr
from pcc.proof.gc_callback_record_identity_words import Objects,ObjectsEnd,ObjectsRow,separate
from pcc.proof.gc_callback_revalidation_observed_run import Step,EmptyStep,RejectedStep,AcceptedStep,Run,End,Row,next_registry


def StepNodeApart(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags,
        step:Step[h,r,desk,start,b,i,row,zero,f])->Type:
    match row,step:
        case EmptyRecord(),EmptyStep(_,_,_,_):return Unit
        case Captured(_,_,_,_,_,_),RejectedStep(_,_,_,_,_,_,_,_,_):return Unit
        case Captured(_,_,current,_,_,_),AcceptedStep(_,_,_,_,_,_,_,_,_,_,_,_,_):return Eq[b==current,False]


def RunNodeApart(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end])->Type:
    match records,run:
        case Nil(),End():return Unit
        case Cons(record,rest),Row(zero,f,step,tail):
            return And[StepNodeApart(h,r,desk,start,b,i,record,zero,f,step),
                RunNodeApart(h,next_registry(r,desk,start,b,i,record,zero,f),desk,start,b,suc(i),rest,end,tail)]


def block_distinct(b:Nat,o:Nat,d:Nat,p:Nat,apart:Eq[b==d,False])->Eq[same_ptr(At(b,o),At(d,p)),False]:
    return rewrite(apart,and_false(o==p))


def step_record_word(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags,
        step:Step[h,r,desk,start,b,i,row,zero,f],j:Nat,array_apart:Eq[b==desk,False],
        node_apart:StepNodeApart(h,r,desk,start,b,i,row,zero,f,step))->Eq[
            next_registry(r,desk,start,b,i,row,zero,f).memory.heap(b)(j*16),r.memory.heap(b)(j*16)]:
    array_frame=put_away(r.memory,desk,start+i*8,Link(Null()),b,j*16,block_distinct(b,j*16,desk,start+i*8,array_apart))
    match row,step:
        case EmptyRecord(),EmptyStep(object_word,old,row_word,apart):
            return array_frame
        case Captured(q,saved,current,owner,held,retire),RejectedStep(object_word,rejected,old,row_word,old_state,state_word,
                distinct,arrays,records):
            away:Eq[same_ptr(At(b,j*16),At(b,i*16+8)),False]=rewrite(separate(j,i),Refl())
            return rewrite(rejected,trans(put_away(blank(r.memory,desk,start,i),b,i*16+8,Count(nonneg(2)),b,j*16,away),array_frame))
        case Captured(q,saved,current,owner,held,retire),AcceptedStep(object_word,accepted,k,indexed,tracked,saved_word,owner_word,
                flag,held_bit,state,state_word,zero_bit,apart):
            match zero:
                case False:return rewrite(accepted,Refl())
                case True:return rewrite(accepted,put_away(r.memory,current,16,State(flags_or(f,Bits(False,False,False,True,False,False,False))),
                    b,j*16,block_distinct(b,j*16,current,16,node_apart)))


def actual_step_object(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,row:Record,zero:Bool,f:Flags,
        step:Step[h,r,desk,start,b,i,row,zero,f])->Eq[r.memory.heap(b)(i*16),Link(object_ptr(callback_object(row)))]:
    match row,step:
        case EmptyRecord(),EmptyStep(word,_,_,_):return word
        case Captured(_,_,_,_,_,_),RejectedStep(word,_,_,_,_,_,_,_,_):return word
        case Captured(_,_,_,_,_,_),AcceptedStep(word,_,_,_,_,_,_,_,_,_,_,_,_):return word


def frame_record_objects(m:Memory,nxt:Memory,b:Nat,i:Nat,items:List[Maybe[Nat]],prior:Objects[m,b,i,items],
        frame:Pi[Nat,lambda j:Eq[nxt.heap(b)(j*16),m.heap(b)(j*16)]])->Objects[nxt,b,i,items]:
    match items,prior:
        case Nil(),ObjectsEnd():return ObjectsEnd()
        case Cons(item,rest),ObjectsRow(word,more):
            return ObjectsRow(trans(frame(i),word),frame_record_objects(m,nxt,b,suc(i),rest,more,frame))


def actual_original_objects(h:Heap,r:Registry,desk:Nat,start:Nat,b:Nat,i:Nat,records:List[Record],end:Registry,
        run:Run[h,r,desk,start,b,i,records,end],array_apart:Eq[b==desk,False],
        nodes:RunNodeApart(h,r,desk,start,b,i,records,end,run))->Objects[r.memory,b,i,original_objects(records)]:
    match records,run:
        case Nil(),End():return ObjectsEnd()
        case Cons(record,rest),Row(zero,f,step,tail):
            middle=next_registry(r,desk,start,b,i,record,zero,f)
            later=actual_original_objects(h,middle,desk,start,b,suc(i),rest,end,tail,array_apart,nodes.right)
            prior=frame_record_objects(middle.memory,r.memory,b,suc(i),original_objects(rest),later,
                lambda j:sym(step_record_word(h,r,desk,start,b,i,record,zero,f,step,j,array_apart,nodes.left)))
            return ObjectsRow(actual_step_object(h,r,desk,start,b,i,record,zero,f,step),prior)
