"""Derive the ordinary stopped queue frame from actual typed words.

For an inline field, the clear-source object can be doomed: its header is still a Count
(zero is allowed), while the pending pair and each FIFO cell have a
Link at word zero. Hence neither a clear of its managed field nor a
count debit can overwrite the private queue. No separate disjointness
or whole-queue frame is needed for these two source writes. For
external field storage, block separation is still the allocator/source
provenance premise; exact word frames are then derived.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt,Inl,Inr,trans,sym,monus
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Count,put
from pcc.proof.collector_refinement import look,and_false
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueEnd,QueueNext,QueueFrame,QueueApart,head,queue_framed
from pcc.proof.gc_deferred_clear_transfer import cleared_word,clear_queue_frame,join_rows
from pcc.proof.gc_stopped_queue_late_append import StoppedQueue,queue_frame


def counted_raw_distinct(m:Memory,raw:Nat,owner:Nat,n:Int,p:Ptr,header:Eq[m.heap(owner)(0),Count(n)],
        raw_word:Eq[m.heap(raw)(0),Link(p)])->Eq[raw==owner,False]:
    match look(raw==owner):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(raw,owner,yes):
                case Refl():
                    clash:Eq[Count(n),Link(p)]=trans(sym(header),raw_word)
                    return impossible(clash)


def queue_apart_count(m:Memory,rows:List[QueueRow],owner:Nat,n:Int,header:Eq[m.heap(owner)(0),Count(n)],
        words:QueueWords[m,rows])->QueueApart(owner,rows):
    match rows,words:
        case Nil(),QueueEnd():return Tt()
        case Cons(Row(cell,_),rest),QueueNext(following,_,tail):
            return Both(counted_raw_distinct(m,cell,owner,n,head(rest),header,following),
                queue_apart_count(m,rest,owner,n,header,tail))


def count_write_frame(m:Memory,rows:List[QueueRow],owner:Nat,after_count:Int,apart:QueueApart(owner,rows))->QueueFrame(
        m,put(m,At(owner,0),0,Count(after_count)),rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(cell,_),rest):
            return Both(lambda j:put_away(m,owner,0,Count(after_count),cell,j,rewrite(apart.left,and_false(j==0))),
                count_write_frame(m,rest,owner,after_count,apart.right))


def queue_after_separated_clear(p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,b:Nat,o:Nat,
        cut:StoppedQueue[p,early,late,m],apart:Eq[p==b,False],slot_apart:QueueApart(b,join_rows(early,late)))->StoppedQueue[
            p,early,late,cleared_word(m,b,o)]:
    rows=join_rows(early,late)
    return queue_frame(p,early,late,m,cleared_word(m,b,o),cut,
        clear_queue_frame(m,b,o,rows,slot_apart),
        put_away(m,b,o,Link(Null()),p,0,rewrite(apart,and_false(0==o))),
        put_away(m,b,o,Link(Null()),p,8,rewrite(apart,and_false(8==o))))


def queue_after_managed_clear(p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,b:Nat,o:Nat,n:Int,
        header:Eq[m.heap(b)(0),Count(n)],cut:StoppedQueue[p,early,late,m])->StoppedQueue[p,early,late,cleared_word(m,b,o)]:
    rows=join_rows(early,late)
    return queue_after_separated_clear(p,early,late,m,b,o,cut,counted_raw_distinct(m,p,b,n,head(rows),header,cut.first),
        queue_apart_count(m,rows,b,n,header,cut.rows))


def queue_after_count_write(p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,v:Nat,n:Int,after_count:Int,
        header:Eq[m.heap(v)(0),Count(n)],cut:StoppedQueue[p,early,late,m])->StoppedQueue[p,early,late,put(m,At(v,0),0,Count(after_count))]:
    rows=join_rows(early,late)
    apart=counted_raw_distinct(m,p,v,n,head(rows),header,cut.first)
    return queue_frame(p,early,late,m,put(m,At(v,0),0,Count(after_count)),cut,
        count_write_frame(m,rows,v,after_count,queue_apart_count(m,rows,v,n,header,cut.rows)),
        put_away(m,v,0,Count(after_count),p,0,rewrite(apart,Refl())),
        put_away(m,v,0,Count(after_count),p,8,Refl()))
