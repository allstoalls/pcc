"""Expose Ready at the actual recheck/rearm/late source boundary.

The previous rechecked_disposal theorem consumed the derived Ready
immediately with the ordinary release. Retain it instead: the real
callback path uses the same clear/free/drain prefix and then appends
dropped holds. The source prefix and the Ready witness come from the
same rechecked memory and mark verdict.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg
from pcc.proof.prelude import Eq,Unit,Tt,And,Both,cong,trans,sym
from pcc.proof.memory import Memory,Flags,At,Out,Done,bind
from pcc.proof.collector_batch import length
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_dispose import Deal,Ready,fuel_of
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_hold import Went,over,rearmed
from pcc.proof.collector_ground import node_is_node
from pcc.proof.collector_end_to_end import (
    Prepared,rearm_site,actual_recheck,rearm_then_late,marks_from_late_frame,transport_marks,rearm_roster,
    node_word,complete_ready,rebase_hold,
)
from pcc.proof.collector_disposal_source import collect_rearm,collect_clear,collect_free,collect_drain
from pcc.proof.late_weakref import Late,late_program
from pcc.proof.gc_disposal_pre_release import BeforeRelease,actual_prefix,prefix_run


def ready_run(d:Deal,fuel:Nat,initial:Memory,rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]])->Out[Unit]:
    return bind(actual_recheck(d,fuel,initial),lambda m:lambda _:rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux)))


class ReadySource[d:Deal,out:Out[Unit]](Data):pass


@dataclass(frozen=True)
class SourceReady[d:Deal,out:Out[Unit]](ReadySource[d,out]):
    ready:Ready[d]
    ended:Eq[out,Done(d.m,Tt())]


def actual_ready(d:Deal,fuel:Nat,initial:Memory,held:Fn[Nat,Bool],base:Fn[Nat,Flags],
        verdict:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        rearm:Went[rearm_site(d,verdict.after),over(lambda f:rearmed(f),verdict.g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        rows:list[Nat],hit:Fn[Nat,Bool],aux:Fn[Memory,Out[Unit]],
        late:Late[d.j.s.k,rearm.after,late_program(rearm.after,rows,hit,aux)],same_memory:Eq[late.after,d.m],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],
        prep:Prepared[d])->ReadySource[d,ready_run(d,fuel,initial,rows,hit,aux)]:
    late_frame_:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],
        Eq[d.m.heap(d.j.s.k.node(v))(16),rearm.after.heap(d.j.s.k.node(v))(16)]]]=(
            lambda v:lambda live:trans(cong(lambda m:node_word(m,d.j.s.k.node(v)),sym(same_memory)),
                late.nodes(d.j.s.k.node(v))(16)(node_is_node(prep.index,v,live))))
    marks=transport_marks(d,held,verdict.g,verdict.done,lambda v:lambda here:sym(trans(
        marks_from_late_frame(d,verdict.after,over(lambda f:rearmed(f),verdict.g,d.items),rearm.after,rearm.kept,
            prep,late_frame_,tracked,v,here),rearm_roster(verdict.g,d.items,v))))
    through_rearm:Eq[rearm_then_late(d,verdict.after,lambda next:late_program(next,rows,hit,aux)),Done(d.m,Tt())]=trans(
        cong(lambda o:bind(o,lambda m:lambda _:late_program(m,rows,hit,aux)),rearm.ended),
        trans(late.ended,cong(lambda m:Done(m,Tt()),same_memory)))
    source:Eq[ready_run(d,fuel,initial,rows,hit,aux),Done(d.m,Tt())]=trans(
        cong(lambda o:bind(o,lambda m:lambda _:rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux))),verdict.ended),
        through_rearm)
    return SourceReady(complete_ready(d,prep,rebase_hold(d,held,marks)),source)


def prefix_at(d:Deal,m:Memory)->Out[Unit]:
    return bind(collect_clear(fuel_of(d),d.j.s.w,m,nonneg(length(d.items)),At(d.j.desk,d.j.start)),
        lambda m:lambda _:bind(collect_free(fuel_of(d),d.j.s.w,m,nonneg(0),nonneg(length(d.items)),
            At(d.j.desk,d.j.start),nonneg(0),At(d.j.bag,0)),lambda next:lambda counts:
                collect_drain(fuel_of(d),d.j.s.w,next,counts.left,At(d.j.desk,d.j.start))))


class Front[d:Deal,out:Out[Unit]](Data):pass


@dataclass(frozen=True)
class FrontReady[d:Deal,out:Out[Unit]](Front[d,out]):
    prefix:BeforeRelease[d]
    ended:Eq[bind(out,lambda m:lambda _:prefix_at(d,m)),Done(prefix.memory,Tt())]


def actual_rechecked_prefix(d:Deal,out:Out[Unit],entry:ReadySource[d,out])->Front[d,out]:
    prefix=actual_prefix(d,entry.ready)
    ending:Eq[bind(out,lambda m:lambda _:prefix_at(d,m)),Done(prefix.memory,Tt())]=trans(
        cong(lambda source:bind(source,lambda m:lambda _:prefix_at(d,m)),entry.ended),prefix.ended)
    return FrontReady(prefix,ending)
