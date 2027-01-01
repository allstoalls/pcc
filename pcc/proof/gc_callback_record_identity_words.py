"""Captured object identities outlive source state-word modifications.

A record's pointer and state are distinct words in every row and across
all rows. The captured object list is derived from the actual record
words; two equal-length descriptions of those same words must have
the same original object identities. The source's zero/dropped state
changes preserve that equality.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Data,nonneg,suc,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,Inl,Inr,trans,sym,cong
from pcc.proof.memory import Memory,Cell,At,Link,Count,same_ptr
from pcc.proof.collector_refinement import look,differ
from pcc.proof.collector_batch import length
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_callback_record_capture import object_ptr,Words,WordsEnd,WordsRow
from pcc.proof.callback_record_state_source import record_state


class Objects[m:Memory,b:Nat,i:Nat,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class ObjectsEnd[m:Memory,b:Nat,i:Nat](Objects[m,b,i,Nil()]):pass


@dataclass(frozen=True)
class ObjectsRow[m:Memory,b:Nat,i:Nat,item:Maybe[Nat],rest:List[Maybe[Nat]]](
        Objects[m,b,i,Cons(item,rest)]):
    object_word:Eq[m.heap(b)(i*16),Link(object_ptr(item))]
    tail:Objects[m,b,suc(i),rest]


def capture_objects(m:Memory,b:Nat,i:Nat,items:List[Maybe[Nat]],words:Words[m,b,i,items])->Objects[m,b,i,items]:
    match items,words:
        case Nil(),WordsEnd():return ObjectsEnd()
        case Cons(item,rest),WordsRow(obj,state,more):return ObjectsRow(obj,capture_objects(m,b,suc(i),rest,more))


def frame_objects(m:Memory,nxt:Memory,b:Nat,i:Nat,items:List[Maybe[Nat]],prior:Objects[m,b,i,items],
        frame:Pi[Nat,lambda o:Eq[nxt.heap(b)(o),m.heap(b)(o)]])->Objects[nxt,b,i,items]:
    match items,prior:
        case Nil(),ObjectsEnd():return ObjectsEnd()
        case Cons(item,rest),ObjectsRow(word,more):
            return ObjectsRow(trans(frame(i*16),word),frame_objects(m,nxt,b,suc(i),rest,more,frame))


def separate(i:Nat,j:Nat)->Eq[i*16==j*16+8,False]:
    match look(i<=j):
        case Inl(yes):return differ(i*16,j*16+8,lambda equal:linear(yes,equal))
        case Inr(no):return differ(i*16,j*16+8,lambda equal:linear(no,equal))


def state_preserves(m:Memory,b:Nat,i:Nat,items:List[Maybe[Nat]],prior:Objects[m,b,i,items],
        j:Nat,value:Nat)->Objects[record_state(m,b,j,value),b,i,items]:
    match items,prior:
        case Nil(),ObjectsEnd():return ObjectsEnd()
        case Cons(item,rest),ObjectsRow(word,more):
            apart:Eq[same_ptr(At(b,i*16),At(b,j*16+8)),False]=rewrite(separate(i,j),Refl())
            return ObjectsRow(trans(put_away(m,b,j*16+8,Count(nonneg(value)),b,i*16,apart),word),
                state_preserves(m,b,suc(i),rest,more,j,value))


class Change(Data):pass


@dataclass(frozen=True)
class SetState(Change):
    row:Nat
    value:Nat


def after(m:Memory,b:Nat,changes:List[Change])->Memory:
    match changes:
        case Nil():return m
        case Cons(SetState(row,value),rest):return after(record_state(m,b,row,value),b,rest)


def state_history(m:Memory,b:Nat,i:Nat,items:List[Maybe[Nat]],prior:Objects[m,b,i,items],
        changes:List[Change])->Objects[after(m,b,changes),b,i,items]:
    match changes:
        case Nil():return prior
        case Cons(SetState(row,value),rest):
            return state_history(record_state(m,b,row,value),b,i,items,state_preserves(m,b,i,items,prior,row,value),rest)


def decode(word:Cell)->Maybe[Nat]:
    match word:
        case Link(At(v,0)):return Just(v)
        case _:return Nothing()


def decoded(item:Maybe[Nat])->Eq[decode(Link(object_ptr(item))),item]:
    match item:
        case Nothing():return Refl()
        case Just(_):return Refl()


def same_objects(m:Memory,b:Nat,i:Nat,first:List[Maybe[Nat]],second:List[Maybe[Nat]],
        a:Objects[m,b,i,first],other:Objects[m,b,i,second],size:Eq[length(first),length(second)])->Eq[first,second]:
    match first,second,a,other:
        case Nil(),Nil(),ObjectsEnd(),ObjectsEnd():return Refl()
        case Nil(),Cons(_,rest),ObjectsEnd(),ObjectsRow(_,more):return impossible(size)
        case Cons(_,rest),Nil(),ObjectsRow(_,more),ObjectsEnd():return impossible(size)
        case Cons(u,us),Cons(v,vs),ObjectsRow(left,ls),ObjectsRow(right,rs):
            equal=trans(sym(decoded(u)),trans(cong(decode,trans(sym(left),right)),decoded(v)))
            return trans(cong(lambda x:Cons(x,us),equal),
                cong(lambda xs:Cons(v,xs),same_objects(m,b,suc(i),us,vs,ls,rs,linear(size))))
