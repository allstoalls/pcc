"""Actual role-two class release updates the same physical Reads and graph.

The typed instance route's byte-16 class is the first scanned role-two
slot (the accepted Ready ClosingClass contract). It is not an owned
role-one visitor field. The current read and actual source normal debit
or admitted deferred append remove exactly that class occurrence, leaving
all other slot words and incoming edge multiplicities intact.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg,impossible
from pcc.proof.prelude import Eq,Refl,List,Cons,Maybe,Just,And,Both,Unit,Tt,trans,sym,monus
from pcc.proof.memory import Memory,At,Field,Slot,Link,Count,Done
from pcc.proof.collection import Edge,Member
from pcc.proof.collector_refinement import Layout,Reads,Weak,Plain,Strong
from pcc.proof.collector_verdict import join,from_object
from pcc.proof.heap_safety import Heap,Unlink,perform
from pcc.proof.gc_field_reads_publication import Rebound,RebindHere
from pcc.proof.gc_clear_owned_slot_observation import removed_refs,cleared_reads,actual_cleared_graph
from pcc.proof.gc_ordinary_physical_history import EdgeWords
from pcc.proof.gc_stopped_history_retained_word import AtOther,frame_from_actual_reads,header_write_preserves_reads
from pcc.proof.gc_deferred_clear_transfer import cleared_word
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow
from pcc.proof.gc_deferred_queue_append_empty import appended_empty
from pcc.proof.gc_deferred_queue_append_nonempty import appended_nonempty
from pcc.proof.gc_deferred_clear_slot_frame import EmptySlotsApart,NonemptySlotsApart,empty_append_reads,nonempty_append_reads
from pcc.proof.gc_stopped_overlay_header_words import HeaderOverlay,physical_count,clear_header_frame,debited,actual_class_normal_source
from pcc.proof.gc_stopped_reserved_debit_budget import ReservePays
from pcc.proof.gc_ready_instance_base_rows import observed_class_member
from pcc.proof.collector_dispose import Deal,Ready
from pcc.proof.gc_instance_class_deferred_source import class_then_pay


def class_slots(u:Nat,tail:List[Slot])->List[Slot]:return Cons(Field(At(u,16),nonneg(2)),tail)


def class_edit(k:Layout,m:Memory,u:Nat,v:Nat,tail:List[Slot],refs:List[Nat],reads:Reads[k,m,class_slots(u,tail),refs],
        word:Eq[m.heap(u)(16),Link(At(v,0))],other:AtOther(u,16,tail))->Rebound[k,m,u,16,v,v,class_slots(u,tail),refs,refs]:
    match refs,reads:
        case _,Weak(weak,_):return impossible(weak)
        case _,Plain(_,_,_,old,plain,_):
            match trans(sym(old),word):
                case Refl():return impossible(plain)
        case Cons(child,kids),Strong(strong,apart,old,more):
            match trans(sym(old),word):
                case Refl():return RebindHere(strong,apart,word,frame_from_actual_reads(k,m,u,16,tail,kids,more,other))


def class_removed(k:Layout,m:Memory,u:Nat,v:Nat,tail:List[Slot],refs:List[Nat],reads:Reads[k,m,class_slots(u,tail),refs],
        word:Eq[m.heap(u)(16),Link(At(v,0))],other:AtOther(u,16,tail))->List[Nat]:
    return removed_refs(k,m,u,16,v,v,class_slots(u,tail),refs,refs,class_edit(k,m,u,v,tail,refs,reads,word,other))


def class_cleared_reads(k:Layout,m:Memory,u:Nat,v:Nat,tail:List[Slot],refs:List[Nat],reads:Reads[k,m,class_slots(u,tail),refs],
        word:Eq[m.heap(u)(16),Link(At(v,0))],other:AtOther(u,16,tail))->Reads[k,cleared_word(m,u,16),class_slots(u,tail),
            class_removed(k,m,u,v,tail,refs,reads,word,other)]:
    return cleared_reads(k,m,u,16,v,v,class_slots(u,tail),refs,refs,class_edit(k,m,u,v,tail,refs,reads,word,other))


def actual_class_reads_normal(k:Layout,m:Memory,u:Nat,v:Nat,tail:List[Slot],refs:List[Nat],reads:Reads[k,m,class_slots(u,tail),refs],
        word:Eq[m.heap(u)(16),Link(At(v,0))],other:AtOther(u,16,tail),keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        late:List[QueueRow],kids:List[Nat],pays:ReservePays(skip,reserved,f,Cons(v,kids)),debit:Eq[skip(v),False],
        headers:HeaderOverlay(m,keep,f,late),live:Eq[keep(v),True],nonterminal:Eq[2<=physical_count(f,late,v),True])->And[
            Eq[class_then_pay(m,u),Done(debited(cleared_word(m,u,16),f,late,v),Tt())],
            Reads[k,debited(cleared_word(m,u,16),f,late,v),class_slots(u,tail),class_removed(k,m,u,v,tail,refs,reads,word,other)]]:
    cleared=cleared_word(m,u,16)
    count=physical_count(f,late,v)
    remaining=class_removed(k,m,u,v,tail,refs,reads,word,other)
    changed=class_cleared_reads(k,m,u,v,tail,refs,reads,word,other)
    target=clear_header_frame(m,keep,f,late,u,16,v,word,headers)(v)(live)
    actual=actual_class_normal_source(m,u,keep,skip,reserved,f,late,v,kids,pays,debit,headers,word,live,nonterminal)
    return Both(actual.left,header_write_preserves_reads(k,cleared,v,nonneg(count),nonneg(monus(count,1)),class_slots(u,tail),remaining,changed,target))


def class_deferred_empty_reads(k:Layout,m:Memory,u:Nat,v:Nat,p:Nat,tail:List[Slot],refs:List[Nat],reads:Reads[k,m,class_slots(u,tail),refs],
        word:Eq[m.heap(u)(16),Link(At(v,0))],other:AtOther(u,16,tail),raw:EmptySlotsApart(m,p,class_slots(u,tail)))->Reads[
            k,appended_empty(cleared_word(m,u,16),p,v),class_slots(u,tail),class_removed(k,m,u,v,tail,refs,reads,word,other)]:
    return empty_append_reads(k,cleared_word(m,u,16),p,v,class_slots(u,tail),class_removed(k,m,u,v,tail,refs,reads,word,other),
        class_cleared_reads(k,m,u,v,tail,refs,reads,word,other),raw)


def class_deferred_nonempty_reads(k:Layout,m:Memory,u:Nat,v:Nat,p:Nat,c:Nat,rest:List[QueueRow],tail:List[Slot],refs:List[Nat],
        reads:Reads[k,m,class_slots(u,tail),refs],word:Eq[m.heap(u)(16),Link(At(v,0))],other:AtOther(u,16,tail),
        raw:NonemptySlotsApart(m,p,c,rest,class_slots(u,tail)))->Reads[
            k,appended_nonempty(cleared_word(m,u,16),p,c,rest,v),class_slots(u,tail),class_removed(k,m,u,v,tail,refs,reads,word,other)]:
    return nonempty_append_reads(k,cleared_word(m,u,16),p,c,rest,v,class_slots(u,tail),class_removed(k,m,u,v,tail,refs,reads,word,other),
        class_cleared_reads(k,m,u,v,tail,refs,reads,word,other),raw)


def real_ready_class_graph(d:Deal,r:Ready[d],h:Heap,m:Memory,u:Nat,v:Nat,tail:List[Slot],refs:List[Nat],reads:Reads[d.j.s.k,m,class_slots(u,tail),refs],
        word:Eq[m.heap(u)(16),Link(At(v,0))],other:AtOther(u,16,tail),row:Member[Just(u),d.items],gone:Eq[d.j.freed(u),True],
        shape:Eq[d.j.s.w.slots_of(At(u,0)),class_slots(u,tail)],frame:Eq[m.heap(u)(16),d.j.s.base.heap(u)(16)],rest:List[Edge],
        prior:EdgeWords(h,join(from_object(u,refs),rest)))->And[Member[v,d.j.bases(u)],
            EdgeWords(perform(h,Unlink(u,v)),join(from_object(u,class_removed(d.j.s.k,m,u,v,tail,refs,reads,word,other)),rest))]:
    actual=observed_class_member(d,r,m,u,v,tail,row,gone,shape,word,frame)
    return Both(actual.left,actual_cleared_graph(h,d.j.s.k,m,u,16,v,v,class_slots(u,tail),refs,refs,
        class_edit(d.j.s.k,m,u,v,tail,refs,reads,word,other),u,rest,prior))
