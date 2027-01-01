"""Derive the post-callback hold map from the original selected array.

The original captured object identities remain held over every admitted
ordinary action; the exact-depth world proof transports this history.
The post-callback hold bitmap and record uniqueness are not independent
inputs. The capture identity equality and ordinary-action restriction
are explicit witnesses of the source callback cut.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Type,suc
from pcc.proof.prelude import Eq,And,List,Maybe,trans,sym,cong,subst
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.world_stop import World,Running,Fair
from pcc.proof.world_sight import Sight,Clear,held
from pcc.proof.gc_callback_world_depth_run import released,released_sight,nested_restore,restored_sight
from pcc.proof.gc_mixed_callback_window import Window,project
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_registry_source_history import Registry,RegistryHistory
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.collector_plan import Job
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_callback_reclassified_history import adjusted
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,StableRows
from pcc.proof.gc_mixed_exact_callback_revalidated import exact_revalidated
from pcc.proof.gc_callback_hold_preservation import OrdinaryHistory,ordinary_history_held


def held_original(h:Heap,j:Heap,history:SourceHistory[h,j],ordinary:OrdinaryHistory(h,j,history),
        good:Sound[h],original:List[Maybe[Nat]],records:List[Record],
        captured:Eq[original_objects(records),original],
        start_holds:Pi[Nat,lambda q:Eq[h.held(q),listed(q,original)]])->Pi[
            Nat,lambda q:Eq[j.held(q),listed(q,original_objects(records))]]:
    return lambda q:trans(ordinary_history_held(h,j,history,ordinary,good,q),
        trans(start_holds(q),cong(lambda rows:listed(q,rows),sym(captured))))


def Result(w:World,first:World,first_seen:Sight,extra:Nat,h:Heap,j:Heap,r:Registry,final:Registry,
        last:List[Edge],out:CellTable,job:Job,records:List[Record])->Type:
    return And[
        JointObservation[adjusted(j,records),final,last],
        And[CellAgreement(adjusted(j,records),final.memory,out),
            And[RegistryHistory[r,final],
                And[SourceHistory[h,adjusted(j,records)],
                    And[StableRows[job,0,revalidated_objects(records)],
                        And[Pi[Nat,lambda q:Eq[adjusted(j,records).held(q),listed(q,revalidated_objects(records))]],
                            And[Eq[nested_restore(first,extra).depth,w.depth],
                                Pi[Nat,lambda t:Pi[Nat,lambda e:Fn[
                                    Eq[restored_sight(first,first_seen,extra).by(t)(e),True],
                                    Eq[restored_sight(first,first_seen,extra).knows(nested_restore(first,extra).owner)(e),True]]]]]]]]]]]


def original_revalidated(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        extra:Nat,depth:Eq[w.depth,suc(extra)],running:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True],
        first:World,first_seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
            first,first_seen,j,final,last,out],
        first_depth:Eq[first.depth,1],first_running:Eq[first.status(first.owner),Running()],
        first_held:Eq[held(first),True],same_owner:Eq[first.owner,w.owner],fair:Fair[w],clear:Clear[w,s],
        job:Job,records:List[Record],actual:RecordsWords[job,0,records],same_memory:Eq[final.memory,job.s.base],
        original:List[Maybe[Nat]],once:Once(original),captured:Eq[original_objects(records),original],
        start_holds:Pi[Nat,lambda q:Eq[h.held(q),listed(q,original)]],
        ordinary:OrdinaryHistory(h,j,project(released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
            first,first_seen,j,final,last,out,window).source))->Result(w,first,first_seen,extra,h,j,r,final,last,out,job,records):
    middle=project(released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
        first,first_seen,j,final,last,out,window)
    holds=held_original(h,j,middle.source,ordinary,initial.heap.good,original,records,captured,start_holds)
    unique=subst(lambda rows:Once(rows),sym(captured),once)
    return exact_revalidated(w,s,h,r,edges,cells,initial,agreement,extra,depth,running,stopped,first,first_seen,
        j,final,last,out,window,first_depth,first_running,first_held,same_owner,fair,clear,job,records,actual,same_memory,unique,holds)
