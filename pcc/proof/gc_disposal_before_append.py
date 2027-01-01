"""The clear/free cut before the actual callback-record append.

The production collector appends dropped holds before resuming the world
and freeing its retired node blocks. Expose the logical source projection
at that earlier cut rather than commuting the append and the later drain.
Deferred last-owner records are a separate physical header overlay.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Int,Pi,Fn,Data,nonneg
from pcc.proof.prelude import Eq,And,Both,Tt,Unit,trans,cong
from pcc.proof.memory import Memory,Out,At,Done,Gone,Count,bind
from pcc.proof.collector_dispose import Deal,Ready,fuel_of,remains,twice_less,clear_stage,free_stage,loop_clear,loop_free,final_freed
from pcc.proof.collector_disposal_source import collect_clear,collect_free
from pcc.proof.collector_batch import length
from pcc.proof.collector_settle import left_of
from pcc.proof.collector_plan import nodes_of
from pcc.proof.collector_clear import Clears
from pcc.proof.collector_free import Sweeps,Named,ahead
from pcc.proof.collector_refinement import step
from pcc.proof.arithmetic import band_left,band_right,not_true
from pcc.proof.gc_rechecked_ready_prefix import ReadySource


def result_counts(d:Deal)->And[Int,Int]:
    return Both(nonneg(ahead(0,nodes_of(d.j.s.k,d.j.freed,d.items))),nonneg(ahead(0,left_of(d.j.freed,d.items))))


def clear_free_at(d:Deal,m:Memory)->Out[And[Int,Int]]:
    return bind(collect_clear(fuel_of(d),d.j.s.w,m,nonneg(length(d.items)),At(d.j.desk,d.j.start)),
        lambda next:lambda _:collect_free(fuel_of(d),d.j.s.w,next,nonneg(0),nonneg(length(d.items)),
            At(d.j.desk,d.j.start),nonneg(0),At(d.j.bag,0)))


class BeforeAppend[d:Deal](Data):pass


@dataclass(frozen=True)
class AtAppend[d:Deal](BeforeAppend[d]):
    memory:Memory
    ended:Eq[clear_free_at(d,d.m),Done(memory,result_counts(d))]
    survivors:Named[memory,d.j.bag,0,0,left_of(d.j.freed,d.items)]
    nodes:Named[memory,d.j.desk,d.j.start,0,nodes_of(d.j.s.k,d.j.freed,d.items)]
    counted:Pi[Nat,lambda v:Fn[Eq[remains(d.j.s.thing,d.j.freed,v),True],
        Eq[memory.heap(v)(0),Count(nonneg(twice_less(d)(v)))]]]
    freed:Pi[Nat,lambda v:Pi[Nat,lambda o:Fn[Eq[d.j.freed(v),True],Eq[memory.heap(v)(o),Gone()]]]]


def actual_before_append(d:Deal,ready:Ready[d])->BeforeAppend[d]:
    match clear_stage(d,ready):
        case Clears(m1,one,kept):
            match free_stage(d,ready,m1,kept):
                case Sweeps(m2,two,standing,_,_,nodes,survivors):
                    clear=loop_clear(fuel_of(d),d.j.s.w,d.m,nonneg(length(d.items)),At(d.j.desk,d.j.start),m1,one)
                    free=loop_free(fuel_of(d),d.j.s.w,m1,nonneg(length(d.items)),At(d.j.desk,d.j.start),
                        At(d.j.bag,0),m2,result_counts(d),two)
                    return AtAppend(m2,step(clear,free),survivors,nodes,
                        lambda v:lambda yes:standing.counted(v)(band_left(d.j.s.thing(v),not d.j.freed(v),yes))(
                            trans(final_freed(d,ready,v),not_true(d.j.freed(v),band_right(d.j.s.thing(v),not d.j.freed(v),yes)))),
                        lambda v:lambda o:lambda gone:standing.ended(v)(o)(trans(final_freed(d,ready,v),gone)))


class SourceAppend[d:Deal,out:Out[Unit]](Data):pass


@dataclass(frozen=True)
class ReadyAppend[d:Deal,out:Out[Unit]](SourceAppend[d,out]):
    cut:BeforeAppend[d]
    ending:Eq[bind(out,lambda m:lambda _:clear_free_at(d,m)),Done(cut.memory,result_counts(d))]


def observed_before_append(d:Deal,out:Out[Unit],entry:ReadySource[d,out])->SourceAppend[d,out]:
    cut=actual_before_append(d,entry.ready)
    return ReadyAppend(cut,trans(cong(lambda source:bind(source,lambda m:lambda _:clear_free_at(d,m)),entry.ended),cut.ended))
