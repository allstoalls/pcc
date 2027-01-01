"""Compose the actual corrected rearm with an observed early output image.

The late weak/resource phase starts from the physical rearm result.
An equality to the translated rearm loop, rather than evaluation of a
large proof term inside the next phase's type, identifies that image.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,Refl,Unit,Tt,List,Maybe,cong,sym,trans
from pcc.proof.memory import Memory,Flags,At,Out,Done,bind
from pcc.proof.collector_ground import Kept
from pcc.proof.collector_hold import Spread,Went,over,rearmed
from pcc.proof.collector_dispose import Deal,Retired,after,fuel_of
from pcc.proof.collector_batch import length,Recheck,held_flag,turned
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_runtime import Roots
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_safety import Marked
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.collector_end_to_end import Prepared,RecheckInput,source_recheck,rearm_site,actual_rearm,rechecked_disposal,actual_recheck,rearm_then_late,subsequent
from pcc.proof.late_weakref import WeakCells,late_frame,late_program
from pcc.proof.late_weakref_source import late_scan
from pcc.proof.runtime import Int


def output_memory(fallback:Memory,out:Out[Unit])->Memory:
    match out:
        case Done(m,_):return m
        case _:return fallback


def same_rearm_image(fallback:Memory,a:Memory,b:Memory,out:Out[Unit],
        first:Eq[out,Done(a,Tt())],second:Eq[out,Done(b,Tt())])->Eq[a,b]:
    return cong(lambda result:output_memory(fallback,result),trans(sym(first),second))


def finish_observed_rearm(d:Deal,fuel:Nat,initial:Memory,held:Fn[Nat,Bool],base:Fn[Nat,Flags],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        prep:Prepared[d],
        rearm:Went[rearm_site(d,verdict.after),over(lambda f:rearmed(f),verdict.g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        early:Memory,
        actual_end:Eq[collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start)),Done(early,Tt())],
        rows:list[Nat],hit:Fn[Nat,Bool],weak:WeakCells[d.j.s.k,rows],aux:Fn[Memory,Out[Unit]],
        auxiliary_ends:Eq[aux(late_scan(early,rows,hit)),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],
            Eq[d.m.heap(b)(o),late_scan(early,rows,hit).heap(b)(o)]]]],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]])->Retired[
        d.j,d.g,d.items,after(d),bind(actual_recheck(d,fuel,initial),lambda m:lambda _:bind(
            rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux)),lambda next:lambda _:subsequent(d,next)))]:
    same=same_rearm_image(initial,rearm.after,early,
        collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start)),rearm.ended,actual_end)
    match same:
        case Refl():
            late=late_frame(d.j.s.k,rearm.after,rows,hit,weak,aux,d.m,auxiliary_ends,auxiliary_frame)
            return rechecked_disposal(d,fuel,initial,held,base,verdict,rearm,rows,hit,aux,late,Refl(),tracked,prep)


def observed_rearm_retire(d:Deal,initial:Memory,flags:Fn[Nat,Flags],own:Fn[Nat,Flags],roots:Roots,left:Fn[Nat,Int],every:List[Nat],
        snapshot:RecheckInput[d,initial,flags,own,roots,left,every],prep:Prepared[d],
        kept:Kept[rearm_site(d,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after),
            source_recheck(d,initial,flags,own,roots,left,every,snapshot).g,d.counts,
            source_recheck(d,initial,flags,own,roots,left,every,snapshot).after],
        cells:Spread[rearm_site(d,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after),d.j.desk,d.j.start,0,d.items],
        early:Memory,
        actual_end:Eq[collect_rearm(fuel_of(d),d.j.s.w,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after,
            nonneg(length(d.items)),At(d.j.desk,d.j.start)),Done(early,Tt())],
        rows:list[Nat],hit:Fn[Nat,Bool],weak:WeakCells[d.j.s.k,rows],aux:Fn[Memory,Out[Unit]],
        auxiliary_ends:Eq[aux(late_scan(early,rows,hit)),Done(d.m,Tt())],
        auxiliary_frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],
            Eq[d.m.heap(b)(o),late_scan(early,rows,hit).heap(b)(o)]]]])->Retired[
        d.j,d.g,d.items,after(d),bind(actual_recheck(d,fuel_of(d),initial),lambda m:lambda _:bind(
            rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux)),lambda next:lambda _:subsequent(d,next)))]:
    verdict=source_recheck(d,initial,flags,own,roots,left,every,snapshot)
    rearm=actual_rearm(d,verdict.g,verdict.after,prep.apart,prep.desk,cells,kept)
    return finish_observed_rearm(d,fuel_of(d),initial,lambda v:held_flag(flags(v)),lambda v:turned(Recheck(),flags(v)),
        verdict,prep,rearm,early,actual_end,rows,hit,weak,aux,auxiliary_ends,auxiliary_frame,snapshot.tracked)
