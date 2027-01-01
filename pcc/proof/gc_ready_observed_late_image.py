"""Transport late weak cleanup across equal actual rearm result images.

A real memory includes higher-order word maps, so its equality must be
transported explicitly, not eliminated by constructor unification.
The same source rearm ending equations identify the input memory for
the actual late scan and its admitted auxiliary node frame.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,Refl,Tt,Unit,sym,trans,cong
from pcc.proof.memory import Memory,Flags,Out,Done,At
from pcc.proof.collector_dispose import Deal,fuel_of
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_batch import length
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_end_to_end import Prepared,actual_recheck,rearm_site
from pcc.proof.collector_hold import Went,over,rearmed
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.late_weakref import WeakCells,late_frame
from pcc.proof.late_weakref_source import late_scan
from pcc.proof.gc_late_frame_equal_memory import late_equal_memory,same_ending_image
from pcc.proof.gc_rechecked_ready_prefix import ReadySource,ready_run,actual_ready


def observed_late_ready(d:Deal,fuel:Nat,initial:Memory,held:Fn[Nat,Bool],base:Fn[Nat,Flags],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        rearm:Went[rearm_site(d,verdict.after),over(lambda f:rearmed(f),verdict.g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        early:Memory,actual_end:Eq[collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start)),Done(early,Tt())],
        rows:list[Nat],hit:Fn[Nat,Bool],weak:WeakCells[d.j.s.k,rows],aux:Fn[Memory,Out[Unit]],
        auxiliary_ends:Eq[aux(late_scan(early,rows,hit)),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],Eq[d.m.heap(b)(o),late_scan(early,rows,hit).heap(b)(o)]]]],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],prepared:Prepared[d])->ReadySource[d,ready_run(d,fuel,initial,rows,hit,aux)]:
    same=same_ending_image(initial,rearm.after,early,
        collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start)),rearm.ended,actual_end)
    late=late_equal_memory(d.j.s.k,rearm.after,early,d.m,same,rows,hit,weak,aux,auxiliary_ends,auxiliary_frame)
    return actual_ready(d,fuel,initial,held,base,verdict,rearm,rows,hit,aux,late,Refl(),tracked,prepared)
