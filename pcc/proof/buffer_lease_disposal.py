"""Bridge the final physical lease-mark trace into the real disposal loops.

The exact post-callback recheck, actual row-selected mark calls, rearm,
late weak frame and four disposal loops now compose in one source program.
The final Prepared witness must use the same post-resource-cut heap,
counts, roots, holds and disposal plan. In particular, this is the stable
mark-only tail *after* all graph-changing resource callbacks have been
revalidated. It does not reuse a verdict from before those callbacks.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Int,Bool,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Tt,Unit,cong,trans,sym,subst
from pcc.proof.memory import World,Memory,Flags,Out,At,Done,bind
from pcc.proof.collector_refinement import Layout,covered,step
from pcc.proof.collector_source import pcc_gc_cycle_mark_reachable
from pcc.proof.collector_progress import seen
from pcc.proof.buffer_lease_roster_source import Lease,Row,external_seen
from pcc.proof.buffer_lease_physical_trace import (
    RosterTrace,NoRows,SkipRow,SkipExternal,ApplyRow,CheckedStep,
    trace_augments_verdict,actual_batch_edges,
)

class RootAction(Data): pass
@dataclass(frozen=True)
class MarkRoot(RootAction):
    owner:Nat
    fuel:Nat

def actions_of(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g])->List[RootAction]:
    match rows,trace:
        case (Nil(),NoRows()):return Nil()
        case (Cons(row,rest),SkipRow(_,tail)):
            return actions_of(w,k,active,refs,origin,left,rest,m,f,after,g,tail)
        case (Cons(Row(address,owner,True,0),rest),SkipExternal(_,tail)):
            return actions_of(w,k,active,refs,origin,left,rest,m,f,after,g,tail)
        case (Cons(Row(address,owner,True,0),rest),ApplyRow(middle,mid,_,_,CheckedStep(fuel,_,_,_,_,_,_),tail)):
            return Cons(MarkRoot(owner,fuel),actions_of(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail))

def run_root_actions(w:World,m:Memory,actions:List[RootAction])->Out[Unit]:
    match actions:
        case Nil():return Done(m,Tt())
        case Cons(MarkRoot(owner,fuel),rest):
            return bind(pcc_gc_cycle_mark_reachable(fuel,w,m,At(owner,0)),
                lambda next:lambda _:run_root_actions(w,next,rest))

def trace_executes(w:World,k:Layout,active:Flags,refs:Fn[Nat,List[Nat]],origin:Memory,left:Fn[Nat,Int],
        rows:List[Lease],m:Memory,f:Fn[Nat,Flags],after:Memory,g:Fn[Nat,Flags],
        trace:RosterTrace[w,k,active,refs,origin,left,rows,m,f,after,g])->Eq[
        run_root_actions(w,m,actions_of(w,k,active,refs,origin,left,rows,m,f,after,g,trace)),Done(after,Tt())]:
    match rows,trace:
        case (Nil(),NoRows()):return Refl()
        case (Cons(row,rest),SkipRow(_,tail)):
            return trace_executes(w,k,active,refs,origin,left,rest,m,f,after,g,tail)
        case (Cons(Row(address,owner,True,0),rest),SkipExternal(_,tail)):
            return trace_executes(w,k,active,refs,origin,left,rest,m,f,after,g,tail)
        case (Cons(Row(address,owner,True,0),rest),ApplyRow(middle,mid,_,_,CheckedStep(fuel,ending,_,_,_,_,_),tail)):
            return trans(cong(lambda out:bind(out,lambda next:lambda _:run_root_actions(w,next,
                actions_of(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail))),ending),
                trace_executes(w,k,active,refs,origin,left,rest,middle,mid,after,g,tail))

# The existing stable-tail actual physical disposal theorem consumes an
# exact Prepared witness, not just a set of proposed dead objects.
from pcc.proof.collection import inside
from pcc.proof.collector_verdict import graph,listed
from pcc.proof.collector_safety import Marked
from pcc.proof.collector_dispose import Deal,Retired,after,fuel_of,run_of,disposes_batch
from pcc.proof.collector_end_to_end import (
    Prepared,complete_ready,rebase_hold,transport_marks,marks_from_late_frame,
    subsequent,node_word,actual_recheck,rearm_site,rearm_apart,rearm_desk,
)
from pcc.proof.collector_ground import node_is_node,Parted,Kept,touched
from pcc.proof.collector_hold import Went,Goes,Spread,over
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates
from pcc.proof.raw_weak_rearm import raw_rearmed,raw_rearm_roster,raw_rearms_batch
from pcc.proof.collector_batch import length
from pcc.proof.collector_recheck import Judged
from pcc.proof.memory import Cell
from pcc.proof.arithmetic import zero_add
from pcc.proof.late_weakref import Late,late_program

def actual_raw_rearm(d:Deal,g:Fn[Nat,Flags],m:Memory,apart:Parted[d.j.s],
        desk:Pi[Nat,lambda o:Eq[touched(d.j.s,d.j.desk,o),False]],
        cells:Spread[rearm_site(d,m),d.j.desk,d.j.start,0,d.items],
        kept:Kept[rearm_site(d,m),g,d.counts,m])->Went[rearm_site(d,m),over(lambda f:raw_rearmed(f),g,d.items),d.counts,
        rearm_raw_weak_candidates(fuel_of(d),d.j.s.w,m,At(d.j.desk,d.j.start),nonneg(length(d.items)))]:
    match raw_rearms_batch(rearm_site(d,m),g,d.counts,m,d.j.desk,d.j.start,0,length(d.items),d.items,d.spare,
            rearm_apart(d,m,apart),lambda o:rearm_desk(d,m,o,desk(o)),cells,kept,
            sym(zero_add(length(d.items)))):
        case Goes(next,ended,kept_):return Goes(next,step(ended,Refl()),kept_)

def raw_rearm_then_late(d:Deal,m:Memory,prepare_phase:Fn[Memory,Out[Unit]],
        late:Fn[Memory,Out[Unit]])->Out[Unit]:
    return bind(rearm_raw_weak_candidates(fuel_of(d),d.j.s.w,m,At(d.j.desk,d.j.start),nonneg(length(d.items))),
        lambda next:lambda _:bind(prepare_phase(next),lambda prepared:lambda _:late(prepared)))

def roster_rearm_late_dispose(d:Deal,m:Memory,actions:List[RootAction],weak_rows:list[Nat],hit:Fn[Nat,Bool],
        prepare_phase:Fn[Memory,Out[Unit]],aux:Fn[Memory,Out[Unit]])->Out[Unit]:
    return bind(run_root_actions(d.j.s.w,m,actions),lambda next:lambda _:
        bind(raw_rearm_then_late(d,next,prepare_phase,lambda settled:late_program(settled,weak_rows,hit,aux)),
            lambda ready:lambda _:subsequent(d,ready)))

def roster_physical_disposal(d:Deal,rows:List[Lease],origin:Memory,left:Fn[Nat,Int],
        start:Memory,base:Fn[Nat,Flags],scan_end:Memory,scan_flags:Fn[Nat,Flags],
        trace:RosterTrace[d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,rows,start,base,scan_end,scan_flags],
        held:Fn[Nat,Bool],oldroot:Fn[Nat,Bool],
        original:Marked[lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
            oldroot,d.finalized,lambda v:seen(base(v))],
        root_same:Eq[lambda v:oldroot(v) or external_seen(rows,v),d.rooted],
        cover:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[covered(d.j.s.k,d.active,base,v),True]]],
        rearm:Went[rearm_site(d,scan_end),over(lambda f:raw_rearmed(f),scan_flags,d.items),d.counts,
            rearm_raw_weak_candidates(fuel_of(d),d.j.s.w,scan_end,At(d.j.desk,d.j.start),nonneg(length(d.items)))],
        prepare_phase:Fn[Memory,Out[Unit]],prepared_memory:Memory,
        prepare_ends:Eq[prepare_phase(rearm.after),Done(prepared_memory,Tt())],
        prepare_nodes:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],
            Eq[prepared_memory.heap(d.j.s.k.node(v))(16),rearm.after.heap(d.j.s.k.node(v))(16)]]],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]],
        late:Late[d.j.s.k,prepared_memory,late_program(prepared_memory,weak_rows,hit,aux)],
        same_memory:Eq[late.after,d.m],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],
        prep:Prepared[d])->Retired[
        d.j,d.g,d.items,after(d),roster_rearm_late_dispose(d,start,
            actions_of(d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,rows,start,base,scan_end,scan_flags,trace),weak_rows,hit,prepare_phase,aux)]:
    augmented=trace_augments_verdict(d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,rows,start,base,scan_end,
        scan_flags,trace,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,oldroot,d.finalized,
        original,cover,actual_batch_edges(d.refs,d.items,d.others,prep.none))
    checked=subst(lambda root:Marked[lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
        root,d.finalized,lambda v:seen(scan_flags(v))],root_same,augmented)
    late_frame_:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],
        Eq[d.m.heap(d.j.s.k.node(v))(16),rearm.after.heap(d.j.s.k.node(v))(16)]]]=(
        lambda v:lambda live:trans(cong(lambda m:node_word(m,d.j.s.k.node(v)),sym(same_memory)),
            trans(late.nodes(d.j.s.k.node(v))(16)(node_is_node(prep.index,v,live)),prepare_nodes(v)(live))))
    marks=transport_marks(d,held,scan_flags,checked,lambda v:lambda here:sym(trans(
        marks_from_late_frame(d,scan_end,over(lambda f:raw_rearmed(f),scan_flags,d.items),rearm.after,rearm.kept,
            prep,late_frame_,tracked,v,here),raw_rearm_roster(scan_flags,d.items,v))))
    result=disposes_batch(d,complete_ready(d,prep,rebase_hold(d,held,marks)))
    through_rearm:Eq[raw_rearm_then_late(d,scan_end,prepare_phase,lambda next:late_program(next,weak_rows,hit,aux)),Done(d.m,Tt())]=trans(
        cong(lambda o:bind(o,lambda m:lambda _:bind(prepare_phase(m),
            lambda next:lambda _:late_program(next,weak_rows,hit,aux))),rearm.ended),
        trans(cong(lambda o:bind(o,lambda m:lambda _:late_program(m,weak_rows,hit,aux)),prepare_ends),
            trans(late.ended,cong(lambda m:Done(m,Tt()),same_memory))))
    ending:Eq[roster_rearm_late_dispose(d,start,
        actions_of(d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,rows,start,base,scan_end,scan_flags,trace),
        weak_rows,hit,prepare_phase,aux),run_of(d)]=trans(
            cong(lambda o:bind(o,lambda m:lambda _:bind(raw_rearm_then_late(d,m,prepare_phase,lambda next:late_program(next,weak_rows,hit,aux)),
               lambda next:lambda _:subsequent(d,next))),
               trace_executes(d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,rows,start,base,scan_end,scan_flags,trace)),
            cong(lambda o:bind(o,lambda m:lambda _:subsequent(d,m)),through_rearm))
    return subst(lambda o:Retired[d.j,d.g,d.items,after(d),o],sym(ending),result)

def actual_recheck_roster_disposal(d:Deal,rows:List[Lease],initial:Memory,left:Fn[Nat,Int],fuel:Nat,
        base:Fn[Nat,Flags],held:Fn[Nat,Bool],oldroot:Fn[Nat,Bool],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
            oldroot,d.finalized,base,actual_recheck(d,fuel,initial)],
        scan_end:Memory,scan_flags:Fn[Nat,Flags],
        trace:RosterTrace[d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,rows,verdict.after,verdict.g,scan_end,scan_flags],
        root_same:Eq[lambda v:oldroot(v) or external_seen(rows,v),d.rooted],
        cover:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[covered(d.j.s.k,d.active,verdict.g,v),True]]],
        rearm:Went[rearm_site(d,scan_end),over(lambda f:raw_rearmed(f),scan_flags,d.items),d.counts,
            rearm_raw_weak_candidates(fuel_of(d),d.j.s.w,scan_end,At(d.j.desk,d.j.start),nonneg(length(d.items)))],
        prepare_phase:Fn[Memory,Out[Unit]],prepared_memory:Memory,
        prepare_ends:Eq[prepare_phase(rearm.after),Done(prepared_memory,Tt())],
        prepare_nodes:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],
            Eq[prepared_memory.heap(d.j.s.k.node(v))(16),rearm.after.heap(d.j.s.k.node(v))(16)]]],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]],
        late:Late[d.j.s.k,prepared_memory,late_program(prepared_memory,weak_rows,hit,aux)],
        same_memory:Eq[late.after,d.m],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],
        prep:Prepared[d])->Retired[
        d.j,d.g,d.items,after(d),bind(actual_recheck(d,fuel,initial),lambda m:lambda _:roster_rearm_late_dispose(d,m,
            actions_of(d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,rows,verdict.after,verdict.g,scan_end,scan_flags,trace),
            weak_rows,hit,prepare_phase,aux))]:
    result=roster_physical_disposal(d,rows,initial,left,verdict.after,verdict.g,scan_end,scan_flags,trace,held,oldroot,
        verdict.done,root_same,cover,rearm,prepare_phase,prepared_memory,prepare_ends,prepare_nodes,weak_rows,hit,aux,late,same_memory,tracked,prep)
    ending=cong(lambda o:bind(o,lambda m:lambda _:roster_rearm_late_dispose(d,m,
        actions_of(d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,rows,verdict.after,verdict.g,scan_end,scan_flags,trace),
        weak_rows,hit,prepare_phase,aux)),verdict.ended)
    return subst(lambda o:Retired[d.j,d.g,d.items,after(d),o],sym(ending),result)
