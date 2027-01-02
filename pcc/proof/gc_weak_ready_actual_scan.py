"""Actual per-row weak lookup/clear history feeds the rechecked Ready cut.

The stable callback branch no longer uses a free hit function for the
late-target stores. Its actual source query, physical target read and
current branch history determine the ending memory and preserved node
words. A final-dead Ready target is armed in that same input image and
absent from every physical row of the admitted late roster afterwards.
Complete real chain/order, auxiliary restoration and full Ready roster
admission remain explicit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,suc,nonneg
from pcc.proof.prelude import Eq,Refl,Unit,Tt,trans,sym,cong
from pcc.proof.memory import At,Global,Ptr,Flags,Count,Link,Memory,Out,Done,cell,bind
from pcc.proof.collector_batch import length
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_dispose import Deal,Ready,doomed,chosen,fuel_of
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_hold import Went,Spread,over,rearmed,node_free,index_of,link_now,state_now
from pcc.proof.collector_ground import node_is_node
from pcc.proof.collector_end_to_end import Prepared,actual_recheck,rearm_site,rearm_apart,rearm_then_late,marks_from_late_frame,transport_marks,rearm_roster,node_word,complete_ready,rebase_hold
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.late_weakref import WeakCells,Late
from pcc.proof.gc_rechecked_ready_prefix import ReadySource,SourceReady
from pcc.proof.gc_weak_candidate_roster import roster_owner,late_bit,inline_eligible,eligible
from pcc.proof.gc_weak_ready_roster import seen_at_late_input,ready_dead_seen
from pcc.proof.gc_late_candidate_rows import Queries,ArmedTarget,TargetArmed,late_query_program,actual_late_queries,actual_queries_target_absence,ChainWords,chain_length,late_walk_program,actual_late_walk_frame
from pcc.proof.gc_final_weak_target_absent import TerminalAbsent


def ready_late_program(d:Deal,fuel:Nat,initial:Memory,late_program:Fn[Memory,Out[Unit]])->Out[Unit]:
    return bind(actual_recheck(d,fuel,initial),lambda m:lambda _:rearm_then_late(d,m,late_program))


def ready_query_run(d:Deal,fuel:Nat,initial:Memory,collecting:Nat,rows:list[Nat],aux:Fn[Memory,Out[Unit]])->Out[Unit]:
    return ready_late_program(d,fuel,initial,lambda next:late_query_program(d.j.s.w,next,collecting,rows,aux))


def actual_ready_late_program(d:Deal,fuel:Nat,initial:Memory,held:Fn[Nat,Bool],base:Fn[Nat,Flags],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        rearm:Went[rearm_site(d,verdict.after),over(rearmed,verdict.g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        program:Fn[Memory,Out[Unit]],late:Late[d.j.s.k,rearm.after,program(rearm.after)],same:Eq[late.after,d.m],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],prep:Prepared[d])->ReadySource[
            d,ready_late_program(d,fuel,initial,program)]:
    frame:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.m.heap(d.j.s.k.node(v))(16),rearm.after.heap(d.j.s.k.node(v))(16)]]]=(
        lambda v:lambda live:trans(cong(lambda m:node_word(m,d.j.s.k.node(v)),sym(same)),late.nodes(d.j.s.k.node(v))(16)(node_is_node(prep.index,v,live))))
    marks=transport_marks(d,held,verdict.g,verdict.done,lambda v:lambda here:sym(trans(
        marks_from_late_frame(d,verdict.after,over(rearmed,verdict.g,d.items),rearm.after,rearm.kept,prep,frame,tracked,v,here),
        rearm_roster(verdict.g,d.items,v))))
    through_rearm:Eq[rearm_then_late(d,verdict.after,program),Done(d.m,Tt())]=trans(
        cong(lambda o:bind(o,lambda m:lambda _:program(m)),rearm.ended),trans(late.ended,cong(lambda m:Done(m,Tt()),same)))
    source:Eq[ready_late_program(d,fuel,initial,program),Done(d.m,Tt())]=trans(
        cong(lambda o:bind(o,lambda m:lambda _:rearm_then_late(d,m,program)),verdict.ended),through_rearm)
    return SourceReady(complete_ready(d,prep,rebase_hold(d,held,marks)),source)


def actual_query_ready(d:Deal,fuel:Nat,initial:Memory,held:Fn[Nat,Bool],base:Fn[Nat,Flags],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        rearm:Went[rearm_site(d,verdict.after),over(rearmed,verdict.g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        collecting:Nat,rows:list[Nat],cleared:Memory,history:Queries[d.j.s.w,collecting,rows,rearm.after,cleared],
        physical:WeakCells[d.j.s.k,rows],aux:Fn[Memory,Out[Unit]],observed:Eq[aux(cleared),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],Eq[d.m.heap(b)(o),cleared.heap(b)(o)]]]],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],prep:Prepared[d])->ReadySource[
            d,ready_query_run(d,fuel,initial,collecting,rows,aux)]:
    late=actual_late_queries(d.j.s.w,d.j.s.k,collecting,rows,rearm.after,cleared,d.m,history,physical,aux,observed,auxiliary_frame)
    return actual_ready_late_program(d,fuel,initial,held,base,verdict,rearm,lambda next:late_query_program(d.j.s.w,next,collecting,rows,aux),late,Refl(),tracked,prep)


def actual_walk_ready(d:Deal,fuel:Nat,initial:Memory,held:Fn[Nat,Bool],base:Fn[Nat,Flags],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        rearm:Went[rearm_site(d,verdict.after),over(rearmed,verdict.g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        collecting:Nat,late_head:Nat,head:Ptr,rows:list[Nat],cleared:Memory,
        head_word:Eq[cell(rearm.after,Global(late_head),0),Link(head)],chain:ChainWords[rearm.after,head,rows],
        history:Queries[d.j.s.w,collecting,rows,rearm.after,cleared],physical:WeakCells[d.j.s.k,rows],spare:Nat,
        aux:Fn[Memory,Out[Unit]],observed:Eq[aux(cleared),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],Eq[d.m.heap(b)(o),cleared.heap(b)(o)]]]],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],prep:Prepared[d])->ReadySource[
            d,ready_late_program(d,fuel,initial,lambda next:late_walk_program(d.j.s.w,next,collecting,late_head,spare+suc(chain_length(rows)),aux))]:
    late=actual_late_walk_frame(d.j.s.w,d.j.s.k,collecting,late_head,rows,rearm.after,head,cleared,d.m,head_word,chain,history,physical,spare,aux,observed,auxiliary_frame)
    return actual_ready_late_program(d,fuel,initial,held,base,verdict,rearm,
        lambda next:late_walk_program(d.j.s.w,next,collecting,late_head,spare+suc(chain_length(rows)),aux),late,Refl(),tracked,prep)


def armed_ready_death(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],change:Fn[Flags,Flags],sets:Pi[Flags,lambda f:Eq[eligible(change(f)),True]],
        rows:Spread[rearm_site(d,base),d.j.desk,d.j.start,0,d.items],out:Out[Unit],rearm:Went[rearm_site(d,base),over(change,g,d.items),d.counts,out],
        late_out:Out[Unit],late:Late[d.j.s.k,rearm.after,late_out],same:Eq[late.after,d.m],v:Nat,dead:Eq[doomed(d,v),True],
        collecting:Nat,active:Int,word:Eq[cell(rearm.after,Global(collecting),0),Count(active)],running:Eq[active==nonneg(0),False])->ArmedTarget[
            d.j.s.w,d.j.s.k,rearm.after,collecting,v]:
    here=chosen(d,v,dead)
    site=rearm_site(d,base)
    exact=roster_owner(site,d.j.desk,d.j.start,0,d.items,rows,v,here)
    flags=over(change,g,d.items)
    unseen=trans(seen_at_late_input(d,r,base,flags,out,rearm,late_out,late,same,v,exact.left),ready_dead_seen(d,v,dead))
    apart=rearm_apart(d,base,r.apart)
    owner=link_now(site,flags,d.counts,rearm.after,d.j.s.k.node(v),0,Link(At(v,0)),rearm.kept,
        node_free(site,d.j.s.k.node(v),apart,index_of(site,apart,v,exact.left)),exact.right)
    state=state_now(site,flags,d.counts,rearm.after,v,rearm.kept,exact.left)
    return TargetArmed(r.index,exact.left,active,word,running,flags(v),owner,state,late_bit(g,d.items,change,sets,v,here,unseen))


def actual_ready_queries_absent(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],
        batch:Spread[rearm_site(d,base),d.j.desk,d.j.start,0,d.items],
        rearm:Went[rearm_site(d,base),over(rearmed,g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,base,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        collecting:Nat,rows:list[Nat],cleared:Memory,history:Queries[d.j.s.w,collecting,rows,rearm.after,cleared],
        physical:WeakCells[d.j.s.k,rows],aux:Fn[Memory,Out[Unit]],observed:Eq[aux(cleared),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],Eq[d.m.heap(b)(o),cleared.heap(b)(o)]]]],
        v:Nat,dead:Eq[doomed(d,v),True],active:Int,word:Eq[cell(rearm.after,Global(collecting),0),Count(active)],running:Eq[active==nonneg(0),False])->TerminalAbsent(
            cleared,rows,v):
    late=actual_late_queries(d.j.s.w,d.j.s.k,collecting,rows,rearm.after,cleared,d.m,history,physical,aux,observed,auxiliary_frame)
    candidate=armed_ready_death(d,r,base,g,rearmed,inline_eligible,batch,
        collect_rearm(fuel_of(d),d.j.s.w,base,nonneg(length(d.items)),At(d.j.desk,d.j.start)),rearm,
        late_query_program(d.j.s.w,rearm.after,collecting,rows,aux),late,Refl(),v,dead,collecting,active,word,running)
    return actual_queries_target_absence(d.j.s.w,d.j.s.k,collecting,rows,rearm.after,cleared,history,physical,v,candidate).right


# Use the actual head/next walk (not merely its ordered-row projection) in
# the same Ready image that fixes the final mark. The observed restore
# must separately leave all cleared targets unchanged.
from pcc.proof.gc_final_weak_target_absent import absence_frame,mentions


def actual_ready_walk_absent(d:Deal,r:Ready[d],base:Memory,g:Fn[Nat,Flags],
        batch:Spread[rearm_site(d,base),d.j.desk,d.j.start,0,d.items],
        rearm:Went[rearm_site(d,base),over(rearmed,g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,base,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        collecting:Nat,late_head:Nat,head:Ptr,rows:list[Nat],cleared:Memory,
        head_word:Eq[cell(rearm.after,Global(late_head),0),Link(head)],chain:ChainWords[rearm.after,head,rows],
        history:Queries[d.j.s.w,collecting,rows,rearm.after,cleared],physical:WeakCells[d.j.s.k,rows],spare:Nat,
        aux:Fn[Memory,Out[Unit]],observed:Eq[aux(cleared),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],Eq[d.m.heap(b)(o),cleared.heap(b)(o)]]]],
        target_frame:Pi[Nat,lambda wr:Fn[Eq[mentions(rows,wr),True],Eq[d.m.heap(wr)(16),cleared.heap(wr)(16)]]],
        v:Nat,dead:Eq[doomed(d,v),True],active:Int,word:Eq[cell(rearm.after,Global(collecting),0),Count(active)],running:Eq[active==nonneg(0),False])->TerminalAbsent(
            d.m,rows,v):
    late=actual_late_walk_frame(d.j.s.w,d.j.s.k,collecting,late_head,rows,rearm.after,head,cleared,d.m,head_word,chain,history,physical,spare,aux,observed,auxiliary_frame)
    candidate=armed_ready_death(d,r,base,g,rearmed,inline_eligible,batch,
        collect_rearm(fuel_of(d),d.j.s.w,base,nonneg(length(d.items)),At(d.j.desk,d.j.start)),rearm,
        late_walk_program(d.j.s.w,rearm.after,collecting,late_head,spare+suc(chain_length(rows)),aux),late,Refl(),v,dead,collecting,active,word,running)
    absent=actual_queries_target_absence(d.j.s.w,d.j.s.k,collecting,rows,rearm.after,cleared,history,physical,v,candidate).right
    return absence_frame(cleared,d.m,rows,v,absent,target_frame)
