"""Actual selected post-visit list/tuple length store preserves stopped cuts.

The source gate fixes offset 16 and the list/tuple type branch; the
physical old length is a Count. Inline object's word-zero Count proves
separation from the private pending pair and raw FIFO nodes. This
non-debit source operation therefore preserves the already protected
budget, exact header count overlay and queue without a supplied frame.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt
from pcc.proof.memory import Memory,At,Count,Done,put
from pcc.proof.collector_refinement import stores_count,and_false
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueFrame,QueueApart,head
from pcc.proof.gc_deferred_clear_transfer import join_rows
from pcc.proof.gc_stopped_overlay_header_words import physical_count,admitted_header_frame
from pcc.proof.gc_stopped_queue_late_append import StoppedQueue,queue_frame
from pcc.proof.gc_stopped_queue_counted_frame import counted_raw_distinct,queue_apart_count
from pcc.proof.gc_stopped_overlay_source_steps import StoppedCut,AtDebit
from pcc.proof.gc_list_tuple_clear_metadata_source import list_tuple_metadata


def after_metadata(m:Memory,obj:Nat)->Memory:return put(m,At(obj,0),16,Count(nonneg(0)))


def metadata_rows_frame(m:Memory,obj:Nat,rows:List[QueueRow],apart:QueueApart(obj,rows))->QueueFrame(m,after_metadata(m,obj),rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(cell,_),rest):return Both(lambda o:put_away(m,obj,16,Count(nonneg(0)),cell,o,rewrite(apart.left,and_false(o==16))),
            metadata_rows_frame(m,obj,rest,apart.right))


def metadata_queue(p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,obj:Nat,n:Int,header:Eq[m.heap(obj)(0),Count(n)],
        cut:StoppedQueue[p,early,late,m])->StoppedQueue[p,early,late,after_metadata(m,obj)]:
    rows=join_rows(early,late)
    return queue_frame(p,early,late,m,after_metadata(m,obj),cut,metadata_rows_frame(m,obj,rows,queue_apart_count(m,rows,obj,n,header,cut.rows)),
        put_away(m,obj,16,Count(nonneg(0)),p,0,Refl()),put_away(m,obj,16,Count(nonneg(0)),p,8,Refl()))


def actual_list_tuple_metadata_step(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],
        f:Fn[Nat,Nat],m:Memory,obj:Nat,n:Int,old_length:Int,tag:Int,handled:Int,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids],
        header:Eq[m.heap(obj)(0),Count(n)],length:Eq[m.heap(obj)(16),Count(old_length)],
        type_word:Eq[m.heap(obj)(8),Count(tag)],kind:Eq[tag==nonneg(5) or tag==nonneg(7),True],visited:Eq[handled==nonneg(0),False])->And[
            Eq[list_tuple_metadata(m,obj),Done(after_metadata(m,obj),Tt())],StoppedCut[p,early,late,keep,skip,reserved,f,after_metadata(m,obj),kids]]:
    actual=stores_count(m,At(obj,0),16,old_length,nonneg(0),length)
    headers=admitted_header_frame(m,after_metadata(m,obj),keep,f,late,cut.headers,lambda q:lambda live:
        put_away(m,obj,16,Count(nonneg(0)),q,0,Refl()))
    return Both(actual,AtDebit(headers,metadata_queue(p,early,late,m,obj,n,header,cut.queue),cut.paid))
