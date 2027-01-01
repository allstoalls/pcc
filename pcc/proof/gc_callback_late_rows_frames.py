"""Derive late disposal record words from the actual revalidated array.

The recheck and rearm mutate scratch/flags, not candidate array words
or node owners. Late weak-target clearing also preserves those words,
provided the private candidate array is disjoint from every weakref
cell. The auxiliary late phase must have the same source-proven frame.
A new callback requiring revalidation must instead supply a new run.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Bool,Int,Data,nonneg,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,trans,cong,sym
from pcc.proof.memory import Memory,Cell,At,Done,Out,Flags,Count
from pcc.proof.prelude import Unit,Tt
from pcc.proof.collection import Edge
from pcc.proof.collector_refinement import Reads,scratch_word,and_false,and_left_false
from pcc.proof.collector_ground import Parted,touched
from pcc.proof.collector_batch import length
from pcc.proof.collector_dispose import Deal,fuel_of
from pcc.proof.collector_runtime import Roots
from pcc.proof.collector_hold import node_free,index_of,Went,over,rearmed
from pcc.proof.collector_end_to_end import rearm_site,rearm_apart,rearm_desk
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.gc_rearm_after_recheck import early_job
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords
from pcc.proof.gc_record_word_frame import transport_records
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured
from pcc.proof.gc_revalidated_batch_once import revalidated_objects
from pcc.proof.collector_plan import Job
from pcc.proof.late_weakref import WeakCells,late_scan_preserves,one_preserves
from pcc.proof.late_weakref_source import late_scan,clear_target


class DeskApart[desk:Nat,rows:list[Nat]](Data):pass


@dataclass(frozen=True)
class DeskEnd[desk:Nat](DeskApart[desk,[]]):pass


@dataclass(frozen=True)
class DeskNext[desk:Nat,b:Nat,rest:list[Nat]](DeskApart[desk,[b,*rest]]):
    apart:Eq[desk==b,False]
    more:DeskApart[desk,rest]


def weak_desk_frame(m:Memory,rows:list[Nat],hit:Fn[Nat,Bool],desk:Nat,o:Nat,apart:DeskApart[desk,rows])->Eq[
        late_scan(m,rows,hit).heap(desk)(o),m.heap(desk)(o)]:
    match rows,apart:
        case [],DeskEnd():return Refl()
        case [b,*rest],DeskNext(separate,more):
            return trans(weak_desk_frame(clear_target(m,b,hit(b)),rest,hit,desk,o,more),
                one_preserves(m,b,hit(b),desk,o,separate))


def output_memory(fallback:Memory,out:Out[Unit])->Memory:
    match out:
        case Done(m,_):return m
        case _:return fallback


def same_rearm_image(fallback:Memory,a:Memory,b:Memory,out:Out[Unit],
        first:Eq[out,Done(a,Tt())],second:Eq[out,Done(b,Tt())])->Eq[a,b]:
    return cong(lambda result:output_memory(fallback,result),trans(sym(first),second))


def heap_word(m:Memory,b:Nat,o:Nat)->Cell:
    return m.heap(b)(o)


def after_rearm_rows(d:Deal,records:List[Record],initial:Memory,
        early_records:RecordsWords[early_job(d,initial),0,records],
        apart:Parted[d.j.s],untouched:Pi[Nat,lambda o:Eq[touched(d.j.s,d.j.desk,o),False]],
        desk_bound:Eq[d.j.desk<initial.next,True],desk_not_node:Eq[d.j.s.k.is_node(d.j.desk),False],
        node_bound:Pi[Nat,lambda q:Fn[Eq[d.j.s.k.tracked(q),True],Eq[d.j.s.k.node(q)<initial.next,True]]],
        rechecked:Memory,g:Fn[Nat,Flags],
        prior:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[b<initial.next,True],
            Eq[d.j.s.k.is_node(b) and scratch_word(o),False],Eq[rechecked.heap(b)(o),initial.heap(b)(o)]]]],
        rearm:Went[rearm_site(d,rechecked),over(lambda f:rearmed(f),g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,rechecked,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        early:Memory,actual_end:Eq[collect_rearm(fuel_of(d),d.j.s.w,rechecked,nonneg(length(d.items)),At(d.j.desk,d.j.start)),Done(early,Tt())],
        rows:list[Nat],hit:Fn[Nat,Bool],weak:WeakCells[d.j.s.k,rows],weak_desk:DeskApart[d.j.desk,rows],
        auxiliary_desk:Pi[Nat,lambda o:Eq[d.j.s.base.heap(d.j.desk)(o),late_scan(early,rows,hit).heap(d.j.desk)(o)]],
        auxiliary_nodes:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],
            Eq[d.j.s.base.heap(b)(o),late_scan(early,rows,hit).heap(b)(o)]]]])->RecordsWords[d.j,0,records]:
    same=same_rearm_image(initial,rearm.after,early,
        collect_rearm(fuel_of(d),d.j.s.w,rechecked,nonneg(length(d.items)),At(d.j.desk,d.j.start)),rearm.ended,actual_end)
    node_k= rearm_site(d,rechecked)
    node_apart=rearm_apart(d,rechecked,apart)
    desk:Pi[Nat,lambda o:Eq[d.j.s.base.heap(d.j.desk)(o),initial.heap(d.j.desk)(o)]]=lambda o:trans(
        auxiliary_desk(o),trans(weak_desk_frame(early,rows,hit,d.j.desk,o,weak_desk),
            trans(sym(cong(lambda m:heap_word(m,d.j.desk,o),same)),trans(
                rearm.kept.same(d.j.desk)(o)(rearm_desk(d,rechecked,o,untouched(o))),
                prior(d.j.desk)(o)(desk_bound)(and_left_false(d.j.s.k.is_node(d.j.desk),scratch_word(o),desk_not_node))))))
    nodes:Pi[Nat,lambda q:Fn[Eq[d.j.s.k.tracked(q),True],Eq[d.j.s.base.heap(d.j.s.k.node(q))(0),initial.heap(d.j.s.k.node(q))(0)]]]=lambda q:lambda known:trans(
        auxiliary_nodes(d.j.s.k.node(q))(0)(index_of(node_k,node_apart,q,known)),
        trans(late_scan_preserves(d.j.s.k,early,rows,hit,weak,d.j.s.k.node(q),0,index_of(node_k,node_apart,q,known)),
            trans(sym(cong(lambda m:heap_word(m,d.j.s.k.node(q),0),same)),
                trans(rearm.kept.same(d.j.s.k.node(q))(0)(node_free(node_k,d.j.s.k.node(q),node_apart,index_of(node_k,node_apart,q,known))),
                    prior(d.j.s.k.node(q))(0)(node_bound(q)(known))(and_false(d.j.s.k.is_node(d.j.s.k.node(q))))))))
    return transport_records(d.j,initial,0,records,early_records,desk,nodes)
