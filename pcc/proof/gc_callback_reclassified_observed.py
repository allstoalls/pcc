"""Connect real post-revalidation record words to the counted heap.

Reclassification is an accounting cut over the actual observed
memory, not a duplicate retain/drop operation on that memory. The
current record array determines stable rows and exact modeled holds,
while live identities, header counts, registry residents and edges
stay the same. No callback-revalidation held bitmap is postulated.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,Inl,Inr,trans,sym,cong
from pcc.proof.memory import Count
from pcc.proof.collection import Edge,inside
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_refinement import look
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_plan import Job
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,valid
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_callback_hold_reclassify import reclassified
from pcc.proof.gc_callback_reclassified_history import adjusted,adjustment_counts,adjustment_history,exact_revalidated_holds
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,StableRows,rows_from_records
from pcc.proof.gc_source_mutator_history import SourceHistory,source_sound
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_ordinary_physical_history import Observed


def adjustment_lives(h:Heap,records:List[Record],q:Nat)->Eq[adjusted(h,records).live(q),h.live(q)]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return adjustment_lives(h,rest,q)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inl(yes):return rewrite(yes,adjustment_lives(h,rest,q))
                case Inr(no):return rewrite(no,adjustment_lives(reclassified(h,obj),rest,q))


def adjustment_edges(h:Heap,records:List[Record])->Eq[adjusted(h,records).edges,h.edges]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return adjustment_edges(h,rest)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inl(yes):return rewrite(yes,adjustment_edges(h,rest))
                case Inr(no):return rewrite(no,adjustment_edges(reclassified(h,obj),rest))


def reclassified_observed(j:Job,h:Heap,r:Registry,edges:List[Edge],records:List[Record],
        actual:RecordsWords[j,0,records],same_memory:Eq[r.memory,j.s.base],
        prior:JointObservation[h,r,edges],once:Once(original_objects(records)),
        holds:Pi[Nat,lambda q:Eq[h.held(q),listed(q,original_objects(records))]])->And[
            JointObservation[adjusted(h,records),r,edges],And[SourceHistory[h,adjusted(h,records)],
                And[StableRows[j,0,revalidated_objects(records)],
                    Pi[Nat,lambda q:Eq[adjusted(h,records).held(q),listed(q,revalidated_objects(records))]]]]]:
    history=adjustment_history(h,records,once,prior.heap.good,lambda q:lambda member:trans(holds(q),member))
    model=adjusted(h,records)
    words:CountWords(model,r.memory)=lambda q:lambda live:trans(
        prior.heap.words(q)(trans(sym(adjustment_lives(h,records,q)),live)),
        cong(lambda n:Count(nonneg(n)),sym(adjustment_counts(h,records,q))))
    graph:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[inside(batch,edges,q),inside(batch,model.edges,q)]]]=lambda batch:lambda q:trans(
        prior.heap.graph(batch)(q),cong(lambda es:inside(batch,es,q),sym(adjustment_edges(h,records))))
    observation=JointObserved(Observed(source_sound(h,model,history,prior.heap.good),words,graph),prior.resident)
    return Both(observation,Both(history,Both(rows_from_records(j,0,records,actual),
        lambda q:exact_revalidated_holds(h,records,once,holds,q))))
