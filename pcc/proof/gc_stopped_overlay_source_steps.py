"""Compose each observed stopped source debit into one maintained cut.

The cut carries actual surviving headers, the exact early/late physical
queue, and the Ready-derived protected debit reserve. Each transition
constructs the next cut from actual source observations and its exact
word frames. Nonterminal and deferred actions consume the next actual
logical debit; a forced-free child's skipped debit is indexed by the
same Ready mask. Unrelated raw storage actions need an explicit frame.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,nonneg
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt,Unit,trans,cong,subst
from pcc.proof.memory import Memory,World,At,Null,Link,Count,Done,Out
from pcc.proof.collector_refinement import one_if
from pcc.proof.collector_clear import spends,refs_to
from pcc.proof.collector_disposal_source import pcc_gc_cycle_clear_slot,pcc_gc_cycle_is_unreachable
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.gc_instance_class_deferred_source import class_then_pay,class_then_enqueue
from pcc.proof.gc_instance_class_deferred_route import class_deferred_is_existing_append
from pcc.proof.gc_stopped_reserved_debit_budget import ReservePays,reserve_next,reserved_last_from_word
from pcc.proof.gc_stopped_overlay_header_words import HeaderOverlay,physical_count,debited,ordinary_clear_source,forced_clear_source,actual_class_normal_source,late_empty_clear_headers,late_nonempty_clear_headers,admitted_header_frame
from pcc.proof.gc_stopped_queue_late_append import StoppedQueue,queue_frame,actual_late_empty_append,actual_late_nonempty_append
from pcc.proof.gc_deferred_clear_transfer import join_rows,cleared_word
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,QueueWords,QueueApart,QueueFrame,owner_rows,head
from pcc.proof.gc_deferred_queue_link_tail import Distinct,last_cell,append_row
from pcc.proof.gc_deferred_queue_append_empty import appended_empty
from pcc.proof.gc_deferred_queue_append_nonempty import appended_nonempty,tail_null
from pcc.proof.gc_deferred_clear_branch_source import clear_then_enqueue


class StoppedCut[p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],m:Memory,kids:List[Nat]](Data):pass


@dataclass(frozen=True)
class AtDebit[p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],m:Memory,kids:List[Nat]](
        StoppedCut[p,early,late,keep,skip,reserved,f,m,kids]):
    headers:HeaderOverlay(m,keep,f,late)
    queue:StoppedQueue[p,early,late,m]
    paid:ReservePays(skip,reserved,f,kids)


def framed_step(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],m:Memory,after:Memory,kids:List[Nat],
        cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,kids],action:Fn[Memory,Out[Unit]],observed:Eq[action(m),Done(after,Tt())],
        counts:Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[after.heap(q)(0),m.heap(q)(0)]]],
        rows:QueueFrame(m,after,join_rows(early,late)),first:Eq[after.heap(p)(0),m.heap(p)(0)],last:Eq[after.heap(p)(8),m.heap(p)(8)])->StoppedCut[
            p,early,late,keep,skip,reserved,f,after,kids]:
    return AtDebit(admitted_header_frame(m,after,keep,f,late,cut.headers,counts),
        queue_frame(p,early,late,m,after,cut.queue,rows,first,last),cut.paid)


def clear_nonterminal_step(w:World,p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        m:Memory,b:Nat,o:Nat,v:Nat,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,Cons(v,kids)],
        word:Eq[m.heap(b)(o),Link(At(v,0))],live:Eq[keep(v),True],debit:Eq[skip(v),False],nonterminal:Eq[2<=physical_count(f,late,v),True],
        dead:Bool,tag:Int,query:Eq[pcc_gc_cycle_is_unreachable(w,cleared_word(m,b,o),At(v,0)),Done(cleared_word(m,b,o),one_if(dead))],
        tagword:Eq[cleared_word(m,b,o).heap(v)(8),Count(tag)],bypass:Eq[dead and not deferred_kind(tag),False],
        rows:QueueFrame(m,debited(cleared_word(m,b,o),f,late,v),join_rows(early,late)),
        first:Eq[debited(cleared_word(m,b,o),f,late,v).heap(p)(0),m.heap(p)(0)],last:Eq[debited(cleared_word(m,b,o),f,late,v).heap(p)(8),m.heap(p)(8)])->And[
            Eq[pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null()),Done(debited(cleared_word(m,b,o),f,late,v),Tt())],
            StoppedCut[p,early,late,keep,skip,reserved,spends(skip,f,v),debited(cleared_word(m,b,o),f,late,v),kids]]:
    actual=ordinary_clear_source(w,m,keep,skip,reserved,f,late,b,o,v,kids,cut.paid,debit,cut.headers,word,live,
        nonterminal,dead,tag,query,tagword,bypass)
    after=debited(cleared_word(m,b,o),f,late,v)
    return Both(actual.left,AtDebit(actual.right,queue_frame(p,early,late,m,after,cut.queue,rows,first,last),reserve_next(skip,reserved,f,v,kids,cut.paid)))


def class_nonterminal_step(p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        m:Memory,owner:Nat,v:Nat,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,Cons(v,kids)],
        word:Eq[m.heap(owner)(16),Link(At(v,0))],live:Eq[keep(v),True],debit:Eq[skip(v),False],nonterminal:Eq[2<=physical_count(f,late,v),True],
        rows:QueueFrame(m,debited(cleared_word(m,owner,16),f,late,v),join_rows(early,late)),
        first:Eq[debited(cleared_word(m,owner,16),f,late,v).heap(p)(0),m.heap(p)(0)],last:Eq[debited(cleared_word(m,owner,16),f,late,v).heap(p)(8),m.heap(p)(8)])->And[
            Eq[class_then_pay(m,owner),Done(debited(cleared_word(m,owner,16),f,late,v),Tt())],
            StoppedCut[p,early,late,keep,skip,reserved,spends(skip,f,v),debited(cleared_word(m,owner,16),f,late,v),kids]]:
    actual=actual_class_normal_source(m,owner,keep,skip,reserved,f,late,v,kids,cut.paid,debit,cut.headers,word,live,nonterminal)
    after=debited(cleared_word(m,owner,16),f,late,v)
    return Both(actual.left,AtDebit(actual.right,queue_frame(p,early,late,m,after,cut.queue,rows,first,last),reserve_next(skip,reserved,f,v,kids,cut.paid)))


def skipped_clear_step(w:World,p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        m:Memory,b:Nat,o:Nat,v:Nat,kids:List[Nat],cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,Cons(v,kids)],
        word:Eq[m.heap(b)(o),Link(At(v,0))],skipped:Eq[skip(v),True],dead:Bool,tag:Int,
        query:Eq[pcc_gc_cycle_is_unreachable(w,cleared_word(m,b,o),At(v,0)),Done(cleared_word(m,b,o),one_if(dead))],
        tagword:Eq[cleared_word(m,b,o).heap(v)(8),Count(tag)],bypass:Eq[dead and not deferred_kind(tag),True],
        rows:QueueFrame(m,cleared_word(m,b,o),join_rows(early,late)),
        first:Eq[cleared_word(m,b,o).heap(p)(0),m.heap(p)(0)],last:Eq[cleared_word(m,b,o).heap(p)(8),m.heap(p)(8)])->And[
            Eq[pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null()),Done(cleared_word(m,b,o),Tt())],
            StoppedCut[p,early,late,keep,skip,reserved,spends(skip,f,v),cleared_word(m,b,o),kids]]:
    actual=forced_clear_source(w,m,keep,skip,f,late,b,o,v,cut.headers,word,dead,tag,skipped,query,tagword,bypass)
    after=cleared_word(m,b,o)
    return Both(actual.left,AtDebit(actual.right,queue_frame(p,early,late,m,after,cut.queue,rows,first,last),reserve_next(skip,reserved,f,v,kids,cut.paid)))


def deferred_empty_step(w:World,p:Nat,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        m:Memory,b:Nat,o:Nat,v:Nat,kids:List[Nat],cut:StoppedCut[p,Nil(),Nil(),keep,skip,reserved,f,m,Cons(v,kids)],
        word:Eq[m.heap(b)(o),Link(At(v,0))],live:Eq[keep(v),True],debit:Eq[skip(v),False],last_header:Eq[m.heap(v)(0),Count(nonneg(1))],
        success:Eq[w.room(m.next),True],pair_new:Eq[p==m.next,False],pair_away:Eq[p==b,False],
        fresh:Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[q==m.next,False]]])->And[
            Eq[clear_then_enqueue(w,m,b,o,p),Done(appended_empty(cleared_word(m,b,o),p,v),Tt())],
            And[Eq[reserved(v),0],StoppedCut[p,Nil(),Cons(Row(m.next,v),Nil()),keep,skip,reserved,spends(skip,f,v),
                appended_empty(cleared_word(m,b,o),p,v),kids]]]:
    actual=actual_late_empty_append(w,m,p,b,o,v,cut.queue,word,success,pair_new,pair_away)
    heads=late_empty_clear_headers(m,keep,skip,reserved,f,b,o,p,v,kids,cut.paid,debit,cut.headers,word,fresh,cut.queue.first)
    reserve=reserved_last_from_word(m,skip,reserved,f,Nil(),v,kids,cut.paid,debit,cut.headers(v)(live),last_header)
    return Both(actual.left,Both(reserve.left,AtDebit(heads,actual.right,reserve_next(skip,reserved,f,v,kids,cut.paid))))


def deferred_nonempty_step(w:World,p:Nat,early:List[QueueRow],late:List[QueueRow],keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        m:Memory,b:Nat,o:Nat,v:Nat,c:Nat,u:Nat,rest:List[QueueRow],kids:List[Nat],
        cut:StoppedCut[p,early,late,keep,skip,reserved,f,m,Cons(v,kids)],split:Eq[join_rows(early,late),Cons(Row(c,u),rest)],
        word:Eq[m.heap(b)(o),Link(At(v,0))],live:Eq[keep(v),True],debit:Eq[skip(v),False],last_header:Eq[m.heap(v)(0),Count(nonneg(1))],
        success:Eq[w.room(m.next),True],pair_new:Eq[p==m.next,False],pair_away:Eq[p==b,False],
        distinct:Distinct(Cons(Row(c,u),rest)),fresh_rows:QueueApart(m.next,Cons(Row(c,u),rest)),pair_apart:QueueApart(p,Cons(Row(c,u),rest)),
        slot_apart:QueueApart(b,Cons(Row(c,u),rest)),fresh:Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[q==m.next,False]]])->And[
            Eq[clear_then_enqueue(w,m,b,o,p),Done(appended_nonempty(cleared_word(m,b,o),p,c,rest,v),Tt())],
            And[Eq[reserved(v),0],And[Eq[refs_to(v,owner_rows(late)),0],
                StoppedCut[p,early,append_row(late,m.next,v),keep,skip,reserved,spends(skip,f,v),
                    appended_nonempty(cleared_word(m,b,o),p,c,rest,v),kids]]]]:
    actual=actual_late_nonempty_append(w,m,p,b,o,v,c,u,rest,early,late,cut.queue,split,word,success,pair_new,pair_away,distinct,
        fresh_rows,pair_apart,slot_apart)
    rows=subst(lambda xs:QueueWords[m,xs],split,cut.queue.rows)
    first=trans(cut.queue.first,cong(lambda xs:Link(head(xs)),split))
    end=tail_null(m,c,u,rest,rows)
    heads=late_nonempty_clear_headers(m,keep,skip,reserved,f,late,b,o,p,c,rest,v,kids,cut.paid,debit,cut.headers,word,fresh,first,end)
    reserve=reserved_last_from_word(m,skip,reserved,f,late,v,kids,cut.paid,debit,cut.headers(v)(live),last_header)
    return Both(actual.left,Both(reserve.left,Both(reserve.right.right,AtDebit(heads,actual.right,reserve_next(skip,reserved,f,v,kids,cut.paid)))))
