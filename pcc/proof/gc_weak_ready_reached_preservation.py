"""A physically reached member of the actual Ready roster keeps its target.

For the inline route the same actual recheck supplies reset-or-lit flags;
for the raw route the source clears stale weak-candidate bits itself.
The final Ready mark is transported back over the actual physical late
query/next walk's node frame. A reached current member therefore has a
real miss in the source lookup, and an initially matching weak target
word survives all actual target stores and the admitted restore frame.
Outside/dropped roster targets and full auxiliary admission remain open.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,suc,nonneg
from pcc.proof.prelude import Eq,Refl,Unit,Tt,trans
from pcc.proof.memory import At,Global,Ptr,Flags,Count,Link,Memory,Out,Done,cell
from pcc.proof.collector_batch import length,Recheck,turned
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_progress import seen
from pcc.proof.collector_dispose import Deal,Ready,fuel_of
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_hold import Went,Spread,over,rearmed,node_free,index_of,link_now,state_now
from pcc.proof.collector_end_to_end import actual_recheck,rearm_site,rearm_apart
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.raw_weak_rearm import raw_rearmed
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates_loop1
from pcc.proof.late_weakref import WeakCells
from pcc.proof.gc_weak_candidate_query import weak_bit
from pcc.proof.gc_weak_candidate_roster import roster_owner
from pcc.proof.gc_weak_ready_roster import seen_at_late_input
from pcc.proof.gc_weak_reachable_roster import recheck_member_no_weak,inline_reached_no_weak,raw_reached_no_weak
from pcc.proof.gc_late_candidate_rows import Queries,ChainWords,chain_length,late_walk_program,actual_late_walk_frame
from pcc.proof.gc_late_reachable_preservation import MissTarget,TargetMissing,actual_late_keeps_reachable


def ready_miss_physical(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],batch:Spread[rearm_site(d,base),d.j.desk,d.j.start,0,d.items],
        out:Out[Unit],rearm:Went[rearm_site(d,base),g,d.counts,out],v:Nat,here:Eq[listed(v,d.items),True],
        collecting:Nat,active:Int,word:Eq[cell(rearm.after,Global(collecting),0),Count(active)],running:Eq[active==nonneg(0),False],
        zero:Eq[weak_bit(g(v)),False])->MissTarget[d.j.s.w,d.j.s.k,rearm.after,collecting,v]:
    site=rearm_site(d,base)
    exact=roster_owner(site,d.j.desk,d.j.start,0,d.items,batch,v,here)
    apart=rearm_apart(d,base,r.apart)
    owner=link_now(site,g,d.counts,rearm.after,d.j.s.k.node(v),0,Link(At(v,0)),rearm.kept,
        node_free(site,d.j.s.k.node(v),apart,index_of(site,apart,v,exact.left)),exact.right)
    state=state_now(site,g,d.counts,rearm.after,v,rearm.kept,exact.left)
    return TargetMissing(r.index,exact.left,active,word,running,g(v),owner,state,zero)


def actual_ready_inline_keeps_reached(d:Deal,r:Ready[d],initial:Memory,held:Fn[Nat,Bool],flags:Fn[Nat,Flags],fuel:Nat,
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
        v:Nat,here:Eq[listed(v,d.items),True],reached:Eq[seen(d.g(v)),True],active:Int,
        word:Eq[cell(rearm.after,Global(collecting),0),Count(active)],running:Eq[active==nonneg(0),False],
        wr:Nat,prior:Eq[rearm.after.heap(wr)(16),Link(At(v,0))],target_frame:Eq[d.m.heap(wr)(16),cleared.heap(wr)(16)])->Eq[
            d.m.heap(wr)(16),Link(At(v,0))]:
    late=actual_late_walk_frame(d.j.s.w,d.j.s.k,collecting,late_head,rows,rearm.after,head,cleared,d.m,head_word,chain,history,physical,spare,aux,observed,auxiliary_frame)
    site=rearm_site(d,verdict.after)
    live=roster_owner(site,d.j.desk,d.j.start,0,d.items,batch,v,here).left
    turned_flags=over(rearmed,verdict.g,d.items)
    rearm_run=collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))
    late_run=late_walk_program(d.j.s.w,rearm.after,collecting,late_head,spare+suc(chain_length(rows)),aux)
    marked=trans(seen_at_late_input(d,r,verdict.after,turned_flags,rearm_run,rearm,late_run,late,Refl(),v,live),reached)
    zero=recheck_member_no_weak(d.j.s,initial,d.j.desk,d.j.start,d.items,graph(d.refs,d.items,d.others),d.counts,held,d.rooted,d.finalized,flags,fuel,verdict,v,here)
    missing=ready_miss_physical(d,r,verdict.after,turned_flags,batch,rearm_run,rearm,v,here,collecting,active,word,running,
        inline_reached_no_weak(verdict.g,d.items,v,zero,marked))
    return trans(target_frame,actual_late_keeps_reachable(d.j.s.w,d.j.s.k,collecting,rows,rearm.after,cleared,history,physical,v,missing,wr,prior))


def actual_ready_raw_keeps_reached(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],
        batch:Spread[rearm_site(d,base),d.j.desk,d.j.start,0,d.items],
        rearm:Went[rearm_site(d,base),over(raw_rearmed,g,d.items),d.counts,
            rearm_raw_weak_candidates_loop1(fuel_of(d),d.j.s.w,base,At(d.j.desk,d.j.start),nonneg(length(d.items)),nonneg(0))],
        collecting:Nat,late_head:Nat,head:Ptr,rows:list[Nat],cleared:Memory,
        head_word:Eq[cell(rearm.after,Global(late_head),0),Link(head)],chain:ChainWords[rearm.after,head,rows],
        history:Queries[d.j.s.w,collecting,rows,rearm.after,cleared],physical:WeakCells[d.j.s.k,rows],spare:Nat,
        aux:Fn[Memory,Out[Unit]],observed:Eq[aux(cleared),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],Eq[d.m.heap(b)(o),cleared.heap(b)(o)]]]],
        v:Nat,here:Eq[listed(v,d.items),True],reached:Eq[seen(d.g(v)),True],active:Int,
        word:Eq[cell(rearm.after,Global(collecting),0),Count(active)],running:Eq[active==nonneg(0),False],
        wr:Nat,prior:Eq[rearm.after.heap(wr)(16),Link(At(v,0))],target_frame:Eq[d.m.heap(wr)(16),cleared.heap(wr)(16)])->Eq[
            d.m.heap(wr)(16),Link(At(v,0))]:
    late=actual_late_walk_frame(d.j.s.w,d.j.s.k,collecting,late_head,rows,rearm.after,head,cleared,d.m,head_word,chain,history,physical,spare,aux,observed,auxiliary_frame)
    site=rearm_site(d,base)
    live=roster_owner(site,d.j.desk,d.j.start,0,d.items,batch,v,here).left
    turned_flags=over(raw_rearmed,g,d.items)
    rearm_run=rearm_raw_weak_candidates_loop1(fuel_of(d),d.j.s.w,base,At(d.j.desk,d.j.start),nonneg(length(d.items)),nonneg(0))
    late_run=late_walk_program(d.j.s.w,rearm.after,collecting,late_head,spare+suc(chain_length(rows)),aux)
    marked=trans(seen_at_late_input(d,r,base,turned_flags,rearm_run,rearm,late_run,late,Refl(),v,live),reached)
    missing=ready_miss_physical(d,r,base,turned_flags,batch,rearm_run,rearm,v,here,collecting,active,word,running,
        raw_reached_no_weak(g,d.items,v,here,marked))
    return trans(target_frame,actual_late_keeps_reachable(d.j.s.w,d.j.s.k,collecting,rows,rearm.after,cleared,history,physical,v,missing,wr,prior))
