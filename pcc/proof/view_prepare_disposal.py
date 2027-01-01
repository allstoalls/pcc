"""Instantiate the resource-tail disposal composition's scalar frame.

The selected view rows must be the resolved actual successful suffix
after the last source mark/rearm, not a roster from before a callback.
Their exact scalar writes now supply the prior preparation memory and
node-word preservation premises. Final Prepared heap/hold/layout and
rows' source-to-heap selection/storage identity remain explicit.
"""
from __future__ import annotations
from pcc.proof.runtime import Fn,Pi,Nat,Int,Bool,nonneg
from pcc.proof.prelude import Eq,List,Refl,Unit
from pcc.proof.memory import Memory,Flags,Out,At,bind
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_refinement import covered
from pcc.proof.collector_end_to_end import actual_recheck,Prepared,rearm_site
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_dispose import Deal,Retired,after,fuel_of
from pcc.proof.collector_hold import Went,over
from pcc.proof.collector_batch import length
from pcc.proof.late_weakref import Late,late_program
from pcc.proof.buffer_lease_roster_source import Lease,external_seen
from pcc.proof.buffer_lease_physical_trace import RosterTrace
from pcc.proof.raw_weak_rearm import raw_rearmed
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates
from pcc.proof.buffer_lease_disposal import (
    actual_recheck_roster_disposal,actions_of,roster_rearm_late_dispose,
)
from pcc.proof.view_prepare_frame_source import PrepRow,prepare_rows
from pcc.proof.view_prepare_frame import PreparedRows,rows_execute,prepare_nodes

def disposal_with_scalar_frame(d:Deal,rows:List[Lease],initial:Memory,left:Fn[Nat,Int],fuel:Nat,
        base:Fn[Nat,Flags],held:Fn[Nat,Bool],oldroot:Fn[Nat,Bool],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
            oldroot,d.finalized,base,actual_recheck(d,fuel,initial)],
        scan_end:Memory,scan_flags:Fn[Nat,Flags],
        trace:RosterTrace[d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,rows,verdict.after,verdict.g,scan_end,scan_flags],
        root_same:Eq[lambda v:oldroot(v) or external_seen(rows,v),d.rooted],
        cover:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[covered(d.j.s.k,d.active,verdict.g,v),True]]],
        rearm:Went[rearm_site(d,scan_end),over(lambda f:raw_rearmed(f),scan_flags,d.items),d.counts,
            rearm_raw_weak_candidates(fuel_of(d),d.j.s.w,scan_end,At(d.j.desk,d.j.start),nonneg(length(d.items)))],
        scalar_rows:List[PrepRow],prepared_memory:Memory,
        preparation:PreparedRows[d.j.s.k,rearm.after,scalar_rows,prepared_memory],
        weak_rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]],
        late:Late[d.j.s.k,prepared_memory,late_program(prepared_memory,weak_rows,hit,aux)],
        same_memory:Eq[late.after,d.m],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],
        prep:Prepared[d])->Retired[
        d.j,d.g,d.items,after(d),bind(actual_recheck(d,fuel,initial),lambda m:lambda _:roster_rearm_late_dispose(d,m,
            actions_of(d.j.s.w,d.j.s.k,d.active,d.refs,initial,left,rows,verdict.after,verdict.g,scan_end,scan_flags,trace),
            weak_rows,hit,lambda next:prepare_rows(next,scalar_rows),aux))]:
    return actual_recheck_roster_disposal(d,rows,initial,left,fuel,base,held,oldroot,verdict,scan_end,scan_flags,trace,
        root_same,cover,rearm,lambda next:prepare_rows(next,scalar_rows),prepared_memory,
        rows_execute(d.j.s.k,rearm.after,scalar_rows,prepared_memory,preparation),
        prepare_nodes(d.j.s.w,d.j.s.k,prep.index,rearm.after,scalar_rows,prepared_memory,preparation),
        weak_rows,hit,aux,late,same_memory,tracked,prep)
