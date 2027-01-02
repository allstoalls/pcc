"""Exact candidate retirement and physically transported exterior graph.

The graph left by the ideal Ready collector is a per-candidate retained
Read list with freed sources omitted. Ready proves that no exterior
edge comes from a freed candidate. The actual candidate roster and
exterior physical Reads therefore construct the exact graph observation
of tail_heap, not an independent post-collector graph. The finite
complete source object roster and physical frame admission are explicit.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,Type,suc,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,Unit,Inl,Inr,trans,sym,cong
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.memory import Memory,At,Link,Out
from pcc.proof.collection import Edge,Ref,inside
from pcc.proof.heap_safety import surviving
from pcc.proof.collector_refinement import Reads,look
from pcc.proof.collector_dispose import Deal,Ready,doomed,chosen,once_less
from pcc.proof.collector_settle import left_with,inside_fewer
from pcc.proof.collector_verdict import listed,graph,join,from_object
from pcc.proof.gc_ordinary_physical_history import EdgeWords
from pcc.proof.gc_ready_initial_fifo import tail_heap
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,QueueWords,head
from pcc.proof.gc_stopped_queue_late_append import queue_last
from pcc.proof.gc_stopped_overlay_finite_history import Context,Point,AtPoint,History,Cut,history_cut,history_counts
from pcc.proof.gc_stopped_history_retained_word import history_preserves_reads
from pcc.proof.gc_stopped_candidate_current_reads import AllAdmission
from pcc.proof.gc_stopped_actual_candidate_roster import (CandidateReads,current_candidate_edges,candidate_edges_exact,final_refs,OriginalReads,
    HistoryReadAdmission,actual_stopped_candidate_roster)
from pcc.proof.gc_rechecked_ready_prefix import ReadySource
from pcc.proof.gc_stopped_overlay_ready_bridge import StoppedObserved,clear_context,base_context,clear_initial,clear_start,enter_base
from pcc.proof.gc_stopped_reserved_debit_budget import base_kids


def surviving_join(dead:Fn[Nat,Bool],a:List[Edge],b:List[Edge])->Eq[
        surviving(dead,join(a,b)),join(surviving(dead,a),surviving(dead,b))]:
    match a:
        case Nil():return Refl()
        case Cons(Ref(u,v),rest):
            match look(dead(u)):
                case Inl(gone):return rewrite(gone,surviving_join(dead,rest,b))
                case Inr(kept):return rewrite(kept,cong(lambda xs:Cons(Ref(u,v),xs),surviving_join(dead,rest,b)))


def surviving_object(dead:Fn[Nat,Bool],u:Nat,refs:List[Nat])->Eq[
        surviving(dead,from_object(u,refs)),from_object(u,Nil[Nat]() if dead(u) else refs)]:
    match refs:
        case Nil():
            match look(dead(u)):
                case Inl(gone):return rewrite(gone,Refl())
                case Inr(kept):return rewrite(kept,Refl())
        case Cons(v,rest):
            match look(dead(u)):
                case Inl(gone):
                    dropped:Eq[from_object(u,Nil[Nat]() if dead(u) else rest),Nil[Edge]()]=rewrite(gone,Refl())
                    return rewrite(gone,trans(surviving_object(dead,u,rest),dropped))
                case Inr(kept):
                    saved:Eq[from_object(u,Nil[Nat]() if dead(u) else rest),from_object(u,rest)]=rewrite(kept,Refl())
                    return rewrite(kept,cong(lambda xs:Cons(Ref(u,v),xs),trans(surviving_object(dead,u,rest),saved)))


def surviving_graph(dead:Fn[Nat,Bool],refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],others:List[Edge])->Eq[
        surviving(dead,graph(refs,items,others)),graph(lambda u:Nil[Nat]() if dead(u) else refs(u),items,surviving(dead,others))]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return surviving_graph(dead,refs,rest,others)
        case Cons(Just(u),rest):
            a=from_object(u,refs(u))
            b=graph(refs,rest,others)
            return trans(surviving_join(dead,a,b),trans(cong(lambda xs:join(xs,surviving(dead,b)),surviving_object(dead,u,refs(u))),
                cong(lambda ys:join(from_object(u,Nil[Nat]() if dead(u) else refs(u)),ys),surviving_graph(dead,refs,rest,others))))


def skip_inside(dead:Fn[Nat,Bool],u:Nat,v:Nat,rest:List[Edge],q:Nat,kept:Eq[dead(u),False])->Eq[
        inside(dead,Cons(Ref(u,v),rest),q),inside(dead,rest,q)]:
    return rewrite(kept,Refl())


def exterior_stays(dead:Fn[Nat,Bool],edges:List[Edge],none:Pi[Nat,lambda q:Eq[inside(dead,edges,q),0]])->Eq[surviving(dead,edges),edges]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(u,v),rest):
            match look(dead(u)):
                case Inl(gone):
                    same:Eq[inside(dead,Cons(Ref(u,v),rest),v),suc(inside(dead,rest,v))]=rewrite(gone,rewrite(nat_eq_refl(v),Refl()))
                    clash:Eq[suc(inside(dead,rest,v)),0]=trans(sym(same),none(v))
                    return impossible(clash)
                case Inr(kept):
                    return rewrite(kept,cong(lambda xs:Cons(Ref(u,v),xs),exterior_stays(dead,rest,
                        lambda q:trans(sym(skip_inside(dead,u,v,rest,q,kept)),none(q)))))


def ready_exterior_stays(d:Deal,r:Ready[d])->Eq[surviving(d.j.freed,d.others),d.others]:
    return exterior_stays(d.j.freed,d.others,lambda v:inside_fewer(d.j.freed,lambda u:listed(u,d.items),d.others,v,
        lambda u:lambda gone:chosen(d,u,r.less(u)(gone)),r.none(v)))


def final_graph_exact(d:Deal,r:Ready[d],late:List[QueueRow])->Eq[
        tail_heap(d,late).edges,graph(lambda u:final_refs(d,u),d.items,d.others)]:
    return trans(surviving_graph(d.j.freed,lambda u:left_with(lambda x:doomed(d,x),d.j.bases,d.refs,u),d.items,d.others),
        cong(lambda edges:graph(lambda u:final_refs(d,u),d.items,edges),ready_exterior_stays(d,r)))


# The exterior finite actual object roster carries the very same physical
# Reads as the original graph. Its edge roster is computed from those
# logical sources and d.refs, and its actual Reads are transported
# through the source histories.
def roster_edges(refs:Fn[Nat,List[Nat]],owners:List[Nat])->List[Edge]:
    match owners:
        case Nil():return Nil()
        case Cons(u,rest):return join(from_object(u,refs(u)),roster_edges(refs,rest))


def exterior_edges(d:Deal,owners:List[Nat])->List[Edge]:return roster_edges(d.refs,owners)


class ExteriorReads[d:Deal,m:Memory,owners:List[Nat]](Data):pass


@dataclass(frozen=True)
class ExteriorEnd[d:Deal,m:Memory](ExteriorReads[d,m,Nil()]):pass


@dataclass(frozen=True)
class ExteriorRow[d:Deal,m:Memory,u:Nat,rest:List[Nat]](ExteriorReads[d,m,Cons(u,rest)]):
    outside:Eq[listed(u,d.items),False]
    reads:Reads[d.j.s.k,m,d.j.s.w.slots_of(At(u,0)),d.refs(u)]
    tail:ExteriorReads[d,m,rest]


def ExteriorAdmission(d:Deal,c:Context,a:Point,z:Point,h:History[c,a,z])->Type:
    return Pi[Nat,lambda u:Fn[Eq[listed(u,d.items),False],AllAdmission(c,a,z,h,d.j.s.w.slots_of(At(u,0)))]]


def retain_exterior(d:Deal,c:Context,a:Point,z:Point,h:History[c,a,z],cut:Cut(c,a),owners:List[Nat],
        rows:ExteriorReads[d,a.memory,owners],admitted:ExteriorAdmission(d,c,a,z,h))->ExteriorReads[d,z.memory,owners]:
    match owners,rows:
        case Nil(),ExteriorEnd():return ExteriorEnd()
        case Cons(u,rest),ExteriorRow(outside,reads,tail):
            kept=history_preserves_reads(d.j.s.k,c,a,z,h,cut,d.j.s.w.slots_of(At(u,0)),d.refs(u),reads,admitted(u)(outside))
            return ExteriorRow(outside,kept,retain_exterior(d,c,a,z,h,cut,rest,tail,admitted))


def actual_stopped_exterior(d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out],
        actual:StoppedObserved[d,out,p,early,late,m,ready],first:Eq[d.m.heap(p)(0),Link(head(early))],
        last:Eq[d.m.heap(p)(8),Link(queue_last(early))],queue:QueueWords[d.m,early],owners:List[Nat],initial:ExteriorReads[d,d.m,owners],
        clear_admission:ExteriorAdmission(d,clear_context(d,p,early),clear_initial(d),AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil()),actual.clear),
        base_admission:ExteriorAdmission(d,base_context(d,p,early),AtPoint(once_less(d),actual.middle,actual.middle_rows,base_kids(d)),
            AtPoint(actual.end_f,m,late,Nil()),actual.bases))->ExteriorReads[d,m,owners]:
    c=clear_context(d,p,early)
    a=clear_initial(d)
    mid=AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil())
    cut=clear_start(d,ready.ready,p,early,first,last,queue)
    after=retain_exterior(d,c,a,mid,actual.clear,cut,owners,initial,clear_admission)
    done=history_cut(c,a,mid,actual.clear,cut)
    next=enter_base(d,ready.ready,p,early,actual.middle_rows,actual.middle,actual.mid_f,done.right,sym(history_counts(c,a,mid,actual.clear)))
    return retain_exterior(d,base_context(d,p,early),AtPoint(once_less(d),actual.middle,actual.middle_rows,base_kids(d)),
        AtPoint(actual.end_f,m,late,Nil()),actual.bases,next,owners,after,base_admission)


def current_graph_words(d:Deal,r:Ready[d],late:List[QueueRow],m:Memory,candidates:CandidateReads[d,m,d.items],owners:List[Nat],
        ext:ExteriorReads[d,m,owners],same:Eq[exterior_edges(d,owners),d.others])->EdgeWords(tail_heap(d,late),
            current_candidate_edges(d,m,d.items,candidates,exterior_edges(d,owners))):
    exact=trans(candidate_edges_exact(d,m,d.items,candidates,exterior_edges(d,owners)),trans(
        cong(lambda edges:graph(lambda u:final_refs(d,u),d.items,edges),same),sym(final_graph_exact(d,r,late))))
    return lambda batch:lambda q:cong(lambda edges:inside(batch,edges,q),exact)


class StoppedGraph[d:Deal,m:Memory,late:List[QueueRow],owners:List[Nat]](Data):pass


@dataclass(frozen=True)
class ActualGraph[d:Deal,m:Memory,late:List[QueueRow],owners:List[Nat]](StoppedGraph[d,m,late,owners]):
    candidates:CandidateReads[d,m,d.items]
    exterior:ExteriorReads[d,m,owners]
    words:EdgeWords(tail_heap(d,late),current_candidate_edges(d,m,d.items,candidates,exterior_edges(d,owners)))


def actual_stopped_graph(d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out],
        actual:StoppedObserved[d,out,p,early,late,m,ready],original:OriginalReads[d],admitted:HistoryReadAdmission[d,out,p,early,late,m,ready,actual],
        first:Eq[d.m.heap(p)(0),Link(head(early))],last:Eq[d.m.heap(p)(8),Link(queue_last(early))],queue:QueueWords[d.m,early],
        owners:List[Nat],initial:ExteriorReads[d,d.m,owners],same:Eq[exterior_edges(d,owners),d.others],
        clear_admission:ExteriorAdmission(d,clear_context(d,p,early),clear_initial(d),AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil()),actual.clear),
        base_admission:ExteriorAdmission(d,base_context(d,p,early),AtPoint(once_less(d),actual.middle,actual.middle_rows,base_kids(d)),
            AtPoint(actual.end_f,m,late,Nil()),actual.bases))->StoppedGraph[d,m,late,owners]:
    candidates=actual_stopped_candidate_roster(d,out,p,early,late,m,ready,actual,original,admitted,first,last,queue)
    ext=actual_stopped_exterior(d,out,p,early,late,m,ready,actual,first,last,queue,owners,initial,clear_admission,base_admission)
    return ActualGraph(candidates,ext,current_graph_words(d,ready.ready,late,m,candidates,owners,ext,same))


# Derive the exterior input itself from the same original callback
# Reads and a finite whole-source owner roster. The only initial graph
# admission here is that the actual whole edge input is precisely that
# roster's physical Read projection; no new exterior graph is assumed.
from pcc.proof.collector_refinement import Layout
from pcc.proof.gc_disposal_derived_contracts import exterior
from pcc.proof.gc_disposal_callback_geometry import callback_deal
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_stopped_actual_candidate_roster import callback_original_reads


def exterior_surviving(batch:Fn[Nat,Bool],edges:List[Edge])->Eq[exterior(batch,edges),surviving(batch,edges)]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(u,v),rest):
            match look(batch(u)):
                case Inl(yes):return rewrite(yes,exterior_surviving(batch,rest))
                case Inr(no):return rewrite(no,cong(lambda xs:Cons(Ref(u,v),xs),exterior_surviving(batch,rest)))


def outside_owners(d:Deal,owners:List[Nat])->List[Nat]:
    match owners:
        case Nil():return Nil()
        case Cons(u,rest):return outside_owners(d,rest) if listed(u,d.items) else Cons(u,outside_owners(d,rest))


def outside_read_roster(d:Deal,original:OriginalReads[d],owners:List[Nat])->ExteriorReads[d,d.m,outside_owners(d,owners)]:
    match owners:
        case Nil():return ExteriorEnd()
        case Cons(u,rest):
            tail=outside_read_roster(d,original,rest)
            match look(listed(u,d.items)):
                case Inl(yes):return rewrite(yes,tail)
                case Inr(no):return rewrite(no,ExteriorRow(no,original.reads(u),tail))


def outside_graph(d:Deal,owners:List[Nat])->Eq[
        surviving(lambda q:listed(q,d.items),exterior_edges(d,owners)),exterior_edges(d,outside_owners(d,owners))]:
    match owners:
        case Nil():return Refl()
        case Cons(u,rest):
            batch:Fn[Nat,Bool]=lambda q:listed(q,d.items)
            a=from_object(u,d.refs(u))
            b=exterior_edges(d,rest)
            beginning=trans(surviving_join(batch,a,b),trans(cong(lambda xs:join(xs,surviving(batch,b)),surviving_object(batch,u,d.refs(u))),
                cong(lambda xs:join(from_object(u,Nil[Nat]() if batch(u) else d.refs(u)),xs),outside_graph(d,rest))))
            match look(batch(u)):
                case Inl(yes):
                    skip:Eq[join(from_object(u,Nil[Nat]() if batch(u) else d.refs(u)),exterior_edges(d,outside_owners(d,rest))),
                        exterior_edges(d,outside_owners(d,rest))]=rewrite(yes,Refl())
                    return rewrite(yes,trans(beginning,skip))
                case Inr(no):
                    keep:Eq[join(from_object(u,Nil[Nat]() if batch(u) else d.refs(u)),exterior_edges(d,outside_owners(d,rest))),
                        join(from_object(u,d.refs(u)),exterior_edges(d,outside_owners(d,rest)))]=rewrite(no,Refl())
                    return rewrite(no,trans(beginning,keep))


class ExteriorOrigin[d:Deal,owners:List[Nat]](Data):pass


@dataclass(frozen=True)
class SourceExterior[d:Deal,owners:List[Nat]](ExteriorOrigin[d,owners]):
    reads:ExteriorReads[d,d.m,owners]
    exact:Eq[exterior_edges(d,owners),d.others]


def callback_exterior_origin(d:Deal,records:List[Record],whole:List[Edge],reads:Pi[Nat,lambda u:Reads[
        d.j.s.k,d.j.s.base,d.j.s.w.slots_of(At(u,0)),d.refs(u)]],owners:List[Nat],whole_exact:Eq[whole,roster_edges(d.refs,owners)])->ExteriorOrigin[
            callback_deal(d,records,whole,reads),outside_owners(callback_deal(d,records,whole,reads),owners)]:
    f=callback_deal(d,records,whole,reads)
    batch:Fn[Nat,Bool]=lambda q:listed(q,f.items)
    current=outside_read_roster(f,callback_original_reads(d,records,whole,reads),owners)
    exact=trans(sym(outside_graph(f,owners)),trans(sym(exterior_surviving(batch,exterior_edges(f,owners))),
        cong(lambda es:exterior(batch,es),sym(whole_exact))))
    return SourceExterior(current,exact)


def actual_stopped_graph_from_origin(d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out],
        actual:StoppedObserved[d,out,p,early,late,m,ready],original:OriginalReads[d],admitted:HistoryReadAdmission[d,out,p,early,late,m,ready,actual],
        first:Eq[d.m.heap(p)(0),Link(head(early))],last:Eq[d.m.heap(p)(8),Link(queue_last(early))],queue:QueueWords[d.m,early],
        owners:List[Nat],origin:ExteriorOrigin[d,owners],
        clear_admission:ExteriorAdmission(d,clear_context(d,p,early),clear_initial(d),AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil()),actual.clear),
        base_admission:ExteriorAdmission(d,base_context(d,p,early),AtPoint(once_less(d),actual.middle,actual.middle_rows,base_kids(d)),
            AtPoint(actual.end_f,m,late,Nil()),actual.bases))->StoppedGraph[d,m,late,owners]:
    return actual_stopped_graph(d,out,p,early,late,m,ready,actual,original,admitted,first,last,queue,owners,origin.reads,origin.exact,clear_admission,base_admission)


# Closed regression: retire by actual logical source, not by target
# identity or address deduplication. Both surviving duplicate owners
# of target 3 remain even though two other owners of 3 are removed.
def duplicate_target_retirement()->Eq[
        surviving(lambda u:u==7,Cons(Ref(7,3),Cons(Ref(8,3),Cons(Ref(8,3),Cons(Ref(7,3),Nil()))))),
        Cons(Ref(8,3),Cons(Ref(8,3),Nil()))]:return Refl()
