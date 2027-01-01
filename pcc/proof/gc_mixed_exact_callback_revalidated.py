"""Join exact-depth callback handoff, physical mutations and hold revalidation.

The incoming observation is transported by the admitted physical history.
The same final registry memory supplies the candidate record words; no
independent observation after reacquisition is assumed. Reclassification
changes model ownership only, preserving the completed slab-cell agreement.
This theorem covers only callback actions admitted by Window.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,suc
from pcc.proof.prelude import Eq,And,Both,List,trans
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.world_stop import World,Running,Fair
from pcc.proof.world_sight import Sight,Clear,held
from pcc.proof.gc_callback_world_depth_run import released,released_sight,nested_restore,restored_sight
from pcc.proof.gc_callback_exact_window import actual_window_rechecked
from pcc.proof.gc_mixed_callback_window import Window,project
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_registry_source_history import Registry,RegistryHistory
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,join_sources
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.collector_plan import Job
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_callback_reclassified_history import adjusted
from pcc.proof.gc_callback_reclassified_observed import adjustment_lives,reclassified_observed
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,StableRows


def reclassified_cells(h:Heap,r:Registry,cells:CellTable,records:List[Record],
        prior:CellAgreement(h,r.memory,cells))->CellAgreement(adjusted(h,records),r.memory,cells):
    return lambda q:lambda known:Both(
        trans(adjustment_lives(h,records,cells.block(q)),prior(q)(known).left),
        prior(q)(known).right)


def exact_revalidated(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        extra:Nat,depth:Eq[w.depth,suc(extra)],running:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True],
        first:World,first_seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
            first,first_seen,j,final,last,out],
        first_depth:Eq[first.depth,1],first_running:Eq[first.status(first.owner),Running()],
        first_held:Eq[held(first),True],same_owner:Eq[first.owner,w.owner],fair:Fair[w],clear:Clear[w,s],
        job:Job,records:List[Record],actual:RecordsWords[job,0,records],same_memory:Eq[final.memory,job.s.base],
        once:Once(original_objects(records)),holds:Pi[Nat,lambda q:Eq[j.held(q),listed(q,original_objects(records))]])->And[
            JointObservation[adjusted(j,records),final,last],
            And[CellAgreement(adjusted(j,records),final.memory,out),
                And[RegistryHistory[r,final],
                    And[SourceHistory[h,adjusted(j,records)],
                        And[StableRows[job,0,revalidated_objects(records)],
                            And[Pi[Nat,lambda q:Eq[adjusted(j,records).held(q),listed(q,revalidated_objects(records))]],
                                And[Eq[nested_restore(first,extra).depth,w.depth],
                                    Pi[Nat,lambda t:Pi[Nat,lambda e:Fn[
                                        Eq[restored_sight(first,first_seen,extra).by(t)(e),True],
                                        Eq[restored_sight(first,first_seen,extra).knows(nested_restore(first,extra).owner)(e),True]]]]]]]]]]]:
    middle=project(released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
        first,first_seen,j,final,last,out,window)
    synced=actual_window_rechecked(w,s,h,extra,depth,running,stopped,first,first_seen,j,first_depth,
        first_running,first_held,same_owner,middle.trace,fair,clear,initial.heap.good)
    result=reclassified_observed(job,j,final,last,records,actual,same_memory,middle.observed,once,holds)
    history=join_sources(h,j,adjusted(j,records),middle.source,result.right.left)
    return Both(result.left,Both(reclassified_cells(j,final,out,records,middle.cells),
        Both(middle.registry,Both(history,Both(result.right.right.left,
            Both(result.right.right.right,synced.right))))))
