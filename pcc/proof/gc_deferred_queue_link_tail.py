"""Linking a new private FIFO record changes exactly the previous last row.

A nonempty queue's tail is the last physical block in its named chain.
Distinct records (and a fresh new record) ensure earlier row words are
not overwritten. The resulting chain is the original order plus the
new owner, with its own following pointer still NULL.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Type,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Unit,trans
from pcc.proof.memory import Memory,At,Null,Link,put,same_ptr
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.collector_refinement import and_false
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueNext,QueueEnd,QueueApart


def append_row(rows:List[QueueRow],new:Nat,u:Nat)->List[QueueRow]:
    match rows:
        case Nil():return Cons(Row(new,u),Nil())
        case Cons(row,rest):return Cons(row,append_row(rest,new,u))


def last_cell(cell:Nat,rest:List[QueueRow])->Nat:
    match rest:
        case Nil():return cell
        case Cons(Row(next,_),tail):return last_cell(next,tail)


def Distinct(rows:List[QueueRow])->Type:
    match rows:
        case Nil():return Unit
        case Cons(Row(cell,_),rest):return And[QueueApart(cell,rest),Distinct(rest)]


def last_apart(other:Nat,cell:Nat,u:Nat,rest:List[QueueRow],apart:QueueApart(other,Cons(Row(cell,u),rest)))->Eq[last_cell(cell,rest)==other,False]:
    match rest:
        case Nil():return apart.left
        case Cons(Row(next,owner),tail):return last_apart(other,next,owner,tail,apart.right)


def linked(m:Memory,cell:Nat,rest:List[QueueRow],new:Nat)->Memory:
    return put(m,At(last_cell(cell,rest),0),0,Link(At(new,0)))


def link_queue(m:Memory,cell:Nat,u:Nat,rest:List[QueueRow],new:Nat,owner:Nat,
        old:QueueWords[m,Cons(Row(cell,u),rest)],fresh:QueueApart(new,Cons(Row(cell,u),rest)),distinct:Distinct(Cons(Row(cell,u),rest)),
        new_next:Eq[m.heap(new)(0),Link(Null())],new_owner:Eq[m.heap(new)(8),Link(At(owner,0))])->QueueWords[
        linked(m,cell,rest,new),append_row(Cons(Row(cell,u),rest),new,owner)]:
    match rest,old:
        case Nil(),QueueNext(_,word,QueueEnd()):
            away=flipped_false(cell,new,fresh.left)
            next=put_here(m,cell,0,Link(At(new,0)))
            obj=trans(put_away(m,cell,0,Link(At(new,0)),cell,8,Refl()),word)
            separate:Eq[same_ptr(At(new,0),At(cell,0)),False]=rewrite(away,Refl())
            tail:QueueWords[linked(m,cell,Nil(),new),Cons(Row(new,owner),Nil())]=QueueNext(trans(put_away(m,cell,0,Link(At(new,0)),new,0,separate),new_next),
                trans(put_away(m,cell,0,Link(At(new,0)),new,8,Refl()),new_owner),QueueEnd())
            return QueueNext(next,obj,tail)
        case Cons(Row(next,v),tail),QueueNext(word,obj,more):
            away=flipped_false(last_cell(next,tail),cell,last_apart(cell,next,v,tail,distinct.left))
            updated=link_queue(m,next,v,tail,new,owner,more,fresh.right,distinct.right,new_next,new_owner)
            return QueueNext(trans(put_away(m,last_cell(next,tail),0,Link(At(new,0)),cell,0,rewrite(away,Refl())),word),
                trans(put_away(m,last_cell(next,tail),0,Link(At(new,0)),cell,8,Refl()),obj),updated)
