"""Physical private FIFO rows in the actual deferred-last-drop drain.

The production loop reads following and owner before the synchronous
release, then frees only the raw current record. Its remaining chain
is not a published heap list. The witnesses specify the actual two
words per node; distinct private blocks and per-event callback frames
transport these words through callback and raw record retirement.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data,Pi,Bool,Type,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Unit,Tt,trans
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Done,load_ptr,bind
from pcc.proof.collector_refinement import reads_ptr,step
from pcc.proof.managed_registry_heap import retired_memory


class QueueRow(Data):pass


@dataclass(frozen=True)
class Row(QueueRow):
    cell:Nat
    owner:Nat


def owner_rows(rows:List[QueueRow])->List[Nat]:
    match rows:
        case Nil():return Nil()
        case Cons(Row(_,owner),rest):return Cons(owner,owner_rows(rest))


def head(rows:List[QueueRow])->Ptr:
    match rows:
        case Nil():return Null()
        case Cons(Row(cell,_),_):return At(cell,0)


class QueueWords[m:Memory,rows:List[QueueRow]](Data):pass


@dataclass(frozen=True)
class QueueEnd[m:Memory](QueueWords[m,Nil()]):pass


@dataclass(frozen=True)
class QueueNext[m:Memory,cell:Nat,owner:Nat,rest:List[QueueRow]](QueueWords[m,Cons(Row(cell,owner),rest)]):
    following:Eq[m.heap(cell)(0),Link(head(rest))]
    object_word:Eq[m.heap(cell)(8),Link(At(owner,0))]
    tail:QueueWords[m,rest]


def QueueApart(cell:Nat,rows:List[QueueRow])->Type:
    match rows:
        case Nil():return Unit
        case Cons(Row(other,_),rest):return And[Eq[other==cell,False],QueueApart(cell,rest)]


def QueueFrame(m:Memory,next:Memory,rows:List[QueueRow])->Type:
    match rows:
        case Nil():return Unit
        case Cons(Row(cell,_),rest):return And[Pi[Nat,lambda o:Eq[next.heap(cell)(o),m.heap(cell)(o)]],QueueFrame(m,next,rest)]


def queue_framed(m:Memory,next:Memory,rows:List[QueueRow],queue:QueueWords[m,rows],frame:QueueFrame(m,next,rows))->QueueWords[next,rows]:
    match rows,queue:
        case Nil(),QueueEnd():return QueueEnd()
        case Cons(Row(cell,owner),rest),QueueNext(following,obj,tail):
            return QueueNext(trans(frame.left(0),following),trans(frame.left(8),obj),queue_framed(m,next,rest,tail,frame.right))


def raw_free_frame(m:Memory,cell:Nat,rows:List[QueueRow],apart:QueueApart(cell,rows))->QueueFrame(m,retired_memory(m,cell),rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(other,_),rest):return Both(lambda o:rewrite(apart.left,Refl()),raw_free_frame(m,cell,rest,apart.right))


def after_cell_free(m:Memory,cell:Nat,rows:List[QueueRow],queue:QueueWords[m,rows],apart:QueueApart(cell,rows))->QueueWords[retired_memory(m,cell),rows]:
    return queue_framed(m,retired_memory(m,cell),rows,queue,raw_free_frame(m,cell,rows,apart))


def queue_read(m:Memory,cell:Nat,owner:Nat,rest:List[QueueRow],q:QueueWords[m,Cons(Row(cell,owner),rest)])->Eq[
        bind(load_ptr(m,At(cell,0),0),lambda image:lambda following:bind(load_ptr(image,At(cell,0),8),
            lambda end:lambda obj:Done(end,Both(following,obj)))),Done(m,Both(head(rest),At(owner,0)))]:
    match q:
        case QueueNext(following,obj,_):return step(reads_ptr(m,At(cell,0),0,head(rest),following),step(reads_ptr(m,At(cell,0),8,At(owner,0),obj),Refl()))
