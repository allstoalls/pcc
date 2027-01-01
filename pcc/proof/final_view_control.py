"""Join the actual conditional preparation to the physical disposal tail.

The scalar interface still requires each resolved payload's actual source
call equality. This theorem does not infer arbitrary callback-state heap
realization from an object name.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Int,Bool,Fn,Pi,Type,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,Tt,Unit,List,trans,cong,sym,subst,Both
from pcc.proof.memory import Memory,Flags,Bits,Ptr,At,Done,Out,bind
from pcc.proof.collector_refinement import Indexed,covered
from pcc.proof.collector_ground import Kept,node_is_node
from pcc.proof.collector_hold import Went,over
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_batch import length
from pcc.proof.collector_dispose import Deal,Retired,after,run_of,disposes_batch
from pcc.proof.collector_end_to_end import Prepared,complete_ready,rebase_hold,transport_marks,marks_from_late_frame,node_word,subsequent,rearm_site
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_progress import seen,covered_stays
from pcc.proof.collector_safety import Marked
from pcc.proof.buffer_lease_physical_trace import actual_batch_edges
from pcc.proof.raw_weak_rearm import raw_rearmed,raw_rearm_roster,raw_candidate_for_member,weak_bit
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates
from pcc.proof.positive_export_admission import AdmissionEvent,classify
from pcc.proof.positive_export_admission_source import retain_exported_views
from pcc.proof.positive_export_overlay import Overlay,retained_root,joined_admission
from pcc.proof.view_prepare_frame_source import PrepRow
from pcc.proof.final_view_prepare_source import prepare_memoryview_exports
from pcc.proof.final_view_prepare import no_candidates,dead_candidates,retained_candidates
from pcc.proof.final_view_selection import SelectionTrace,trace_executes,actual_selection_nodes
from pcc.proof.late_weakref import Late,late_program

class Control[d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory](Data):pass

@dataclass(frozen=True)
class NoViews[d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]]](Control[d,fuel,events,middle,g,prepare,middle]):
    zero:Eq[classify(events,False,False),nonneg(0)]
    kept:Kept[rearm_site(d,middle),g,d.counts,middle]
    weak:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[weak_bit(g(v)),unmarked(g(v))]]]

@dataclass(frozen=True)
class DeadViews[d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory](Control[d,fuel,events,middle,g,prepare,ending]):
    positive:Eq[classify(events,False,False),nonneg(1)]
    kept:Kept[rearm_site(d,middle),g,d.counts,middle]
    weak:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[weak_bit(g(v)),unmarked(g(v))]]]
    rows:List[PrepRow]
    selection:SelectionTrace[d.j.s.k,d.j.s.w,middle,d.j.desk,d.j.start,0,length(d.items),fuel,prepare,rows,ending]

@dataclass(frozen=True)
class RetainedViews[d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory](Control[d,fuel,events,middle,g,prepare,ending]):
    negative:Eq[classify(events,False,False),nonneg(0)-nonneg(1)]
    rearm:Went[rearm_site(d,middle),over(lambda f:raw_rearmed(f),g,d.items),d.counts,
        rearm_raw_weak_candidates(fuel,d.j.s.w,middle,At(d.j.desk,d.j.start),nonneg(length(d.items)))]
    rows:List[PrepRow]
    selection:SelectionTrace[d.j.s.k,d.j.s.w,rearm.after,d.j.desk,d.j.start,0,length(d.items),fuel,prepare,rows,ending]

def control_memory(d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending])->Memory:
    match control:
        case NoViews(_,_,_):return middle
        case DeadViews(_,_,_,_,_):return middle
        case RetainedViews(_,rearm,_,_):return rearm.after

def control_flags(d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending])->Fn[Nat,Flags]:
    match control:
        case NoViews(_,_,_):return g
        case DeadViews(_,_,_,_,_):return g
        case RetainedViews(_,_,_,_):return over(lambda f:raw_rearmed(f),g,d.items)

def control_kept(d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending])->Kept[
        rearm_site(d,middle),control_flags(d,fuel,events,middle,g,prepare,ending,control),d.counts,
        control_memory(d,fuel,events,middle,g,prepare,ending,control)]:
    match control:
        case NoViews(_,kept,_):return kept
        case DeadViews(_,kept,_,_,_):return kept
        case RetainedViews(_,rearm,_,_):return rearm.kept

def control_marks(d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending],v:Nat)->Eq[
        seen(control_flags(d,fuel,events,middle,g,prepare,ending,control)(v)),seen(g(v))]:
    match control:
        case NoViews(_,_,_):return Refl()
        case DeadViews(_,_,_,_,_):return Refl()
        case RetainedViews(_,_,_,_):return raw_rearm_roster(g,d.items,v)

def unmarked_seen(f:Flags)->Eq[unmarked(f),not seen(f)]:
    match f:
        case Bits(True,_,_,_,_,_,_):return Refl()
        case Bits(False,_,_,_,_,_,_):return Refl()

def control_weak_candidates(d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending],
        v:Nat,here:Eq[listed(v,d.items),True])->Eq[
        weak_bit(control_flags(d,fuel,events,middle,g,prepare,ending,control)(v)),
        unmarked(control_flags(d,fuel,events,middle,g,prepare,ending,control)(v))]:
    match control:
        case NoViews(_,_,weak):return weak(v)(here)
        case DeadViews(_,_,weak,_,_):return weak(v)(here)
        case RetainedViews(_,_,_,_):
            earlier=over(lambda f:raw_rearmed(f),g,d.items)(v)
            return trans(raw_candidate_for_member(g,d.items,v,here),trans(unmarked_seen(g(v)),
                trans(cong(lambda mark:not mark,sym(raw_rearm_roster(g,d.items,v))),sym(unmarked_seen(earlier)))))

def control_frame(d:Deal,fuel:Nat,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending],
        index:Indexed[d.j.s.w,d.j.s.k])->Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[
        ending.heap(d.j.s.k.node(v))(16),control_memory(d,fuel,events,middle,g,prepare,ending,control).heap(d.j.s.k.node(v))(16)]]]:
    match control:
        case NoViews(_,_,_):return lambda v:lambda _:Refl()
        case DeadViews(_,_,_,rows,selection):
            return actual_selection_nodes(d.j.s.k,d.j.s.w,index,middle,d.j.desk,d.j.start,length(d.items),fuel,
                prepare,rows,ending,selection)
        case RetainedViews(_,rearm,rows,selection):
            return actual_selection_nodes(d.j.s.k,d.j.s.w,index,rearm.after,d.j.desk,d.j.start,length(d.items),fuel,
                prepare,rows,ending,selection)

def control_executes(d:Deal,fuel:Nat,m:Memory,events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending],
        admission:Eq[retain_exported_views(fuel,d.j.s.w,m,At(d.j.desk,d.j.start),nonneg(length(d.items))),
            Done(middle,classify(events,False,False))])->Eq[
        prepare_memoryview_exports(fuel,d.j.s.w,m,At(d.j.desk,d.j.start),nonneg(length(d.items)),prepare),Done(ending,Tt())]:
    match control:
        case NoViews(zero,_,_):
            return no_candidates(fuel,d.j.s.w,m,d.j.desk,d.j.start,length(d.items),prepare,middle,
                trans(admission,cong(lambda r:Done(middle,r),zero)))
        case DeadViews(positive,_,_,rows,selection):
            return dead_candidates(fuel,d.j.s.w,m,d.j.desk,d.j.start,length(d.items),prepare,middle,ending,
                trans(admission,cong(lambda r:Done(middle,r),positive)),
                trace_executes(d.j.s.k,d.j.s.w,middle,d.j.desk,d.j.start,0,length(d.items),fuel,prepare,rows,ending,selection))
        case RetainedViews(negative,rearm,rows,selection):
            return retained_candidates(fuel,d.j.s.w,m,d.j.desk,d.j.start,length(d.items),prepare,middle,rearm.after,ending,
                trans(admission,cong(lambda r:Done(middle,r),negative)),rearm.ended,
                trace_executes(d.j.s.k,d.j.s.w,rearm.after,d.j.desk,d.j.start,0,length(d.items),fuel,prepare,rows,ending,selection))

def final_program(d:Deal,fuel:Nat,m:Memory,prepare:Fn[Memory,Ptr,Out[Unit]],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]])->Out[Unit]:
    return bind(prepare_memoryview_exports(fuel,d.j.s.w,m,At(d.j.desk,d.j.start),nonneg(length(d.items)),prepare),
        lambda next:lambda _:bind(late_program(next,weak_rows,hit,aux),lambda ready:lambda _:subsequent(d,ready)))

def physical_final_disposal(d:Deal,fuel:Nat,m:Memory,origin:Memory,left:Fn[Nat,Int],events:List[AdmissionEvent],
        middle:Memory,f:Fn[Nat,Flags],g:Fn[Nat,Flags],
        overlay:Overlay[d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,d.j.desk,d.j.start,0,length(d.items),fuel,m,nonneg(0),events,f,middle,g],
        held:Fn[Nat,Bool],oldroot:Fn[Nat,Bool],
        original:Marked[lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,oldroot,d.finalized,lambda v:seen(f(v))],
        root_same:Eq[lambda v:oldroot(v) or retained_root(events,v),d.rooted],
        cover:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[covered(d.j.s.k,d.active,f,v),True]]],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]],late:Late[d.j.s.k,ending,late_program(ending,weak_rows,hit,aux)],
        same_memory:Eq[late.after,d.m],tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],
        prep:Prepared[d])->Retired[d.j,d.g,d.items,after(d),final_program(d,fuel,m,prepare,weak_rows,hit,aux)]:
    match joined_admission(d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,d.j.desk,d.j.start,length(d.items),fuel,m,events,f,middle,g,
            overlay,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,oldroot,d.finalized,original,
            cover,actual_batch_edges(d.refs,d.items,d.others,prep.none)):
        case Both(admission,marked):
            checked=subst(lambda root:Marked[lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
                root,d.finalized,lambda v:seen(g(v))],root_same,marked)
            frame:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],
                Eq[d.m.heap(d.j.s.k.node(v))(16),control_memory(d,fuel,events,middle,g,prepare,ending,control).heap(d.j.s.k.node(v))(16)]]]=(
                lambda v:lambda live:trans(cong(lambda mem:node_word(mem,d.j.s.k.node(v)),sym(same_memory)),
                    trans(late.nodes(d.j.s.k.node(v))(16)(node_is_node(prep.index,v,live)),
                        control_frame(d,fuel,events,middle,g,prepare,ending,control,prep.index)(v)(live))))
            marks=transport_marks(d,held,g,checked,lambda v:lambda here:sym(trans(
                marks_from_late_frame(d,middle,control_flags(d,fuel,events,middle,g,prepare,ending,control),
                    control_memory(d,fuel,events,middle,g,prepare,ending,control),
                    control_kept(d,fuel,events,middle,g,prepare,ending,control),prep,frame,tracked,v,here),
                control_marks(d,fuel,events,middle,g,prepare,ending,control,v))))
            result=disposes_batch(d,complete_ready(d,prep,rebase_hold(d,held,marks)))
            done=control_executes(d,fuel,m,events,middle,g,prepare,ending,control,admission)
            executed:Eq[final_program(d,fuel,m,prepare,weak_rows,hit,aux),run_of(d)]=trans(
                cong(lambda out:bind(out,lambda next:lambda _:bind(late_program(next,weak_rows,hit,aux),
                    lambda ready:lambda _:subsequent(d,ready))),done),
                cong(lambda out:bind(out,lambda next:lambda _:subsequent(d,next)),
                    trans(late.ended,cong(lambda mem:Done(mem,Tt()),same_memory))))
            return subst(lambda out:Retired[d.j,d.g,d.items,after(d),out],sym(executed),result)

# Start the final tail from the actual freshly checked post-callback
# verdict, including the earlier physical external-roster mark calls.
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_end_to_end import actual_recheck
from pcc.proof.buffer_lease_roster_source import Lease,external_seen
from pcc.proof.buffer_lease_physical_trace import RosterTrace,trace_augments_verdict,trace_growth
from pcc.proof.buffer_lease_disposal import RootAction,actions_of,run_root_actions,trace_executes as roster_executes

def roster_then_final(d:Deal,fuel:Nat,m:Memory,actions:List[RootAction],prepare:Fn[Memory,Ptr,Out[Unit]],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]])->Out[Unit]:
    return bind(run_root_actions(d.j.s.w,m,actions),lambda next:lambda _:final_program(d,fuel,next,prepare,weak_rows,hit,aux))

def actual_resource_tail_disposal(d:Deal,recheck_fuel:Nat,fuel:Nat,initial:Memory,left:Fn[Nat,Int],leases:List[Lease],
        base:Fn[Nat,Flags],held:Fn[Nat,Bool],oldroot:Fn[Nat,Bool],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
            oldroot,d.finalized,base,actual_recheck(d,recheck_fuel,initial)],
        scan_end:Memory,scan_flags:Fn[Nat,Flags],
        roster:RosterTrace[d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,leases,verdict.after,verdict.g,scan_end,scan_flags],
        events:List[AdmissionEvent],middle:Memory,g:Fn[Nat,Flags],
        overlay:Overlay[d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,d.j.desk,d.j.start,0,length(d.items),
            fuel,scan_end,nonneg(0),events,scan_flags,middle,g],
        root_same:Eq[lambda v:(oldroot(v) or external_seen(leases,v)) or retained_root(events,v),d.rooted],
        old_cover:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[covered(d.j.s.k,d.active,verdict.g,v),True]]],
        prepare:Fn[Memory,Ptr,Out[Unit]],ending:Memory,control:Control[d,fuel,events,middle,g,prepare,ending],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]],late:Late[d.j.s.k,ending,late_program(ending,weak_rows,hit,aux)],
        same_memory:Eq[late.after,d.m],tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],
        prep:Prepared[d])->Retired[d.j,d.g,d.items,after(d),bind(actual_recheck(d,recheck_fuel,initial),lambda m:lambda _:
            roster_then_final(d,fuel,m,actions_of(d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,leases,
                verdict.after,verdict.g,scan_end,scan_flags,roster),prepare,weak_rows,hit,aux))]:
    marked=trace_augments_verdict(d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,leases,verdict.after,verdict.g,
        scan_end,scan_flags,roster,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
        oldroot,d.finalized,verdict.done,old_cover,actual_batch_edges(d.refs,d.items,d.others,prep.none))
    growth=trace_growth(d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,leases,verdict.after,verdict.g,scan_end,scan_flags,roster)
    result=physical_final_disposal(d,fuel,scan_end,initial,left,events,middle,scan_flags,g,overlay,held,
        lambda v:oldroot(v) or external_seen(leases,v),marked,root_same,
        lambda v:lambda here:trans(covered_stays(d.j.s.k,d.active,verdict.g,scan_flags,growth,v),old_cover(v)(here)),
        prepare,ending,control,
        weak_rows,hit,aux,late,same_memory,tracked,prep)
    actions=actions_of(d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,leases,verdict.after,verdict.g,scan_end,scan_flags,roster)
    joined=trans(cong(lambda out:bind(out,lambda m:lambda _:roster_then_final(d,fuel,m,actions,prepare,weak_rows,hit,aux)),verdict.ended),
        cong(lambda out:bind(out,lambda m:lambda _:final_program(d,fuel,m,prepare,weak_rows,hit,aux)),
            roster_executes(d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,leases,verdict.after,verdict.g,scan_end,scan_flags,roster)))
    return subst(lambda out:Retired[d.j,d.g,d.items,after(d),out],sym(joined),result)

# In the no-rearm cases, the original kept/weak-candidate witnesses are
# transported through the proven unchanged memory and mark function. They
# need not be supplied a second time for the post-admission state.
from pcc.proof.prelude import And
from pcc.proof.positive_export_overlay import nonnegative_admission_frame

def weak_motive(d:Deal,labels:Fn[Nat,Flags])->Type:
    return Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[weak_bit(labels(v)),unmarked(labels(v))]]]

def preserved_inputs(d:Deal,fuel:Nat,m:Memory,origin:Memory,left:Fn[Nat,Int],events:List[AdmissionEvent],
        middle:Memory,f:Fn[Nat,Flags],g:Fn[Nat,Flags],
        overlay:Overlay[d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,d.j.desk,d.j.start,0,length(d.items),fuel,m,nonneg(0),events,f,middle,g],
        unchanged:Eq[classify(events,False,False)<nonneg(0),False],
        prior:Kept[rearm_site(d,m),f,d.counts,m],
        weak:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[weak_bit(f(v)),unmarked(f(v))]]])->And[
        Kept[rearm_site(d,middle),g,d.counts,middle],
        Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[weak_bit(g(v)),unmarked(g(v))]]]]:
    match nonnegative_admission_frame(d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,d.j.desk,d.j.start,length(d.items),
            fuel,m,events,f,middle,g,overlay,unchanged):
        case Both(same_memory,same_flags):
            kept=subst(lambda memory:Kept[rearm_site(d,memory),f,d.counts,memory],sym(same_memory),prior)
            return Both(subst(lambda labels:Kept[rearm_site(d,middle),labels,d.counts,middle],sym(same_flags),kept),
                subst(lambda labels:weak_motive(d,labels),sym(same_flags),weak))

def no_view_control(d:Deal,fuel:Nat,m:Memory,origin:Memory,left:Fn[Nat,Int],events:List[AdmissionEvent],
        middle:Memory,f:Fn[Nat,Flags],g:Fn[Nat,Flags],
        overlay:Overlay[d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,d.j.desk,d.j.start,0,length(d.items),fuel,m,nonneg(0),events,f,middle,g],
        prior:Kept[rearm_site(d,m),f,d.counts,m],weak:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[weak_bit(f(v)),unmarked(f(v))]]],
        zero:Eq[classify(events,False,False),nonneg(0)],prepare:Fn[Memory,Ptr,Out[Unit]])->Control[d,fuel,events,middle,g,prepare,middle]:
    unchanged:Eq[classify(events,False,False)<nonneg(0),False]=rewrite(zero,Refl())
    match preserved_inputs(d,fuel,m,origin,left,events,middle,f,g,overlay,unchanged,prior,weak):
        case Both(kept,exact):return NoViews(zero,kept,exact)

def dead_view_control(d:Deal,fuel:Nat,m:Memory,origin:Memory,left:Fn[Nat,Int],events:List[AdmissionEvent],
        middle:Memory,f:Fn[Nat,Flags],g:Fn[Nat,Flags],
        overlay:Overlay[d.j.s.w,d.j.s.k,d.active,d.refs,origin,left,d.j.desk,d.j.start,0,length(d.items),fuel,m,nonneg(0),events,f,middle,g],
        prior:Kept[rearm_site(d,m),f,d.counts,m],weak:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[weak_bit(f(v)),unmarked(f(v))]]],
        positive:Eq[classify(events,False,False),nonneg(1)],prepare:Fn[Memory,Ptr,Out[Unit]],rows:List[PrepRow],ending:Memory,
        selection:SelectionTrace[d.j.s.k,d.j.s.w,middle,d.j.desk,d.j.start,0,length(d.items),fuel,prepare,rows,ending])->Control[
        d,fuel,events,middle,g,prepare,ending]:
    unchanged:Eq[classify(events,False,False)<nonneg(0),False]=rewrite(positive,Refl())
    match preserved_inputs(d,fuel,m,origin,left,events,middle,f,g,overlay,unchanged,prior,weak):
        case Both(kept,exact):return DeadViews(positive,kept,exact,rows,selection)
