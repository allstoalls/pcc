"""Ready-derived reserve and headers to the physical pre-append overlay.

The finite clear and base histories are supplied as actual selected
source events with their word observations. No independent final count,
late queue or overlay assertion is a premise. Coverage of all actual
collector routes and construction of the ordered histories from the
full production outer loops remain separate obligations.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,Type,nonneg,linear
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt,Unit,trans,sym,cong,subst
from pcc.proof.memory import Memory,Link,Count,Done,Out,bind
from pcc.proof.collector_clear import drop,refs_to
from pcc.proof.collector_yard import every
from pcc.proof.collector_dispose import Deal,Ready,once_less,twice_less
from pcc.proof.gc_stopped_reserved_debit_budget import owned_kids,base_kids,clear_reserve,reserve,ready_clear_reserved,ready_base_reserved
from pcc.proof.gc_stopped_overlay_header_words import HeaderOverlay,survivor_keep,ready_surviving_headers,physical_count
from pcc.proof.gc_stopped_queue_late_append import initial_queue,queue_last
from pcc.proof.gc_stopped_overlay_source_steps import StoppedCut,AtDebit
from pcc.proof.gc_stopped_overlay_finite_history import Context,StoppedContext,Point,AtPoint,Cut,History,history_operation,history_cut,history_counts
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,QueueWords,head,owner_rows
from pcc.proof.gc_disposal_before_append import BeforeAppend
from pcc.proof.gc_ready_initial_fifo import tail_heap,live_after,add_queue_count


def clear_context(d:Deal,p:Nat,early:List[QueueRow])->Context:
    return StoppedContext(p,early,lambda q:survivor_keep(d,q),d.j.freed,lambda q:clear_reserve(d,q))


def base_context(d:Deal,p:Nat,early:List[QueueRow])->Context:
    return StoppedContext(p,early,lambda q:survivor_keep(d,q),every,lambda q:reserve(d,q))


def clear_initial(d:Deal)->Point:
    return AtPoint(d.counts,d.m,Nil(),owned_kids(d))


def clear_start(d:Deal,ready:Ready[d],p:Nat,early:List[QueueRow],first:Eq[d.m.heap(p)(0),Link(head(early))],
        last:Eq[d.m.heap(p)(8),Link(queue_last(early))],queue:QueueWords[d.m,early])->Cut(clear_context(d,p,early),clear_initial(d)):
    return AtDebit(ready_surviving_headers(d,ready),initial_queue(p,early,d.m,first,last,queue),ready_clear_reserved(d,ready))


def enter_base(d:Deal,ready:Ready[d],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,f:Fn[Nat,Nat],
        done:Cut(clear_context(d,p,early),AtPoint(f,m,late,Nil())),same:Eq[f,once_less(d)])->Cut(
            base_context(d,p,early),AtPoint(once_less(d),m,late,base_kids(d))):
    headers=subst(lambda counts:HeaderOverlay(m,lambda q:survivor_keep(d,q),counts,late),same,done.headers)
    return AtDebit(headers,done.queue,ready_base_reserved(d,ready))


def nat_count_add(a:Nat,b:Nat)->Eq[nonneg(a+b),nonneg(a)+nonneg(b)]:return linear()


def exact_overlay_at(d:Deal,prefix:BeforeAppend[d],late:List[QueueRow],m:Memory,f:Fn[Nat,Nat],
        headers:HeaderOverlay(m,lambda q:survivor_keep(d,q),f,late),ending:Eq[f,twice_less(d)],
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]],q:Nat,live:Eq[tail_heap(d,late).live(q),True])->Eq[
            m.heap(q)(0),add_queue_count(prefix.memory.heap(q)(0),refs_to(q,owner_rows(late)))]:
    kept=live_after(d,late,same,q,live)
    delta=refs_to(q,owner_rows(late))
    final_count=cong(lambda counts:Count(nonneg(physical_count(counts,late,q))),ending)
    embed=cong(lambda n:Count(n),nat_count_add(twice_less(d)(q),delta))
    logical=cong(lambda word:add_queue_count(word,delta),prefix.counted(q)(kept))
    return trans(headers(q)(kept),trans(final_count,trans(embed,sym(logical))))


def Overlay(d:Deal,prefix:BeforeAppend[d],late:List[QueueRow],m:Memory)->Type:
    return Pi[Nat,lambda q:Fn[Eq[tail_heap(d,late).live(q),True],
        Eq[m.heap(q)(0),add_queue_count(prefix.memory.heap(q)(0),refs_to(q,owner_rows(late)))]]]


def exact_overlay(d:Deal,prefix:BeforeAppend[d],late:List[QueueRow],m:Memory,f:Fn[Nat,Nat],
        headers:HeaderOverlay(m,lambda q:survivor_keep(d,q),f,late),ending:Eq[f,twice_less(d)],
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]])->Overlay(d,prefix,late,m):
    return lambda q:lambda live:exact_overlay_at(d,prefix,late,m,f,headers,ending,same,q,live)


def overlay_from_histories(d:Deal,ready:Ready[d],prefix:BeforeAppend[d],p:Nat,early:List[QueueRow],
        first:Eq[d.m.heap(p)(0),Link(head(early))],last:Eq[d.m.heap(p)(8),Link(queue_last(early))],initial:QueueWords[d.m,early],
        middle_rows:List[QueueRow],middle:Memory,mid_f:Fn[Nat,Nat],late:List[QueueRow],final:Memory,end_f:Fn[Nat,Nat],
        clears:History[clear_context(d,p,early),clear_initial(d),AtPoint(mid_f,middle,middle_rows,Nil())],
        bases:History[base_context(d,p,early),AtPoint(once_less(d),middle,middle_rows,base_kids(d)),AtPoint(end_f,final,late,Nil())],
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]])->And[
            Eq[bind(history_operation(clear_context(d,p,early),clear_initial(d),AtPoint(mid_f,middle,middle_rows,Nil()),clears)(d.m),
                lambda after:lambda _:history_operation(base_context(d,p,early),AtPoint(once_less(d),middle,middle_rows,base_kids(d)),
                    AtPoint(end_f,final,late,Nil()),bases)(after)),Done(final,Tt())],
            And[Overlay(d,prefix,late,final),StoppedCut[p,early,late,lambda q:survivor_keep(d,q),every,lambda q:reserve(d,q),end_f,final,Nil()]]]:
    c=clear_context(d,p,early)
    a=clear_initial(d)
    z=AtPoint(mid_f,middle,middle_rows,Nil())
    clear=history_cut(c,a,z,clears,clear_start(d,ready,p,early,first,last,initial))
    counted:Eq[mid_f,once_less(d)]=sym(history_counts(c,a,z,clears))
    b=base_context(d,p,early)
    ba=AtPoint(once_less(d),middle,middle_rows,base_kids(d))
    bz=AtPoint(end_f,final,late,Nil())
    base=history_cut(b,ba,bz,bases,enter_base(d,ready,p,early,middle_rows,middle,mid_f,clear.right,counted))
    ended:Eq[end_f,twice_less(d)]=sym(history_counts(b,ba,bz,bases))
    run=trans(cong(lambda result:bind(result,lambda after:lambda _:history_operation(b,ba,bz,bases)(after)),clear.left),base.left)
    return Both(run,Both(exact_overlay(d,prefix,late,final,end_f,base.right.headers,ended,same),base.right))


from pcc.proof.gc_stopped_overlay_finite_history import history_visits,history_inventory
from pcc.proof.gc_ready_stopped_visit_inventory import Visit,visit_kids,ready_clear_visits,ready_clear_visit_kids,ready_base_visits,ready_base_visit_kids
from pcc.proof.collector_clear import joined


def joined_nil_counts(xs:List[Nat])->Eq[joined(xs,Nil()),xs]:
    match xs:
        case Nil():return Refl()
        case Cons(v,rest):return cong(lambda ks:Cons(v,ks),joined_nil_counts(rest))


def consumed_visits(c:Context,a:Point,end_f:Fn[Nat,Nat],final:Memory,late:List[QueueRow],
        h:History[c,a,AtPoint(end_f,final,late,Nil())])->Eq[a.kids,visit_kids(history_visits(c,a,AtPoint(end_f,final,late,Nil()),h))]:
    z=AtPoint(end_f,final,late,Nil())
    return trans(history_inventory(c,a,z,h),joined_nil_counts(visit_kids(history_visits(c,a,z,h))))


def exact_clear_inventory(d:Deal,r:Ready[d],p:Nat,early:List[QueueRow],m:Memory,mid_f:Fn[Nat,Nat],late:List[QueueRow],a:Point,
        h:History[clear_context(d,p,early),a,AtPoint(mid_f,m,late,Nil())],
        order:Eq[history_visits(clear_context(d,p,early),a,AtPoint(mid_f,m,late,Nil()),h),ready_clear_visits(d,r)])->Eq[a.kids,owned_kids(d)]:
    return trans(consumed_visits(clear_context(d,p,early),a,mid_f,m,late,h),trans(cong(visit_kids,order),ready_clear_visit_kids(d,r)))


def exact_base_inventory(d:Deal,r:Ready[d],p:Nat,early:List[QueueRow],m:Memory,end_f:Fn[Nat,Nat],late:List[QueueRow],a:Point,
        h:History[base_context(d,p,early),a,AtPoint(end_f,m,late,Nil())],
        order:Eq[history_visits(base_context(d,p,early),a,AtPoint(end_f,m,late,Nil()),h),ready_base_visits(d,r)])->Eq[a.kids,base_kids(d)]:
    return trans(consumed_visits(base_context(d,p,early),a,end_f,m,late,h),trans(cong(visit_kids,order),ready_base_visit_kids(d,r)))


from pcc.proof.arithmetic import band_left,band_right,not_true
from pcc.proof.runtime import rewrite
from pcc.proof.gc_stopped_overlay_finite_history import LateLive,empty_late_live,history_late_live
from pcc.proof.gc_disposal_pre_release_model import pre_release_model
from pcc.proof.gc_private_tail_hold_transfer import privateized
from pcc.proof.gc_deferred_owner_heap_overlay import QueueLive


def keep_is_live(d:Deal,q:Nat,same:Eq[d.live(q),d.j.s.thing(q)],keep:Eq[survivor_keep(d,q),True])->Eq[privateized(pre_release_model(d)).live(q),True]:
    thing=band_left(d.j.s.thing(q),not d.j.freed(q),keep)
    not_freed=not_true(d.j.freed(q),band_right(d.j.s.thing(q),not d.j.freed(q),keep))
    return rewrite(not_freed,trans(same,thing))


def late_live_from_histories(d:Deal,p:Nat,early:List[QueueRow],middle_rows:List[QueueRow],middle:Memory,mid_f:Fn[Nat,Nat],
        late:List[QueueRow],final:Memory,end_f:Fn[Nat,Nat],
        clears:History[clear_context(d,p,early),clear_initial(d),AtPoint(mid_f,middle,middle_rows,Nil())],
        bases:History[base_context(d,p,early),AtPoint(once_less(d),middle,middle_rows,base_kids(d)),AtPoint(end_f,final,late,Nil())],
        same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]])->QueueLive(privateized(pre_release_model(d)),owner_rows(late)):
    first=history_late_live(clear_context(d,p,early),clear_initial(d),AtPoint(mid_f,middle,middle_rows,Nil()),clears,
        empty_late_live(lambda q:survivor_keep(d,q)))
    second=history_late_live(base_context(d,p,early),AtPoint(once_less(d),middle,middle_rows,base_kids(d)),AtPoint(end_f,final,late,Nil()),bases,first)
    return lambda q:lambda present:keep_is_live(d,q,same(q),second(q)(present))


# Convert the newly maintained pair and queue to the exact established
# eventual-drain names. Neither its current head/tail nor any queue row
# is an independent premise of the bridge.
from pcc.proof.memory import Ptr
from pcc.proof.gc_deferred_queue_physical_rows import Row
from pcc.proof.gc_deferred_clear_transfer import join_rows
from pcc.proof.gc_ready_initial_fifo import joined_queue,last_cell
from pcc.proof.gc_stopped_queue_late_append import StoppedQueue


def queue_join_matches(early:List[QueueRow],late:List[QueueRow])->Eq[join_rows(early,late),joined_queue(early,late)]:
    match early:
        case Nil():return Refl()
        case Cons(row,rest):return cong(lambda rows:Cons(row,rows),queue_join_matches(rest,late))


def queue_tail_matches(rows:List[QueueRow])->Eq[queue_last(rows),last_cell(rows)]:
    match rows:
        case Nil():return Refl()
        case Cons(Row(_,_),_):return Refl()


def final_queue_words(p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,queue:StoppedQueue[p,early,late,m])->And[
        Eq[m.heap(p)(0),Link(head(joined_queue(early,late)))],And[Eq[m.heap(p)(8),Link(last_cell(joined_queue(early,late)))],
        QueueWords[m,joined_queue(early,late)]]]:
    same=queue_join_matches(early,late)
    return Both(trans(queue.first,cong(lambda rows:Link(head(rows)),same)),Both(
        trans(queue.last,trans(cong(lambda pointer:Link(pointer),queue_tail_matches(join_rows(early,late))),cong(lambda rows:Link(last_cell(rows)),same))),
        subst(lambda rows:QueueWords[m,rows],same,queue.rows)))


# The physical-cut constructor below removes the independently supplied
# overlay, current pair/queue and late-live premises. Remaining exact
# graph, registry and object/cell observations are explicit.
from dataclasses import dataclass
from pcc.proof.runtime import Data
from pcc.proof.collection import Edge
from pcc.proof.gc_rechecked_ready_prefix import ReadySource
from pcc.proof.gc_disposal_before_append import observed_before_append
from pcc.proof.gc_ready_initial_fifo import PhysicalCut,physical_from_ready
from pcc.proof.gc_registry_source_history import Registry,Residents,RegistryHistory
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_disposal_cell_registry_frame import PhysicalCells
from pcc.proof.gc_ordinary_physical_history import EdgeWords
from pcc.proof.gc_raw_live_identity import ObjectLive


class PhysicalRest[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class ActualRest[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool]](
        PhysicalRest[d,out,p,early,late,r,edges,cells,objects]):
    ready:ReadySource[d,out]
    same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]]
    bag_frame:Pi[Nat,lambda o:Eq[r.memory.heap(d.j.bag)(o),observed_before_append(d,out,ready).cut.memory.heap(d.j.bag)(o)]]
    graph:EdgeWords(tail_heap(d,late),edges)
    first:Registry
    first_memory:Eq[first.memory,d.m]
    first_residents:Residents(first)
    registry_history:RegistryHistory[first,r]
    object_live:ObjectLive(tail_heap(d,late),r.memory,objects)
    physical_cells:PhysicalCells(r.memory,cells)
    cell_object:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[objects(cells.block(key)),True]]]
    early_head:Eq[d.m.heap(p)(0),Link(head(early))]
    early_tail:Eq[d.m.heap(p)(8),Link(queue_last(early))]
    early_queue:QueueWords[d.m,early]


class StoppedObserved[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out]](Data):pass


@dataclass(frozen=True)
class ActualStopped[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out]](
        StoppedObserved[d,out,p,early,late,m,ready]):
    middle_rows:List[QueueRow]
    middle:Memory
    mid_f:Fn[Nat,Nat]
    end_f:Fn[Nat,Nat]
    clear:History[clear_context(d,p,early),clear_initial(d),AtPoint(mid_f,middle,middle_rows,Nil())]
    bases:History[base_context(d,p,early),AtPoint(once_less(d),middle,middle_rows,base_kids(d)),AtPoint(end_f,m,late,Nil())]
    clear_order:Eq[history_visits(clear_context(d,p,early),clear_initial(d),AtPoint(mid_f,middle,middle_rows,Nil()),clear),ready_clear_visits(d,ready.ready)]
    base_order:Eq[history_visits(base_context(d,p,early),AtPoint(once_less(d),middle,middle_rows,base_kids(d)),AtPoint(end_f,m,late,Nil()),bases),ready_base_visits(d,ready.ready)]


def stopped_operation(d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],m:Memory,ready:ReadySource[d,out],
        actual:StoppedObserved[d,out,p,early,late,m,ready])->Out[Unit]:
    return bind(history_operation(clear_context(d,p,early),clear_initial(d),AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil()),actual.clear)(d.m),
        lambda after:lambda _:history_operation(base_context(d,p,early),AtPoint(once_less(d),actual.middle,actual.middle_rows,base_kids(d)),
            AtPoint(actual.end_f,m,late,Nil()),actual.bases)(after))


def physical_from_stopped_history(d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],r:Registry,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        rest:PhysicalRest[d,out,p,early,late,r,edges,cells,objects],actual:StoppedObserved[d,out,p,early,late,r.memory,rest.ready])->And[
            Eq[stopped_operation(d,out,p,early,late,r.memory,rest.ready,actual),Done(r.memory,Tt())],PhysicalCut[d,out,early,late,r,edges,cells,objects]]:
    ready=rest.ready
    before=observed_before_append(d,out,ready).cut
    cut=overlay_from_histories(d,ready.ready,before,p,early,rest.early_head,rest.early_tail,rest.early_queue,
        actual.middle_rows,actual.middle,actual.mid_f,late,r.memory,actual.end_f,actual.clear,actual.bases,rest.same)
    words=final_queue_words(p,early,late,r.memory,cut.right.right.queue)
    live=late_live_from_histories(d,p,early,actual.middle_rows,actual.middle,actual.mid_f,late,r.memory,actual.end_f,actual.clear,actual.bases,rest.same)
    early_tail=trans(rest.early_tail,cong(lambda pointer:Link(pointer),queue_tail_matches(early)))
    return Both(cut.left,physical_from_ready(d,out,early,late,r,edges,cells,objects,ready,rest.same,cut.right.left,rest.bag_frame,rest.graph,
        rest.first,rest.first_memory,rest.first_residents,rest.registry_history,rest.object_live,rest.physical_cells,rest.cell_object,
        p,rest.early_head,early_tail,rest.early_queue,words.left,words.right.left,words.right.right,live))
