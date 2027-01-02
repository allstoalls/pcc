"""An inner actual Ready cut preserves a separately counted outer tail.

An outer postponed FIFO/survivor reference is a real external owner of
this inner batch, not a second overlay or an ordinary mutator credit.
The exact owner decomposition includes earlier inner FIFO rows, dropped
inner holds, these outer rows, and other ordinary credits. Consequently
no outer target can be force-freed or spent by a selected stopped last
owner route; the inner release array plus outer credits is affordable
from the actual physical tail heap. Concrete nested collector histories
and their outer raw-block frames remain separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,linear,impossible,rewrite
from pcc.proof.gc_weak_ready_actual_scan import ready_late_program
from pcc.proof.gc_weak_ready_reached_preservation import actual_ready_inline_keeps_reached
from pcc.proof.prelude import Eq,Refl,List,And,Both,Inl,Inr,trans,sym,cong
from pcc.proof.collection import tally
from pcc.proof.collector_refinement import look
from pcc.proof.collector_dispose import Deal,Ready,doomed,before,exact_of
from pcc.proof.collector_clear import refs_to
from pcc.proof.collector_settle import left_of
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_progress import seen
from pcc.proof.collector_safety import unowned
from pcc.proof.gc_disposal_pre_release_model import pre_release_model,pre_release_good
from pcc.proof.gc_private_tail_hold_transfer import privateized,privateized_sound
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,owner_rows
from pcc.proof.gc_deferred_owner_heap_overlay import QueueLive
from pcc.proof.gc_ready_initial_fifo import joined_queue,tail_heap,queue_refs_split
from pcc.proof.gc_stopped_reserved_debit_budget import reserve,clear_reserve
from pcc.proof.gc_private_tail_initial_budget import remaining_held
from pcc.proof.gc_private_tail_credit_history import Budget
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import refs_append,append,survivors,dropped,releases
from pcc.proof.gc_callback_release_suffix import ActualVerdicts,real_survivors
from pcc.proof.gc_revalidated_batch_once import revalidated_objects


def OuterLedger(d:Deal,early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat])->Type:
    return Pi[Nat,lambda q:Eq[d.owners(q),refs_to(q,owner_rows(early))+refs_to(q,dropped(outcomes(records)))+refs_to(q,outer)+ordinary(q)]]


def outer_in_reserve(d:Deal,early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),q:Nat)->Eq[refs_to(q,outer)<=reserve(d,q),True]:return linear(ledger(q))


def outer_in_clear_reserve(d:Deal,early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),q:Nat)->Eq[refs_to(q,outer)<=clear_reserve(d,q),True]:return linear(outer_in_reserve(d,early,records,outer,ordinary,ledger,q))


def no_outer_last_with_reserve(d:Deal,early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),q:Nat,empty:Eq[reserve(d,q),0])->Eq[refs_to(q,outer),0]:
    return linear(outer_in_reserve(d,early,records,outer,ordinary,ledger,q),empty)


def no_outer_last_with_clear_reserve(d:Deal,early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),q:Nat,empty:Eq[clear_reserve(d,q),0])->Eq[refs_to(q,outer),0]:
    return linear(outer_in_clear_reserve(d,early,records,outer,ordinary,ledger,q),empty)


def outer_not_doomed(d:Deal,r:Ready[d],early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),q:Nat,present:Eq[1<=refs_to(q,outer),True])->Eq[doomed(d,q),False]:
    match look(doomed(d,q)):
        case Inr(stays):return stays
        case Inl(dead):
            empty=unowned(lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.owners,d.counts,lambda v:listed(v,d.items),
                d.rooted,d.finalized,lambda v:seen(d.g(v)),exact_of(before(d),r.good),r.done,q,dead)
            clash:Eq[1<=d.owners(q),True]=linear(ledger(q),present)
            contradiction:Eq[False,True]=trans(sym(cong(lambda n:1<=n,empty)),clash)
            return impossible(contradiction)


def outer_not_freed(d:Deal,r:Ready[d],early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),q:Nat,present:Eq[1<=refs_to(q,outer),True])->Eq[d.j.freed(q),False]:
    match look(d.j.freed(q)):
        case Inr(no):return no
        case Inl(gone):
            clash:Eq[False,True]=trans(sym(outer_not_doomed(d,r,early,records,outer,ordinary,ledger,q,present)),r.less(q)(gone))
            return impossible(clash)


def outer_survives_inner(d:Deal,r:Ready[d],early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),q:Nat,present:Eq[1<=refs_to(q,outer),True])->Eq[privateized(pre_release_model(d)).live(q),True]:
    owner:Eq[1<=pre_release_model(d).owners(q),True]=linear(ledger(q),present)
    return pre_release_good(d,r).owned(q)(owner)


def actual_outer_live(d:Deal,r:Ready[d],early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary))->QueueLive(privateized(pre_release_model(d)),outer):
    return lambda q:lambda some:outer_survives_inner(d,r,early,records,outer,ordinary,ledger,q,some)


def inner_and_outer_rows(early:List[QueueRow],late:List[QueueRow],records:List[Record],outer:List[Nat])->List[Nat]:
    return append(append(owner_rows(joined_queue(early,late)),releases(outcomes(records))),outer)


def combined_outer_at(d:Deal,r:Ready[d],early:List[QueueRow],late:List[QueueRow],records:List[Record],
        verdicts:ActualVerdicts[d.j.freed,records],same:Eq[d.items,revalidated_objects(records)],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),q:Nat)->Eq[
            refs_to(q,inner_and_outer_rows(early,late,records,outer))<=tail_heap(d,late).owners(q),True]:
    normal=trans(cong(lambda xs:refs_to(q,xs),sym(real_survivors(d.j.freed,records,verdicts))),
        trans(cong(lambda xs:refs_to(q,left_of(d.j.freed,xs)),sym(same)),remaining_held(d,r,q)))
    rows=refs_append(q,owner_rows(joined_queue(early,late)),releases(outcomes(records)))
    all_rows=refs_append(q,append(owner_rows(joined_queue(early,late)),releases(outcomes(records))),outer)
    split=queue_refs_split(early,late,q)
    holds=refs_append(q,survivors(outcomes(records)),dropped(outcomes(records)))
    match look(pre_release_model(d).held(q)):
        case Inl(yes):
            one:Eq[refs_to(q,survivors(outcomes(records))),1]=trans(normal,cong(lambda bit:tally(bit,0),yes))
            return rewrite(yes,linear(rows,all_rows,split,holds,one,ledger(q)))
        case Inr(no):
            zero:Eq[refs_to(q,survivors(outcomes(records))),0]=trans(normal,cong(lambda bit:tally(bit,0),no))
            return rewrite(no,linear(rows,all_rows,split,holds,zero,ledger(q)))


def actual_combined_outer_budget(d:Deal,r:Ready[d],early:List[QueueRow],late:List[QueueRow],records:List[Record],
        verdicts:ActualVerdicts[d.j.freed,records],same:Eq[d.items,revalidated_objects(records)],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary))->Budget(tail_heap(d,late),inner_and_outer_rows(early,late,records,outer)):
    return lambda q:combined_outer_at(d,r,early,late,records,verdicts,same,outer,ordinary,ledger,q)


# Derive the exact decomposition from one joint observed credit budget,
# not by incorrectly adding independently bounded overlapping budgets.
from pcc.proof.prelude import Cons,monus
from pcc.proof.arithmetic import monus_back
from pcc.proof.heap_safety import Heap,Release,perform,Run
from pcc.proof.gc_private_tail_credit_history import to_pays,PrivateRun,private_budget_run
from pcc.proof.gc_drop_owner_rows import owner_budget_next


def earlier_and_outer(early:List[QueueRow],records:List[Record],outer:List[Nat])->List[Nat]:
    return append(owner_rows(early),append(dropped(outcomes(records)),outer))


def inner_external_reserved(early:List[QueueRow],records:List[Record],outer:List[Nat],q:Nat)->Nat:
    return refs_to(q,owner_rows(early))+refs_to(q,dropped(outcomes(records)))+refs_to(q,outer)


def ordinary_after_joint(d:Deal,early:List[QueueRow],records:List[Record],outer:List[Nat],q:Nat)->Nat:
    return monus(d.owners(q),inner_external_reserved(early,records,outer,q))


def exact_joint_external(d:Deal,early:List[QueueRow],records:List[Record],outer:List[Nat],q:Nat,
        credits:Budget(before(d),earlier_and_outer(early,records,outer)))->Eq[
            d.owners(q),inner_external_reserved(early,records,outer,q)+ordinary_after_joint(d,early,records,outer,q)]:
    first=refs_append(q,owner_rows(early),append(dropped(outcomes(records)),outer))
    rest=refs_append(q,dropped(outcomes(records)),outer)
    within:Eq[inner_external_reserved(early,records,outer,q)<=d.owners(q),True]=linear(first,rest,credits(q))
    return linear(monus_back(d.owners(q),inner_external_reserved(early,records,outer,q),within))


def ledger_from_joint(d:Deal,early:List[QueueRow],records:List[Record],outer:List[Nat],
        credits:Budget(before(d),earlier_and_outer(early,records,outer)))->OuterLedger(d,early,records,outer,lambda q:ordinary_after_joint(d,early,records,outer,q)):
    return lambda q:exact_joint_external(d,early,records,outer,q,credits)


def inner_spent_outer_retained(h:Heap,u:Nat,rows:List[Nat],outer:List[Nat],
        credits:Budget(h,append(Cons(u,rows),outer)))->Budget(perform(h,Release(u)),append(rows,outer)):
    pays=owner_budget_next(h,u,append(rows,outer),to_pays(h,append(Cons(u,rows),outer),credits))
    return lambda q:pays(q)(Refl())


# The callback segment is the exact existing Mixed source history after
# the actual inner row debit. Its per-operation credits cover the inner
# remainder *and* the outer tail, not just one of them.
from pcc.proof.collection import Edge
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_private_tail_debit_observation import debit_registry
from pcc.proof.gc_mixed_cell_lifecycle import Mixed
from pcc.proof.gc_private_tail_callback_transition import actual_segment
from pcc.proof.gc_source_mutator_history import source_run


def actual_inner_callback_outside_credit(h:Heap,r:Registry,edges:List[Edge],cells:CellTable,u:Nat,rows:List[Nat],outer:List[Nat],
        credits:Budget(h,append(Cons(u,rows),outer)),
        observed:JointObservation[perform(h,Release(u)),debit_registry(h,r,u),edges],
        agreed:CellAgreement(perform(h,Release(u)),debit_registry(h,r,u).memory,cells),
        end:Heap,final:Registry,last:List[Edge],out:CellTable,
        callback:Mixed[perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out],
        allowed:PrivateRun(perform(h,Release(u)),end,append(rows,outer),source_run(perform(h,Release(u)),end,
            actual_segment(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out,callback,observed,agreed))))->Budget(end,append(rows,outer)):
    initial=inner_spent_outer_retained(h,u,rows,outer,credits)
    segment=actual_segment(perform(h,Release(u)),debit_registry(h,r,u),edges,cells,end,final,last,out,callback,observed,agreed)
    return private_budget_run(perform(h,Release(u)),end,append(rows,outer),source_run(perform(h,Release(u)),end,segment),allowed,initial)


# A coherent actual inner source cut: it reaches the very same Ready
# only after the actual late-head/next target walk and auxiliary frame.
# The separately counted outer owners remain reserved through that cut.
from pcc.proof.runtime import Int,nonneg,suc
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import Memory,Ptr,Flags,At,Global,Link,Count,Out,Done,cell
from pcc.proof.collector_batch import Recheck,turned,length
from pcc.proof.collector_dispose import fuel_of
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_end_to_end import actual_recheck,rearm_site
from pcc.proof.collector_hold import Spread,Went,over,rearmed
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.late_weakref import WeakCells
from pcc.proof.gc_rechecked_ready_prefix import ReadySource
from pcc.proof.gc_late_candidate_rows import chain_length,late_walk_program,Queries,ChainWords


def inner_actual_late_ready_budget(d:Deal,fuel:Nat,initial:Memory,collecting:Nat,late_head:Nat,rows:list[Nat],spare:Nat,aux:Fn[Memory,Out[Unit]],
        source:ReadySource[d,ready_late_program(d,fuel,initial,lambda next:late_walk_program(d.j.s.w,next,collecting,late_head,spare+suc(chain_length(rows)),aux))],
        early:List[QueueRow],late:List[QueueRow],records:List[Record],verdicts:ActualVerdicts[d.j.freed,records],same:Eq[d.items,revalidated_objects(records)],
        outer:List[Nat],ordinary:Fn[Nat,Nat],ledger:OuterLedger(d,early,records,outer,ordinary))->Budget(tail_heap(d,late),inner_and_outer_rows(early,late,records,outer)):
    return actual_combined_outer_budget(d,source.ready,early,late,records,verdicts,same,outer,ordinary,ledger)


def outer_marked_member(d:Deal,r:Ready[d],early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),v:Nat,present:Eq[1<=refs_to(v,outer),True],here:Eq[listed(v,d.items),True])->Eq[seen(d.g(v)),True]:
    match look(seen(d.g(v))):
        case Inl(marked):return marked
        case Inr(no):
            dead:Eq[doomed(d,v),True]=rewrite(here,rewrite(no,Refl()))
            clash:Eq[False,True]=trans(sym(outer_not_doomed(d,r,early,records,outer,ordinary,ledger,v,present)),dead)
            return impossible(clash)


# If an outer pending owner still points to a retained inner member, the
# actual inner callback recheck sees that member reached. Not only is its
# storage protected: its original weak target cannot be cleared by the
# actual inner late walk. The source admission remains the same precise
# stopped source observations as the ordinary inner Ready proof.
def inner_actual_keeps_outer_weak_target(d:Deal,r:Ready[d],early:List[QueueRow],records:List[Record],outer:List[Nat],ordinary:Fn[Nat,Nat],
        ledger:OuterLedger(d,early,records,outer,ordinary),initial:Memory,held:Fn[Nat,Bool],flags:Fn[Nat,Flags],fuel:Nat,
        verdict:Judged[d.j.s.k,initial,lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,held,d.rooted,d.finalized,
            lambda q:turned(Recheck(),flags(q)),actual_recheck(d,fuel,initial)],
        batch:Spread[rearm_site(d,verdict.after),d.j.desk,d.j.start,0,d.items],
        rearm:Went[rearm_site(d,verdict.after),over(rearmed,verdict.g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        collecting:Nat,late_head:Nat,head:Ptr,rows:list[Nat],cleared:Memory,
        head_word:Eq[cell(rearm.after,Global(late_head),0),Link(head)],chain:ChainWords[rearm.after,head,rows],
        history:Queries[d.j.s.w,collecting,rows,rearm.after,cleared],physical:WeakCells[d.j.s.k,rows],spare:Nat,
        aux:Fn[Memory,Out[Unit]],observed:Eq[aux(cleared),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],Eq[d.m.heap(b)(o),cleared.heap(b)(o)]]]],
        v:Nat,here:Eq[listed(v,d.items),True],present:Eq[1<=refs_to(v,outer),True],active:Int,
        word:Eq[cell(rearm.after,Global(collecting),0),Count(active)],running:Eq[active==nonneg(0),False],
        wr:Nat,prior:Eq[rearm.after.heap(wr)(16),Link(At(v,0))],target_frame:Eq[d.m.heap(wr)(16),cleared.heap(wr)(16)])->Eq[
            d.m.heap(wr)(16),Link(At(v,0))]:
    return actual_ready_inline_keeps_reached(d,r,initial,held,flags,fuel,verdict,batch,rearm,collecting,late_head,head,rows,cleared,
        head_word,chain,history,physical,spare,aux,observed,auxiliary_frame,v,here,outer_marked_member(d,r,early,records,outer,ordinary,ledger,v,present,here),
        active,word,running,wr,prior,target_frame)
