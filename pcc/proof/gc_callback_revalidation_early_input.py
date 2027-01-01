"""The physical revalidation result supplies the actual retirement entry.

The early candidate rows, uniqueness, held bits, heap soundness, and
reference-count words are projections of the same revalidated history.
The disposal geometry must still agree with that observed heap. This
entry does not admit an independent after-callback heap or record array.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg
from pcc.proof.prelude import Eq,List,trans,cong,sym
from pcc.proof.memory import Memory,Cell,Count,At
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.world_stop import World
from pcc.proof.world_sight import Sight
from pcc.proof.collector_dispose import Deal
from pcc.proof.collector_refinement import Reads
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_callback_reclassified_history import adjusted
from pcc.proof.gc_callback_actual_post_revalidation import Result
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords
from pcc.proof.gc_rearm_after_recheck import early_job
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects


class Early[d:Deal,records:List[Record],initial:Memory,h:Heap](Data):pass


@dataclass(frozen=True)
class Inputs[d:Deal,records:List[Record],initial:Memory,h:Heap](Early[d,records,initial,h]):
    records_words:RecordsWords[early_job(d,initial),0,records]
    once:Once(original_objects(records))
    held:Pi[Nat,lambda v:Eq[listed(v,revalidated_objects(records)),h.held(v)]]
    good:Sound[h]
    counts:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[initial.heap(v)(0),Count(nonneg(d.counts(v)))]]]


def header(m:Memory,v:Nat)->Cell:
    return m.heap(v)(0)


def exact_entry(w:World,first:World,seen:Sight,extra:Nat,h:Heap,j:Heap,r:Registry,post:Registry,
        whole:List[Edge],out:CellTable,d:Deal,records:List[Record],
        initial:Memory,current:Result[w,first,seen,extra,h,j,r,post,whole,out,
            early_job(d,initial),records],
        same:Eq[post.memory,initial],
        live:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[adjusted(j,records).live(v),True]]],
        counts:Pi[Nat,lambda v:Eq[adjusted(j,records).counts(v),d.counts(v)]])->Early[d,records,initial,adjusted(j,records)]:
    return Inputs(current.record_words,current.original_once,lambda v:sym(current.holds(v)),current.observed.heap.good,
        lambda v:lambda live_here:trans(sym(cong(lambda m:header(m,v),same)),trans(
            current.observed.heap.words(v)(live(v)(live_here)),cong(lambda n:Count(nonneg(n)),counts(v)))))
