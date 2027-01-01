"""The actual clear/free/drain prefix produces the survivor release array.

The ordinary four-loop theorem previously exposed only the final
normal release image. The callback path appends dropped record holds
before that last release. This prefix witness derives its exact source
memory, array words and pre-release object counts from the same
clear/free/drain execution, not an independently assumed snapshot.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Data,nonneg
from pcc.proof.prelude import Eq,And,Both,Tt,Unit,Refl,trans
from pcc.proof.memory import Memory,Out,At,Done,Gone,Link,Null,bind
from pcc.proof.collector_refinement import step,and_left_false,both_false
from pcc.proof.collector_batch import length
from pcc.proof.collector_settle import left_of,Once
from pcc.proof.collector_disposal_source import collect_clear,collect_free,collect_drain
from pcc.proof.collector_clear import Clears,cut
from pcc.proof.collector_yard import Standing
from pcc.proof.collector_plan import yard
from pcc.proof.collector_ground import Kept,touched
from pcc.proof.collector_free import Sweeps,Named
from pcc.proof.collector_finish import Drains,Owed,Owes,All,Wiped
from pcc.proof.collector_dispose import (
    Deal,Ready,Retired,after,run_of,remains,twice_less,fuel_of,clear_stage,free_stage,drain_stage,
    stage_four,release_stage,count_kept,named_after,bag_stays,left_things,loop_clear,loop_free,loop_drain,
    ahead,nodes_of,empty_nodes,final_freed,final_things,thing_stays,base_word,now,once_less,
)
from pcc.proof.gc_disposal_slot_post_clear import cleared_slot


def prefix_run(d:Deal)->Out[Unit]:
    return bind(collect_clear(fuel_of(d),d.j.s.w,d.m,nonneg(length(d.items)),At(d.j.desk,d.j.start)),
        lambda m:lambda _:bind(collect_free(fuel_of(d),d.j.s.w,m,nonneg(0),nonneg(length(d.items)),
            At(d.j.desk,d.j.start),nonneg(0),At(d.j.bag,0)),lambda next:lambda counts:
                collect_drain(fuel_of(d),d.j.s.w,next,counts.left,At(d.j.desk,d.j.start))))


class BeforeRelease[d:Deal](Data):pass


@dataclass(frozen=True)
class Prefix[d:Deal](BeforeRelease[d]):
    memory:Memory
    ended:Eq[prefix_run(d),Done(memory,Tt())]
    named:Named[memory,d.j.bag,0,0,left_of(d.j.freed,d.items)]
    owed:Owed[lambda v:remains(d.j.s.thing,d.j.freed,v),memory,twice_less(d),memory]
    live:All(lambda v:remains(d.j.s.thing,d.j.freed,v),left_of(d.j.freed,d.items))
    freed:Pi[Nat,lambda v:Pi[Nat,lambda o:Fn[Eq[d.j.freed(v),True],Eq[memory.heap(v)(o),Gone()]]]]
    drained:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[empty_nodes(d)(b),True],Eq[memory.heap(b)(o),Gone()]]]]
    same:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
        Eq[d.j.freed(b),False],Eq[empty_nodes(d)(b),False],
        Eq[(d.j.s.thing(b) and o==0) or (b==d.j.desk or b==d.j.bag),False],
        Eq[touched(d.j.s,b,o),False],Eq[memory.heap(b)(o),d.j.s.base.heap(b)(o)]]]]
    cleared:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
        Eq[d.j.freed(b),False],Eq[empty_nodes(d)(b),False],
        Eq[(d.j.s.thing(b) and o==0) or (b==d.j.desk or b==d.j.bag),False],
        Eq[d.j.s.spot(b)(o),True],Eq[d.j.cleared(b)(o),True],Eq[memory.heap(b)(o),Link(Null())]]]]
    normal:Retired[d.j,d.g,d.items,after(d),run_of(d)]


def actual_prefix(d:Deal,r:Ready[d])->BeforeRelease[d]:
    match clear_stage(d,r):
        case Clears(m1,one,kept):
            match free_stage(d,r,m1,kept):
                case Sweeps(m2,two,standing,_,_,freed,held):
                    match drain_stage(d,r,m1,m2,kept,standing,freed):
                        case Drains(m3,three,wiped):
                            dead=ahead(0,nodes_of(d.j.s.k,d.j.freed,d.items))
                            survivors=ahead(0,left_of(d.j.freed,d.items))
                            clear=loop_clear(fuel_of(d),d.j.s.w,d.m,nonneg(length(d.items)),At(d.j.desk,d.j.start),m1,one)
                            free=loop_free(fuel_of(d),d.j.s.w,m1,nonneg(length(d.items)),At(d.j.desk,d.j.start),
                                At(d.j.bag,0),m2,Both(nonneg(dead),nonneg(survivors)),two)
                            drain=loop_drain(fuel_of(d),d.j.s.w,m2,nonneg(dead),At(d.j.desk,d.j.start),m3,three)
                            return Prefix(m3,step(clear,step(free,drain)),
                                named_after(m2, empty_nodes(d),m3,d.j.bag,0,0,left_of(d.j.freed,d.items),bag_stays(d,r),wiped,held),
                                Owes(lambda v:lambda e:count_kept(d,r,m1,m2,m3,standing,wiped,v,e),lambda b:lambda o:lambda e:Refl(),lambda x:Refl(),Refl()),
                                left_things(d.j,d.g,lambda _:False,0,d.items,d.final,r.plan),
                                lambda v:lambda o:lambda yes:trans(
                                    wiped.same(v)(o)(thing_stays(d,r,v,final_things(d,r,m1)(v)(trans(final_freed(d,r,v),yes)))),
                                    standing.ended(v)(o)(trans(final_freed(d,r,v),yes))),
                                wiped.ended,
                                lambda b:lambda o:lambda no:lambda no_node:lambda apart:lambda untouched:trans(
                                    wiped.same(b)(o)(no_node),trans(standing.same(b)(o)(both_false(
                                        d.final(b),(d.j.s.thing(b) and o==0) or (b==d.j.desk or b==d.j.bag),
                                        trans(final_freed(d,r,b),no),apart)),base_word(d,r,m1,kept,b,o,untouched))),
                                lambda b:lambda o:lambda live:lambda no_node:lambda apart:lambda slot:lambda done:
                                    cleared_slot(d,r,m1,m2,m3,kept,standing,wiped,b,o,live,no_node,apart,slot,done),
                                stage_four(d,r,m1,m2,m3,kept,standing,wiped,one,two,three,release_stage(d,r,m1,m2,m3,standing,wiped,held)))
