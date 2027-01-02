"""Actual Ready/StoppedObserved builds the current candidate Read roster.

Original Reads and the base partition use exactly the same source
callback_deal construction. The already accepted initial queue proof
derives the starting clear cut, and the actual clear history derives
the base cut; neither is independently supplied. For each actual
candidate survivor, the ordered clear/base histories construct current
Reads with the exact logical reference list left_with (owned slots
removed only when doomed). Retired candidate rows are not read after
their storage is gone. Physical source frame/admission remains explicit.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,Unit,Inl,Inr,sym,subst,cong
from pcc.proof.memory import Memory,At,Link,Out
from pcc.proof.collection import Member,First,Later,Edge
from pcc.proof.collector_refinement import Reads,look
from pcc.proof.collector_dispose import Deal,Ready,doomed,once_less
from pcc.proof.collector_settle import left_with
from pcc.proof.collector_verdict import graph,from_object,join
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_disposal_callback_geometry import callback_deal
from pcc.proof.gc_disposal_slot_partition import base_words
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,QueueWords,head
from pcc.proof.gc_stopped_queue_late_append import queue_last
from pcc.proof.gc_stopped_reserved_debit_budget import base_kids
from pcc.proof.gc_stopped_overlay_finite_history import Point,AtPoint,history_cut,history_counts
from pcc.proof.gc_rechecked_ready_prefix import ReadySource
from pcc.proof.gc_stopped_overlay_ready_bridge import StoppedObserved,clear_context,base_context,clear_initial,clear_start,enter_base
from pcc.proof.gc_stopped_candidate_current_reads import OwnedAdmission,OtherAdmission,AllAdmission,candidate_refs,actual_candidate_final_reads


class OriginalReads[d:Deal](Data):pass


@dataclass(frozen=True)
class ExactOriginal[d:Deal](OriginalReads[d]):
    reads:Pi[Nat,lambda u:Reads[d.j.s.k,d.m,d.j.s.w.slots_of(At(u,0)),d.refs(u)]]
    bases:Pi[Nat,lambda u:Eq[d.j.bases(u),base_words(d.j.s.k,d.m,d.j.s.w.slots_of(At(u,0)),d.refs(u),reads(u))]]


def callback_original_reads(d:Deal,records:List[Record],whole:List[Edge],reads:Pi[Nat,lambda u:Reads[
        d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]])->OriginalReads[callback_deal(d,records,whole,reads)]:
    return ExactOriginal(reads,lambda u:Refl())


def exact_candidate_refs(d:Deal,original:OriginalReads[d],u:Nat)->Eq[
        candidate_refs(d,d.m,u,original.reads(u)),left_with(lambda v:doomed(d,v),d.j.bases,d.refs,u)]:
    match look(doomed(d,u)):
        case Inl(dying):return rewrite(dying,sym(original.bases(u)))
        case Inr(alive):return rewrite(alive,Refl())


class HistoryReadAdmission[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out],
        actual:StoppedObserved[d,out,p,early,late,m,ready]](Data):pass


@dataclass(frozen=True)
class AdmittedReads[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out],
        actual:StoppedObserved[d,out,p,early,late,m,ready]](HistoryReadAdmission[d,out,p,early,late,m,ready,actual]):
    owned:Pi[Nat,lambda u:Fn[Member[Just(u),d.items],Eq[doomed(d,u),True],OwnedAdmission(clear_context(d,p,early),clear_initial(d),
        AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil()),actual.clear,d.j.s.w.slots_of(At(u,0)))]]
    retained:Pi[Nat,lambda u:Fn[Member[Just(u),d.items],Eq[doomed(d,u),True],OtherAdmission(clear_context(d,p,early),clear_initial(d),
        AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil()),actual.clear,d.j.s.w.slots_of(At(u,0)))]]
    reached:Pi[Nat,lambda u:Fn[Member[Just(u),d.items],Eq[doomed(d,u),False],AllAdmission(clear_context(d,p,early),clear_initial(d),
        AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil()),actual.clear,d.j.s.w.slots_of(At(u,0)))]]
    kept:Pi[Nat,lambda u:Fn[Member[Just(u),d.items],Eq[d.j.freed(u),False],AllAdmission(base_context(d,p,early),
        AtPoint(once_less(d),actual.middle,actual.middle_rows,base_kids(d)),AtPoint(actual.end_f,m,late,Nil()),actual.bases,d.j.s.w.slots_of(At(u,0)))]]


def actual_stopped_candidate_read(d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out],
        actual:StoppedObserved[d,out,p,early,late,m,ready],original:OriginalReads[d],admitted:HistoryReadAdmission[d,out,p,early,late,m,ready,actual],
        first:Eq[d.m.heap(p)(0),Link(head(early))],last:Eq[d.m.heap(p)(8),Link(queue_last(early))],queue:QueueWords[d.m,early],
        u:Nat,member:Member[Just(u),d.items],kept:Eq[d.j.freed(u),False])->Reads[
            d.j.s.k,m,d.j.s.w.slots_of(At(u,0)),left_with(lambda v:doomed(d,v),d.j.bases,d.refs,u)]:
    c=clear_context(d,p,early)
    a=clear_initial(d)
    mid=AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil())
    first_cut=clear_start(d,ready.ready,p,early,first,last,queue)
    after_clear=history_cut(c,a,mid,actual.clear,first_cut)
    count=history_counts(c,a,mid,actual.clear)
    next_cut=enter_base(d,ready.ready,p,early,actual.middle_rows,actual.middle,actual.mid_f,after_clear.right,sym(count))
    final=actual_candidate_final_reads(d,ready.ready,c,a,mid,actual.clear,actual.clear_order,first_cut,u,member,original.reads(u),
        admitted.owned(u)(member),admitted.retained(u)(member),admitted.reached(u)(member),base_context(d,p,early),once_less(d),
        actual.middle_rows,base_kids(d),AtPoint(actual.end_f,m,late,Nil()),actual.bases,next_cut,kept,admitted.kept(u)(member)(kept))
    return subst(lambda xs:Reads[d.j.s.k,m,d.j.s.w.slots_of(At(u,0)),xs],exact_candidate_refs(d,original,u),final)


# This physical roster has precisely the candidate objects that remain;
# it never invents a read of freed memory.
class CandidateReads[d:Deal,m:Memory,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class CandidateEnd[d:Deal,m:Memory](CandidateReads[d,m,Nil()]):pass


@dataclass(frozen=True)
class CandidateBlank[d:Deal,m:Memory,rest:List[Maybe[Nat]]](CandidateReads[d,m,Cons(Nothing(),rest)]):
    tail:CandidateReads[d,m,rest]


@dataclass(frozen=True)
class CandidateRetired[d:Deal,m:Memory,u:Nat,rest:List[Maybe[Nat]]](CandidateReads[d,m,Cons(Just(u),rest)]):
    gone:Eq[d.j.freed(u),True]
    tail:CandidateReads[d,m,rest]


@dataclass(frozen=True)
class CandidateKept[d:Deal,m:Memory,u:Nat,rest:List[Maybe[Nat]]](CandidateReads[d,m,Cons(Just(u),rest)]):
    stays:Eq[d.j.freed(u),False]
    reads:Reads[d.j.s.k,m,d.j.s.w.slots_of(At(u,0)),left_with(lambda v:doomed(d,v),d.j.bases,d.refs,u)]
    tail:CandidateReads[d,m,rest]


def read_candidate_roster(d:Deal,m:Memory,items:List[Maybe[Nat]],gets:Pi[Nat,lambda u:Fn[
        Member[Just(u),items],Eq[d.j.freed(u),False],Reads[d.j.s.k,m,d.j.s.w.slots_of(At(u,0)),left_with(lambda v:doomed(d,v),d.j.bases,d.refs,u)]]])->CandidateReads[d,m,items]:
    match items:
        case Nil():return CandidateEnd()
        case Cons(Nothing(),rest):return CandidateBlank(read_candidate_roster(d,m,rest,lambda u:lambda member:lambda alive_proof:gets(u)(Later(member))(alive_proof)))
        case Cons(Just(u),rest):
            tail=read_candidate_roster(d,m,rest,lambda q:lambda member:lambda alive_proof:gets(q)(Later(member))(alive_proof))
            match look(d.j.freed(u)):
                case Inl(gone):return CandidateRetired(gone,tail)
                case Inr(kept_row):return CandidateKept(kept_row,gets(u)(First())(kept_row),tail)


def actual_stopped_candidate_roster(d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out],
        actual:StoppedObserved[d,out,p,early,late,m,ready],original:OriginalReads[d],admitted:HistoryReadAdmission[d,out,p,early,late,m,ready,actual],
        first:Eq[d.m.heap(p)(0),Link(head(early))],last:Eq[d.m.heap(p)(8),Link(queue_last(early))],queue:QueueWords[d.m,early])->CandidateReads[d,m,d.items]:
    return read_candidate_roster(d,m,d.items,lambda u:lambda member:lambda kept:
        actual_stopped_candidate_read(d,out,p,early,late,m,ready,actual,original,admitted,first,last,queue,u,member,kept))


def current_candidate_edges(d:Deal,m:Memory,items:List[Maybe[Nat]],rows:CandidateReads[d,m,items],outside:List[Edge])->List[Edge]:
    match items,rows:
        case Nil(),CandidateEnd():return outside
        case Cons(Nothing(),rest),CandidateBlank(tail):return current_candidate_edges(d,m,rest,tail,outside)
        case Cons(Just(u),rest),CandidateRetired(_,tail):return current_candidate_edges(d,m,rest,tail,outside)
        case Cons(Just(u),rest),CandidateKept(_,_,tail):
            return join(from_object(u,left_with(lambda v:doomed(d,v),d.j.bases,d.refs,u)),current_candidate_edges(d,m,rest,tail,outside))


def final_refs(d:Deal,u:Nat)->List[Nat]:
    return Nil() if d.j.freed(u) else left_with(lambda v:doomed(d,v),d.j.bases,d.refs,u)


def candidate_edges_exact(d:Deal,m:Memory,items:List[Maybe[Nat]],rows:CandidateReads[d,m,items],outside:List[Edge])->Eq[
        current_candidate_edges(d,m,items,rows,outside),graph(lambda u:final_refs(d,u),items,outside)]:
    match items,rows:
        case Nil(),CandidateEnd():return Refl()
        case Cons(Nothing(),rest),CandidateBlank(tail):return candidate_edges_exact(d,m,rest,tail,outside)
        case Cons(Just(u),rest),CandidateRetired(gone,tail):return rewrite(gone,candidate_edges_exact(d,m,rest,tail,outside))
        case Cons(Just(u),rest),CandidateKept(kept,_,tail):
            return rewrite(kept,cong(lambda edges:join(from_object(u,left_with(lambda v:doomed(d,v),d.j.bases,d.refs,u)),edges),
                candidate_edges_exact(d,m,rest,tail,outside)))
