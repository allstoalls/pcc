"""Physical callback-record words are copied from actual candidate reads.

Each successful source copy writes the exact object identity and clears
its state word. Later rows cannot overwrite either word of an earlier
row. A run consumes the same array, private record block and count at
every step. Allocation success, nonwrapping geometry, and successful
source reads of owned object identities are admitted witnesses.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data,nonneg,suc,linear,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,Maybe,Nothing,Just,Tt,trans,cong
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Raw,Count,Cell,Done,cell,put,same_ptr,same_kind,load_ptr,store
from pcc.proof.collector_refinement import branch,differ
from pcc.proof.collector_batch import length
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.callback_record_capture_source import capture_object,capture_row,capture_loop


def object_ptr(item:Maybe[Nat])->Ptr:
    match item:
        case Nothing():return Null()
        case Just(v):return At(v,0)


def write_object(m:Memory,b:Nat,i:Nat,item:Maybe[Nat])->Memory:
    return put(m,At(b,i*16),0,Link(object_ptr(item)))


def write_row(m:Memory,b:Nat,i:Nat,item:Maybe[Nat])->Memory:
    return put(write_object(m,b,i,item),At(b,i*16+8),0,Count(nonneg(0)))


def raw_write(m:Memory,b:Nat,o:Nat,x:Cell,raw:Eq[m.heap(b)(o),Raw()])->Eq[
        store(m,At(b,o),0,x),Done(put(m,At(b,o),0,x),Tt())]:
    return branch(cong(lambda c:same_kind(c,x),raw),Refl())


def other_word(b:Nat,o:Nat,p:Nat,apart:Eq[o==p,False])->Eq[same_ptr(At(b,o),At(b,p)),False]:
    return rewrite(apart,Refl())


def state_after_object(m:Memory,b:Nat,i:Nat,item:Maybe[Nat],raw:Eq[m.heap(b)(i*16+8),Raw()])->Eq[
        write_object(m,b,i,item).heap(b)(i*16+8),Raw()]:
    apart=other_word(b,i*16+8,i*16,differ(i*16+8,i*16,lambda e:linear(e)))
    return trans(put_away(m,b,i*16,Link(object_ptr(item)),b,i*16+8,apart),raw)


def actual_row(m:Memory,array:Ptr,b:Nat,i:Nat,node:Ptr,item:Maybe[Nat],
        row:Eq[load_ptr(m,array,i*8),Done(m,node)],owner:Eq[capture_object(m,node),Done(m,object_ptr(item))],
        raw_object:Eq[m.heap(b)(i*16),Raw()],raw_state:Eq[m.heap(b)(i*16+8),Raw()])->Eq[
            capture_row(m,array,b,i),Done(write_row(m,b,i,item),Tt())]:
    return rewrite(row,rewrite(owner,rewrite(raw_write(m,b,i*16,Link(object_ptr(item)),raw_object),
        rewrite(raw_write(write_object(m,b,i,item),b,i*16+8,Count(nonneg(0)),
            state_after_object(m,b,i,item,raw_state)),Refl()))))


def object_word(m:Memory,b:Nat,i:Nat,item:Maybe[Nat])->Eq[write_row(m,b,i,item).heap(b)(i*16),Link(object_ptr(item))]:
    apart=other_word(b,i*16,i*16+8,differ(i*16,i*16+8,lambda e:linear(e)))
    return trans(put_away(write_object(m,b,i,item),b,i*16+8,Count(nonneg(0)),b,i*16,apart),
        put_here(m,b,i*16,Link(object_ptr(item))))


def state_word(m:Memory,b:Nat,i:Nat,item:Maybe[Nat])->Eq[write_row(m,b,i,item).heap(b)(i*16+8),Count(nonneg(0))]:
    return put_here(write_object(m,b,i,item),b,i*16+8,Count(nonneg(0)))


def earlier_word(m:Memory,b:Nat,i:Nat,item:Maybe[Nat],o:Nat,before:Eq[o<i*16,True])->Eq[
        write_row(m,b,i,item).heap(b)(o),m.heap(b)(o)]:
    first=other_word(b,o,i*16,differ(o,i*16,lambda e:linear(before,e)))
    second=other_word(b,o,i*16+8,differ(o,i*16+8,lambda e:linear(before,e)))
    return trans(put_away(write_object(m,b,i,item),b,i*16+8,Count(nonneg(0)),b,o,second),
        put_away(m,b,i*16,Link(object_ptr(item)),b,o,first))


class CaptureRun[m:Memory,array:Ptr,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]],end:Memory](Data):pass


@dataclass(frozen=True)
class CaptureEnd[m:Memory,array:Ptr,b:Nat,i:Nat](CaptureRun[m,array,b,i,i,Nil(),m]):pass


@dataclass(frozen=True)
class CaptureNext[m:Memory,array:Ptr,b:Nat,i:Nat,count:Nat,item:Maybe[Nat],rest:List[Maybe[Nat]],end:Memory](
        CaptureRun[m,array,b,i,count,Cons(item,rest),end]):
    room:Eq[i<count,True]
    node:Ptr
    row:Eq[load_ptr(m,array,i*8),Done(m,node)]
    owner:Eq[capture_object(m,node),Done(m,object_ptr(item))]
    raw_object:Eq[m.heap(b)(i*16),Raw()]
    raw_state:Eq[m.heap(b)(i*16+8),Raw()]
    tail:CaptureRun[write_row(m,b,i,item),array,b,suc(i),count,rest,end]


def actual_capture(m:Memory,array:Ptr,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]],end:Memory,
        run:CaptureRun[m,array,b,i,count,items,end])->Eq[
            capture_loop(length(items),m,array,b,count,i),Done(end,Tt())]:
    match items,run:
        case Nil(),CaptureEnd():
            no:Eq[i<i,False]=linear()
            return rewrite(no,Refl())
        case Cons(item,rest),CaptureNext(room,node,row,owner,raw_obj,raw_state,tail):
            return rewrite(room,rewrite(actual_row(m,array,b,i,node,item,row,owner,raw_obj,raw_state),
                actual_capture(write_row(m,b,i,item),array,b,suc(i),count,rest,end,tail)))


def frame_earlier(m:Memory,array:Ptr,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]],end:Memory,
        run:CaptureRun[m,array,b,i,count,items,end],o:Nat,before:Eq[o<i*16,True])->Eq[end.heap(b)(o),m.heap(b)(o)]:
    match items,run:
        case Nil(),CaptureEnd():return Refl()
        case Cons(item,rest),CaptureNext(room,node,row,owner,raw_obj,raw_state,tail):
            return trans(frame_earlier(write_row(m,b,i,item),array,b,suc(i),count,rest,end,tail,o,linear(before)),
                earlier_word(m,b,i,item,o,before))


class Words[m:Memory,b:Nat,i:Nat,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class WordsEnd[m:Memory,b:Nat,i:Nat](Words[m,b,i,Nil()]):pass


@dataclass(frozen=True)
class WordsRow[m:Memory,b:Nat,i:Nat,item:Maybe[Nat],rest:List[Maybe[Nat]]](Words[m,b,i,Cons(item,rest)]):
    object_word:Eq[m.heap(b)(i*16),Link(object_ptr(item))]
    state_word:Eq[m.heap(b)(i*16+8),Count(nonneg(0))]
    tail:Words[m,b,suc(i),rest]


def captured_words(m:Memory,array:Ptr,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]],end:Memory,
        run:CaptureRun[m,array,b,i,count,items,end])->Words[end,b,i,items]:
    match items,run:
        case Nil(),CaptureEnd():return WordsEnd()
        case Cons(item,rest),CaptureNext(room,node,row,owner,raw_obj,raw_state,tail):
            after=write_row(m,b,i,item)
            obj=trans(frame_earlier(after,array,b,suc(i),count,rest,end,tail,i*16,linear()),
                object_word(m,b,i,item))
            state=trans(frame_earlier(after,array,b,suc(i),count,rest,end,tail,i*16+8,linear()),
                state_word(m,b,i,item))
            return WordsRow(obj,state,captured_words(after,array,b,suc(i),count,rest,end,tail))
