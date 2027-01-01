"""Derive the actual record-copy run from the selected physical rows.

The selected array's exact node/object words remain valid while records
are written. Fresh record storage is disjoint from all node and array
reads, and future raw record words are preserved. The run and its copied
objects are consequently derived from the same Spread, not a second
independently chosen list.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Type,Data,nonneg,suc,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,Maybe,Nothing,Just,Inl,Inr,trans,sym,subst
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.memory import Memory,At,Null,Link,Count,Raw,Cell,same_ptr
from pcc.proof.collector_refinement import look,differ,and_false,reads_ptr
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_hold import Spread,SpreadEnd,SpreadObject,SpreadBlank,SpreadGone
from pcc.proof.collector_batch import length
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_callback_record_capture import (
    object_ptr,write_object,write_row,CaptureRun,CaptureEnd,CaptureNext,actual_capture,captured_words,Words,
)


class Reads[m:Memory,array:Nat,start:Nat,b:Nat,i:Nat,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class ReadEnd[m:Memory,array:Nat,start:Nat,b:Nat,i:Nat](Reads[m,array,start,b,i,Nil()]):pass


@dataclass(frozen=True)
class ReadNull[m:Memory,array:Nat,start:Nat,b:Nat,i:Nat,rest:List[Maybe[Nat]]](
        Reads[m,array,start,b,i,Cons(Nothing(),rest)]):
    row:Eq[m.heap(array)(start+i*8),Link(Null())]
    more:Reads[m,array,start,b,suc(i),rest]


@dataclass(frozen=True)
class ReadNode[m:Memory,array:Nat,start:Nat,b:Nat,i:Nat,item:Maybe[Nat],rest:List[Maybe[Nat]]](
        Reads[m,array,start,b,i,Cons(item,rest)]):
    node:Nat
    apart:Eq[node==b,False]
    row:Eq[m.heap(array)(start+i*8),Link(At(node,0))]
    owner:Eq[m.heap(node)(0),Link(object_ptr(item))]
    more:Reads[m,array,start,b,suc(i),rest]


def raw_not_node(m:Memory,b:Nat,n:Nat,item:Maybe[Nat],raw:Eq[m.heap(b)(0),Raw()],
        owner:Eq[m.heap(n)(0),Link(object_ptr(item))])->Eq[n==b,False]:
    match look(n==b):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(n,b,yes):
                case Refl():
                    contradiction:Eq[Raw(),Link(object_ptr(item))]=trans(sym(raw),owner)
                    return impossible(contradiction)


def spread_reads(s:Ground,array:Nat,start:Nat,b:Nat,i:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,array,start,i,items],raw:Eq[s.base.heap(b)(0),Raw()])->Reads[s.base,array,start,b,i,items]:
    match items,rows:
        case Nil(),SpreadEnd():return ReadEnd()
        case Cons(Nothing(),rest),SpreadBlank(word,more):
            return ReadNull(word,spread_reads(s,array,start,b,suc(i),rest,more,raw))
        case Cons(Nothing(),rest),SpreadGone(n,word,owner,free,more):
            return ReadNode(n,raw_not_node(s.base,b,n,Nothing(),raw,owner),word,owner,
                spread_reads(s,array,start,b,suc(i),rest,more,raw))
        case Cons(Just(u),rest),SpreadObject(known,word,owner,more):
            n=s.k.node(u)
            return ReadNode(n,raw_not_node(s.base,b,n,Just(u),raw,owner),word,owner,
                spread_reads(s,array,start,b,suc(i),rest,more,raw))


def frame_block(m:Memory,b:Nat,i:Nat,item:Maybe[Nat],a:Nat,o:Nat,apart:Eq[a==b,False])->Eq[
        write_row(m,b,i,item).heap(a)(o),m.heap(a)(o)]:
    first:Eq[same_ptr(At(a,o),At(b,i*16)),False]=rewrite(apart,and_false(o==i*16))
    second:Eq[same_ptr(At(a,o),At(b,i*16+8)),False]=rewrite(apart,and_false(o==i*16+8))
    return trans(put_away(write_object(m,b,i,item),b,i*16+8,Count(nonneg(0)),a,o,second),
        put_away(m,b,i*16,Link(object_ptr(item)),a,o,first))


def framed_reads(m:Memory,array:Nat,start:Nat,b:Nat,i:Nat,items:List[Maybe[Nat]],
        rows:Reads[m,array,start,b,i,items],array_apart:Eq[array==b,False],
        at:Nat,item:Maybe[Nat])->Reads[write_row(m,b,at,item),array,start,b,i,items]:
    match items,rows:
        case Nil(),ReadEnd():return ReadEnd()
        case Cons(Nothing(),rest),ReadNull(row,more):
            return ReadNull(trans(frame_block(m,b,at,item,array,start+i*8,array_apart),row),
                framed_reads(m,array,start,b,suc(i),rest,more,array_apart,at,item))
        case Cons(u,rest),ReadNode(node,apart,row,owner,more):
            return ReadNode(node,apart,trans(frame_block(m,b,at,item,array,start+i*8,array_apart),row),
                trans(frame_block(m,b,at,item,node,0,apart),owner),
                framed_reads(m,array,start,b,suc(i),rest,more,array_apart,at,item))


def Room(m:Memory,b:Nat,i:Nat,count:Nat)->Type:
    return Pi[Nat,lambda j:Fn[Eq[i<=j,True],Fn[Eq[j<count,True],
        And[Eq[m.heap(b)(j*16),Raw()],Eq[m.heap(b)(j*16+8),Raw()]]]]]


def frame_later(m:Memory,b:Nat,i:Nat,item:Maybe[Nat],o:Nat,later:Eq[i*16+8<o,True])->Eq[
        write_row(m,b,i,item).heap(b)(o),m.heap(b)(o)]:
    first:Eq[same_ptr(At(b,o),At(b,i*16)),False]=rewrite(
        differ(o,i*16,lambda same:linear(later,same)),Refl())
    second:Eq[same_ptr(At(b,o),At(b,i*16+8)),False]=rewrite(
        differ(o,i*16+8,lambda same:linear(later,same)),Refl())
    return trans(put_away(write_object(m,b,i,item),b,i*16+8,Count(nonneg(0)),b,o,second),
        put_away(m,b,i*16,Link(object_ptr(item)),b,o,first))


def remaining_room(m:Memory,b:Nat,i:Nat,count:Nat,item:Maybe[Nat],room:Room(m,b,i,count))->Room(write_row(m,b,i,item),b,suc(i),count):
    return lambda j:lambda above:lambda below:Both(
        trans(frame_later(m,b,i,item,j*16,linear(above)),room(j)(linear(above))(below).left),
        trans(frame_later(m,b,i,item,j*16+8,linear(above)),room(j)(linear(above))(below).right))


class Built[m:Memory,array:Nat,start:Nat,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class BuiltRun[m:Memory,array:Nat,start:Nat,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]]](
        Built[m,array,start,b,i,count,items]):
    end:Memory
    run:CaptureRun[m,At(array,start),b,i,count,items,end]


def capture_image(m:Memory,b:Nat,i:Nat,items:List[Maybe[Nat]])->Memory:
    match items:
        case Nil():return m
        case Cons(item,rest):return capture_image(write_row(m,b,i,item),b,suc(i),rest)


def build_run(m:Memory,array:Nat,start:Nat,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]],
        rows:Reads[m,array,start,b,i,items],array_apart:Eq[array==b,False],
        size:Eq[i+length(items),count],room:Room(m,b,i,count))->CaptureRun[
            m,At(array,start),b,i,count,items,capture_image(m,b,i,items)]:
    match items,rows:
        case Nil(),ReadEnd():
            same:Eq[i,count]=linear(size)
            match same:
                case Refl():return CaptureEnd()
        case Cons(Nothing(),rest),ReadNull(row,more):
            here:Eq[i<count,True]=linear(size)
            raw=room(i)(linear())(here)
            nxt=write_row(m,b,i,Nothing())
            following=build_run(nxt,array,start,b,suc(i),count,rest,
                framed_reads(m,array,start,b,suc(i),rest,more,array_apart,i,Nothing()),array_apart,
                linear(size),remaining_room(m,b,i,count,Nothing(),room))
            return CaptureNext(here,Null(),reads_ptr(m,At(array,start),i*8,Null(),row),
                Refl(),raw.left,raw.right,following)
        case Cons(item,rest),ReadNode(node,apart,row,owner,more):
            here:Eq[i<count,True]=linear(size)
            raw=room(i)(linear())(here)
            nxt=write_row(m,b,i,item)
            following=build_run(nxt,array,start,b,suc(i),count,rest,
                framed_reads(m,array,start,b,suc(i),rest,more,array_apart,i,item),array_apart,
                linear(size),remaining_room(m,b,i,count,item,room))
            return CaptureNext(here,At(node,0),reads_ptr(m,At(array,start),i*8,At(node,0),row),
                reads_ptr(m,At(node,0),0,object_ptr(item),owner),raw.left,raw.right,following)


def build_capture(m:Memory,array:Nat,start:Nat,b:Nat,i:Nat,count:Nat,items:List[Maybe[Nat]],
        rows:Reads[m,array,start,b,i,items],array_apart:Eq[array==b,False],
        size:Eq[i+length(items),count],room:Room(m,b,i,count))->Built[m,array,start,b,i,count,items]:
    return BuiltRun(capture_image(m,b,i,items),build_run(m,array,start,b,i,count,items,rows,array_apart,size,room))


def from_selected_rows(s:Ground,array:Nat,start:Nat,b:Nat,items:List[Maybe[Nat]],
        spread:Spread[s,array,start,0,items],raw:Eq[s.base.heap(b)(0),Raw()],
        array_apart:Eq[array==b,False],room:Room(s.base,b,0,length(items)))->Built[
            s.base,array,start,b,0,length(items),items]:
    return build_capture(s.base,array,start,b,0,length(items),items,
        spread_reads(s,array,start,b,0,items,spread,raw),array_apart,linear(),room)
