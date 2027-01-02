"""Derive the physical FIFO frames for actual stopped field writes.

Ordinary/forced/untagged versus tagged routes are explicit. Inline
storage separation follows from Count versus Link. External backing
storage retains its raw allocation separation premise. Once separation
is known, no independently asserted queue word frame or final cut is
needed; normal target debit cannot overwrite a raw record by its Count
header. Empty/tagged and non-owned visits consume no counted debit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,And,Both,Tt,monus
from pcc.proof.memory import Memory,World,Ptr,At,Null,Link,Count,Done,is_null,is_tagged
from pcc.proof.collector_refinement import one_if
from pcc.proof.collector_clear import spends,slot_goes,slot_stays
from pcc.proof.collector_disposal_source import pcc_gc_cycle_clear_slot,pcc_gc_cycle_is_unreachable
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.gc_instance_class_deferred_source import class_then_pay
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,QueueApart
from pcc.proof.gc_deferred_clear_transfer import join_rows,cleared_word
from pcc.proof.gc_stopped_reserved_debit_budget import reserve_next
from pcc.proof.gc_stopped_overlay_header_words import physical_count,debited,clear_header_frame,clear_link_headers,ordinary_clear_source,forced_clear_source,actual_class_normal_source
from pcc.proof.gc_stopped_overlay_source_steps import StoppedCut,AtDebit
from pcc.proof.gc_stopped_queue_counted_frame import queue_after_separated_clear,queue_after_managed_clear,queue_after_count_write


def nonowned_visit(w:World,p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],
        f:Fn[Nat,Nat],m:Memory,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids],place:Ptr,role:Int,
        other:Eq[role==nonneg(1),False])->And[Eq[pcc_gc_cycle_clear_slot(w,m,place,role,Null()),Done(m,Tt())],
            StoppedCut[p,early,late,keep,skip,reserved,f,m,kids]]:
    return Both(slot_stays(w,m,place,role,other),cut)


def plain_visit(w:World,p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],
        f:Fn[Nat,Nat],m:Memory,b:Nat,o:Nat,q:Ptr,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids],
        word:Eq[m.heap(b)(o),Link(q)],plain:Eq[is_null(q) or is_tagged(q),True],pair_away:Eq[p==b,False],
        cell_away:QueueApart(b,join_rows(early,late)))->And[Eq[pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null()),Done(cleared_word(m,b,o),Tt())],
            StoppedCut[p,early,late,keep,skip,reserved,f,cleared_word(m,b,o),kids]]:
    actual=slot_goes(w,m,b,o,nonneg(1),q,cleared_word(m,b,o),Refl(),word,rewrite(plain,Refl()))
    return Both(actual,AtDebit(clear_link_headers(m,keep,f,late,b,o,q,word,cut.headers),
        queue_after_separated_clear(p,early,late,m,b,o,cut.queue,pair_away,cell_away),cut.paid))


def counted_visit(w:World,p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],
        f:Fn[Nat,Nat],m:Memory,b:Nat,o:Nat,v:Nat,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,Cons(v,kids)],
        word:Eq[m.heap(b)(o),Link(At(v,0))],live:Eq[keep(v),True],debit:Eq[skip(v),False],nonterminal:Eq[2<=physical_count(f,late,v),True],
        dead:Bool,tag:Int,query:Eq[pcc_gc_cycle_is_unreachable(w,cleared_word(m,b,o),At(v,0)),Done(cleared_word(m,b,o),one_if(dead))],
        tagword:Eq[cleared_word(m,b,o).heap(v)(8),Count(tag)],bypass:Eq[dead and not deferred_kind(tag),False],pair_away:Eq[p==b,False],
        cell_away:QueueApart(b,join_rows(early,late)))->And[
            Eq[pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null()),Done(debited(cleared_word(m,b,o),f,late,v),Tt())],
            StoppedCut[p,early,late,keep,skip,reserved,spends(skip,f,v),debited(cleared_word(m,b,o),f,late,v),kids]]:
    actual=ordinary_clear_source(w,m,keep,skip,reserved,f,late,b,o,v,kids,cut.paid,debit,cut.headers,word,live,nonterminal,dead,tag,query,tagword,bypass)
    cleared=cleared_word(m,b,o)
    cleared_queue=queue_after_separated_clear(p,early,late,m,b,o,cut.queue,pair_away,cell_away)
    cleared_headers=clear_header_frame(m,keep,f,late,b,o,v,word,cut.headers)
    count=physical_count(f,late,v)
    final_queue=queue_after_count_write(p,early,late,cleared,v,nonneg(count),nonneg(monus(count,1)),cleared_headers(v)(live),cleared_queue)
    return Both(actual.left,AtDebit(actual.right,final_queue,reserve_next(skip,reserved,f,v,kids,cut.paid)))


def forced_visit(w:World,p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],
        f:Fn[Nat,Nat],m:Memory,b:Nat,o:Nat,v:Nat,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,Cons(v,kids)],
        word:Eq[m.heap(b)(o),Link(At(v,0))],skipped:Eq[skip(v),True],dead:Bool,tag:Int,
        query:Eq[pcc_gc_cycle_is_unreachable(w,cleared_word(m,b,o),At(v,0)),Done(cleared_word(m,b,o),one_if(dead))],
        tagword:Eq[cleared_word(m,b,o).heap(v)(8),Count(tag)],bypass:Eq[dead and not deferred_kind(tag),True],pair_away:Eq[p==b,False],
        cell_away:QueueApart(b,join_rows(early,late)))->And[
            Eq[pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null()),Done(cleared_word(m,b,o),Tt())],
            StoppedCut[p,early,late,keep,skip,reserved,spends(skip,f,v),cleared_word(m,b,o),kids]]:
    actual=forced_clear_source(w,m,keep,skip,f,late,b,o,v,cut.headers,word,dead,tag,skipped,query,tagword,bypass)
    return Both(actual.left,AtDebit(actual.right,queue_after_separated_clear(p,early,late,m,b,o,cut.queue,pair_away,cell_away),
        reserve_next(skip,reserved,f,v,kids,cut.paid)))


def counted_class(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],
        f:Fn[Nat,Nat],m:Memory,b:Nat,v:Nat,n:Int,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,Cons(v,kids)],
        source_header:Eq[m.heap(b)(0),Count(n)],word:Eq[m.heap(b)(16),Link(At(v,0))],live:Eq[keep(v),True],debit:Eq[skip(v),False],
        nonterminal:Eq[2<=physical_count(f,late,v),True])->And[
            Eq[class_then_pay(m,b),Done(debited(cleared_word(m,b,16),f,late,v),Tt())],
            StoppedCut[p,early,late,keep,skip,reserved,spends(skip,f,v),debited(cleared_word(m,b,16),f,late,v),kids]]:
    actual=actual_class_normal_source(m,b,keep,skip,reserved,f,late,v,kids,cut.paid,debit,cut.headers,word,live,nonterminal)
    cleared=cleared_word(m,b,16)
    cleared_queue=queue_after_managed_clear(p,early,late,m,b,16,n,source_header,cut.queue)
    cleared_headers=clear_header_frame(m,keep,f,late,b,16,v,word,cut.headers)
    count=physical_count(f,late,v)
    final_queue=queue_after_count_write(p,early,late,cleared,v,nonneg(count),nonneg(monus(count,1)),cleared_headers(v)(live),cleared_queue)
    return Both(actual.left,AtDebit(actual.right,final_queue,reserve_next(skip,reserved,f,v,kids,cut.paid)))


# Independently retain the source's physical visit schedule for the
# subsequent finite history; the actual words and count route remain
# checked by the step theorems above.
from pcc.proof.gc_ready_stopped_visit_inventory import ready_clear_visits,ready_clear_visit_kids,ready_base_visits,ready_base_visit_kids

from pcc.proof.gc_list_tuple_clear_metadata_frame import actual_list_tuple_metadata_step
