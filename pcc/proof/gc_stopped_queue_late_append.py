"""Exact physical queue pair through stopped append, preserving early rows.

A Ready-time queue already owns the early rows. Each later last debit
appends one actual raw cell, retaining the fixed early prefix and
extending only the late list. Carry head/tail words and QueueWords
together, rather than re-observing an independent queue after an append.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt,trans,sym,cong,subst
from pcc.proof.memory import Memory,World,Ptr,At,Null,Link,Done
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueApart,QueueFrame,head,queue_framed
from pcc.proof.gc_deferred_queue_link_tail import append_row,last_cell,Distinct
from pcc.proof.gc_deferred_clear_transfer import join_rows,append_after_early,cleared_word,empty_clear_enqueue,nonempty_clear_enqueue
from pcc.proof.gc_deferred_queue_append_empty import appended_empty
from pcc.proof.gc_deferred_queue_append_nonempty import appended_nonempty
from pcc.proof.gc_deferred_clear_branch_source import clear_then_enqueue


def queue_last(rows:List[QueueRow])->Ptr:
    match rows:
        case Nil():return Null()
        case Cons(Row(c,_),rest):return At(last_cell(c,rest),0)


class StoppedQueue[p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory](Data):pass


@dataclass(frozen=True)
class QueueAt[p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory](StoppedQueue[p,early,late,m]):
    first:Eq[m.heap(p)(0),Link(head(join_rows(early,late)))]
    last:Eq[m.heap(p)(8),Link(queue_last(join_rows(early,late)))]
    rows:QueueWords[m,join_rows(early,late)]


def join_nil(early:List[QueueRow])->Eq[join_rows(early,Nil()),early]:
    match early:
        case Nil():return Refl()
        case Cons(row,rest):return cong(lambda xs:Cons(row,xs),join_nil(rest))


def initial_queue(p:Nat,early:List[QueueRow],m:Memory,first:Eq[m.heap(p)(0),Link(head(early))],
        last:Eq[m.heap(p)(8),Link(queue_last(early))],rows:QueueWords[m,early])->StoppedQueue[p,early,Nil(),m]:
    same=sym(join_nil(early))
    return QueueAt(trans(first,cong(lambda xs:Link(head(xs)),same)),trans(last,cong(lambda xs:Link(queue_last(xs)),same)),
        subst(lambda xs:QueueWords[m,xs],same,rows))


def queue_frame(p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,after:Memory,
        cut:StoppedQueue[p,early,late,m],frame:QueueFrame(m,after,join_rows(early,late)),
        first:Eq[after.heap(p)(0),m.heap(p)(0)],last:Eq[after.heap(p)(8),m.heap(p)(8)])->StoppedQueue[p,early,late,after]:
    return QueueAt(trans(first,cut.first),trans(last,cut.last),queue_framed(m,after,join_rows(early,late),cut.rows,frame))


def last_appended(c:Nat,rest:List[QueueRow],new:Nat,v:Nat)->Eq[last_cell(c,append_row(rest,new,v)),new]:
    match rest:
        case Nil():return Refl()
        case Cons(Row(d,_),tail):return last_appended(d,tail,new,v)


def actual_late_empty_append(w:World,m:Memory,p:Nat,b:Nat,o:Nat,v:Nat,cut:StoppedQueue[p,Nil(),Nil(),m],
        word:Eq[m.heap(b)(o),Link(At(v,0))],success:Eq[w.room(m.next),True],pair_new:Eq[p==m.next,False],pair_away:Eq[p==b,False])->And[
            Eq[clear_then_enqueue(w,m,b,o,p),Done(appended_empty(cleared_word(m,b,o),p,v),Tt())],
            StoppedQueue[p,Nil(),Cons(Row(m.next,v),Nil()),appended_empty(cleared_word(m,b,o),p,v)]]:
    actual=empty_clear_enqueue(w,m,b,o,p,v,word,success,pair_new,pair_away,cut.first,cut.last)
    return Both(actual.left,QueueAt(actual.right.right.left,actual.right.right.right,actual.right.left))


def actual_late_nonempty_append(w:World,m:Memory,p:Nat,b:Nat,o:Nat,v:Nat,c:Nat,u:Nat,rest:List[QueueRow],
        early:List[QueueRow],late:List[QueueRow],cut:StoppedQueue[p,early,late,m],
        split:Eq[join_rows(early,late),Cons(Row(c,u),rest)],
        word:Eq[m.heap(b)(o),Link(At(v,0))],success:Eq[w.room(m.next),True],pair_new:Eq[p==m.next,False],pair_away:Eq[p==b,False],
        distinct:Distinct(Cons(Row(c,u),rest)),fresh:QueueApart(m.next,Cons(Row(c,u),rest)),
        pair_apart:QueueApart(p,Cons(Row(c,u),rest)),slot_apart:QueueApart(b,Cons(Row(c,u),rest)))->And[
            Eq[clear_then_enqueue(w,m,b,o,p),Done(appended_nonempty(cleared_word(m,b,o),p,c,rest,v),Tt())],
            StoppedQueue[p,early,append_row(late,m.next,v),appended_nonempty(cleared_word(m,b,o),p,c,rest,v)]]:
    first=trans(cut.first,cong(lambda xs:Link(head(xs)),split))
    last=trans(cut.last,cong(lambda xs:Link(queue_last(xs)),split))
    rows=subst(lambda xs:QueueWords[m,xs],split,cut.rows)
    actual=nonempty_clear_enqueue(w,m,b,o,p,v,c,u,rest,word,success,pair_new,pair_away,rows,distinct,fresh,pair_apart,slot_apart,first,last)
    combined=trans(cong(lambda xs:append_row(xs,m.next,v),sym(split)),append_after_early(early,late,m.next,v))
    after=appended_nonempty(cleared_word(m,b,o),p,c,rest,v)
    named=subst(lambda xs:QueueWords[after,xs],combined,actual.right.left)
    new_first=trans(actual.right.right.left,cong(lambda xs:Link(head(xs)),combined))
    tail_word=cong(lambda q:Link(At(q,0)),last_appended(c,rest,m.next,v))
    new_last=trans(actual.right.right.right,trans(sym(tail_word),cong(lambda xs:Link(queue_last(xs)),combined)))
    return Both(actual.left,QueueAt(new_first,new_last,named))
