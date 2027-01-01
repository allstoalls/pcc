"""The actual source Judged witness feeds rearm and late record transport.

The source-recheck proof already returns an exact ending equation,
counts/marks and preserved words. Consume that witness generically
rather than repeatedly normalizing its entire constructive proof in
the dependent type of each later declaration.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,List,And,Both,trans,subst,Tt,Unit
from pcc.proof.memory import Memory,Out,Done,Flags,Count,At
from pcc.proof.collector_refinement import scratch_word,and_left_false
from pcc.proof.collector_ground import Parted,touched,Kept
from pcc.proof.collector_hold import Spread
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_dispose import Deal,fuel_of
from pcc.proof.collector_batch import length
from pcc.proof.collector_end_to_end import rearm_site,actual_recheck,rearm_initial_memory,actual_rearm
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.gc_rearm_after_recheck import early_job,preserved_rows
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,rows_from_records
from pcc.proof.gc_revalidated_batch_once import revalidated_objects
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_callback_late_rows_frames import DeskApart,after_rearm_rows
from pcc.proof.late_weakref import WeakCells
from pcc.proof.late_weakref_source import late_scan


def ready_from_observed(d:Deal,initial:Memory,held:Fn[Nat,Bool],base:Fn[Nat,Flags],fuel:Nat,
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        records:List[Record],same_items:Eq[revalidated_objects(records),d.items],early:RecordsWords[early_job(d,initial),0,records],
        desk_bound:Eq[d.j.desk<initial.next,True],desk_not_node:Eq[d.j.s.k.is_node(d.j.desk),False],
        node_bound:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.j.s.k.node(v)<initial.next,True]]],
        object_bound:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[v<initial.next,True]]],
        object_not_node:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.k.is_node(v),False]]],
        counts:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[initial.heap(v)(0),Count(nonneg(d.counts(v)))]]])->And[
        Kept[rearm_site(d,verdict.after),verdict.g,d.counts,verdict.after],
        Spread[rearm_site(d,verdict.after),d.j.desk,d.j.start,0,d.items]]:
    cells=preserved_rows(d,initial,verdict.after,0,revalidated_objects(records),rows_from_records(early_job(d,initial),0,records,early),
        desk_bound,desk_not_node,node_bound,verdict.kept_)
    counted:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[verdict.after.heap(v)(0),Count(nonneg(d.counts(v)))]]]=(lambda v:lambda live:
        trans(verdict.kept_(v)(0)(object_bound(v)(live))(and_left_false(d.j.s.k.is_node(v),False,object_not_node(v)(live))),counts(v)(live)))
    return Both(rearm_initial_memory(d,verdict.after,verdict.g,verdict.states,counted),
        subst(lambda xs:Spread[rearm_site(d,verdict.after),d.j.desk,d.j.start,0,xs],same_items,cells))


def late_rows_from_observed(d:Deal,records:List[Record],same_items:Eq[revalidated_objects(records),d.items],
        initial:Memory,held:Fn[Nat,Bool],base:Fn[Nat,Flags],fuel:Nat,
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        early_records:RecordsWords[early_job(d,initial),0,records],
        apart:Parted[d.j.s],untouched:Pi[Nat,lambda o:Eq[touched(d.j.s,d.j.desk,o),False]],
        desk_bound:Eq[d.j.desk<initial.next,True],desk_not_node:Eq[d.j.s.k.is_node(d.j.desk),False],
        node_bound:Pi[Nat,lambda q:Fn[Eq[d.j.s.k.tracked(q),True],Eq[d.j.s.k.node(q)<initial.next,True]]],
        object_bound:Pi[Nat,lambda q:Fn[Eq[d.j.s.thing(q),True],Eq[q<initial.next,True]]],
        object_not_node:Pi[Nat,lambda q:Fn[Eq[d.j.s.thing(q),True],Eq[d.j.s.k.is_node(q),False]]],
        early_counts:Pi[Nat,lambda q:Fn[Eq[d.j.s.thing(q),True],Eq[initial.heap(q)(0),Count(nonneg(d.counts(q)))]]],
        early:Memory,actual_end:Eq[collect_rearm(fuel_of(d),d.j.s.w,
            verdict.after,
            nonneg(length(d.items)),At(d.j.desk,d.j.start)),Done(early,Tt())],
        rows:list[Nat],hit:Fn[Nat,Bool],weak:WeakCells[d.j.s.k,rows],weak_desk:DeskApart[d.j.desk,rows],
        aux:Fn[Memory,Out[Unit]],aux_end:Eq[aux(late_scan(early,rows,hit)),Done(d.j.s.base,Tt())],
        auxiliary_desk:Pi[Nat,lambda o:Eq[d.j.s.base.heap(d.j.desk)(o),late_scan(early,rows,hit).heap(d.j.desk)(o)]],
        auxiliary_nodes:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],
            Eq[d.j.s.base.heap(b)(o),late_scan(early,rows,hit).heap(b)(o)]]]])->RecordsWords[d.j,0,records]:
    ready=ready_from_observed(d,initial,held,base,fuel,verdict,records,same_items,early_records,
        desk_bound,desk_not_node,node_bound,object_bound,object_not_node,early_counts)
    rearm=actual_rearm(d,verdict.g,verdict.after,apart,untouched,ready.right,ready.left)
    return after_rearm_rows(d,records,initial,early_records,apart,untouched,desk_bound,desk_not_node,node_bound,
        verdict.after,verdict.g,verdict.kept_,rearm,early,actual_end,rows,hit,weak,weak_desk,auxiliary_desk,auxiliary_nodes)
