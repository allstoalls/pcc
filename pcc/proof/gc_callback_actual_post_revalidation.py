"""Compose actual capture custody, released mutation and metadata revalidation.

The source callback window maintains the same physical heap and root
history. Its private captured record block stays intact under admitted
mutator effects. Record-state writes and the actual revalidation row
run advance that observation (not an independently invented snapshot).
Reading the preserved record array determines the original batch;
its holds survive ordinary mutations and become exactly the revalidated
holds after reclassification. The source metadata run itself constructs the stable disposal-row witness.
Admitted alias and address-separation conditions remain explicit.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Bool,Data,suc
from pcc.proof.prelude import Eq,List,Maybe,sym,subst,trans
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.world_stop import World,Running,Fair
from pcc.proof.world_sight import Sight,Clear,held
from pcc.proof.gc_callback_world_depth_run import released,released_sight,nested_restore,restored_sight
from pcc.proof.gc_callback_exact_window import actual_window_rechecked
from pcc.proof.gc_mixed_callback_window import Window,project
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_registry_source_history import Registry,RegistryHistory
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,join_sources,join_registries
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_callback_object_roster import Roster,ObservedRoster,callback_objects
from pcc.proof.gc_callback_private_block_frame import WindowApart
from pcc.proof.gc_callback_record_window_objects import after_window_objects
from pcc.proof.gc_callback_record_identity_words import Objects,Change,same_objects
from pcc.proof.gc_callback_record_state_observed import StateRun,finished,state_observed,state_cells,state_objects
from pcc.proof.gc_callback_revalidation_observed_run import Run,observed_run
from pcc.proof.gc_callback_revalidation_cell_frame import run_cells,run_objects
from pcc.proof.gc_callback_revalidation_record_reads import RunNodeApart,actual_original_objects
from pcc.proof.collector_plan import Job
from pcc.proof.collector_settle import Once
from pcc.proof.collector_batch import length
from pcc.proof.collector_verdict import listed
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_callback_hold_preservation import OrdinaryHistory
from pcc.proof.gc_callback_original_hold_revalidated import held_original
from pcc.proof.gc_callback_reclassified_history import adjusted
from pcc.proof.gc_callback_reclassified_observed import adjustment_lives,reclassified_observed
from pcc.proof.gc_mixed_exact_callback_revalidated import reclassified_cells
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,StableRows
from pcc.proof.gc_callback_revalidation_final_rows import Geometry,final_words


class Result[w:World,first:World,first_seen:Sight,extra:Nat,h:Heap,j:Heap,r:Registry,post:Registry,
        last:List[Edge],out:CellTable,job:Job,records:List[Record]](Data):pass


@dataclass(frozen=True)
class Revalidated[w:World,first:World,first_seen:Sight,extra:Nat,h:Heap,j:Heap,r:Registry,post:Registry,
        last:List[Edge],out:CellTable,job:Job,records:List[Record]](
        Result[w,first,first_seen,extra,h,j,r,post,last,out,job,records]):
    observed:JointObservation[adjusted(j,records),post,last]
    cells:CellAgreement(adjusted(j,records),post.memory,out)
    roster:Roster[adjusted(j,records),post]
    registry:RegistryHistory[r,post]
    source:SourceHistory[h,adjusted(j,records)]
    record_words:RecordsWords[job,0,records]
    original_once:Once(original_objects(records))
    rows:StableRows[job,0,revalidated_objects(records)]
    holds:Pi[Nat,lambda q:Eq[adjusted(j,records).held(q),listed(q,revalidated_objects(records))]]
    depth:Eq[nested_restore(first,extra).depth,w.depth]
    visible:Pi[Nat,lambda t:Pi[Nat,lambda e:Fn[
        Eq[restored_sight(first,first_seen,extra).by(t)(e),True],
        Eq[restored_sight(first,first_seen,extra).knows(nested_restore(first,extra).owner)(e),True]]]]


def adjusted_roster(j:Heap,r:Registry,records:List[Record],prior:Roster[j,r])->Roster[adjusted(j,records),r]:
    return ObservedRoster(prior.objects,lambda q:trans(adjustment_lives(j,records,q),prior.live(q)))


def actual_post_revalidated(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        objects:Fn[Nat,Bool],object_live:ObjectLive(h,r.memory,objects),
        extra:Nat,depth:Eq[w.depth,suc(extra)],running:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True],
        first:World,first_seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
            first,first_seen,j,final,last,out],
        first_depth:Eq[first.depth,1],first_running:Eq[first.status(first.owner),Running()],
        first_held:Eq[held(first),True],same_owner:Eq[first.owner,w.owner],fair:Fair[w],clear:Clear[w,s],
        original:List[Maybe[Nat]],once:Once(original),
        start_holds:Pi[Nat,lambda q:Eq[h.held(q),listed(q,original)]],
        ordinary:OrdinaryHistory(h,j,project(released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
            first,first_seen,j,final,last,out,window).source),
        b:Nat,captured:Objects[r.memory,b,0,original],
        private:WindowApart(released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
            first,first_seen,j,final,last,out,window,b),
        changes:List[Change],state_run:StateRun[j,final,b,changes],
        job:Job,records:List[Record],post:Registry,
        rerun:Run[j,finished(final,b,changes),job.desk,job.start,b,0,records,post],
        array_apart:Eq[b==job.desk,False],
        node_apart:RunNodeApart(j,finished(final,b,changes),job.desk,job.start,b,0,records,post,rerun),
        count:Eq[length(original_objects(records)),length(original)],
        geometry:Geometry(j,finished(final,b,changes),job,b,0,records,post,rerun),
        same_memory:Eq[post.memory,job.s.base])->Result[
            w,first,first_seen,extra,h,j,r,post,last,out,job,records]:
    middle=project(released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
        first,first_seen,j,final,last,out,window)
    world=actual_window_rechecked(w,s,h,extra,depth,running,stopped,first,first_seen,j,first_depth,first_running,
        first_held,same_owner,middle.trace,fair,clear,initial.heap.good)
    carried=after_window_objects(released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
        first,first_seen,j,final,last,out,window,b,0,original,captured,private,changes)
    state_reg=finished(final,b,changes)
    read=actual_original_objects(j,state_reg,job.desk,job.start,b,0,records,post,rerun,array_apart,node_apart)
    identity=same_objects(state_reg.memory,b,0,original_objects(records),original,read,carried,count)
    holds=held_original(h,j,middle.source,ordinary,initial.heap.good,original,records,identity,start_holds)
    unique=subst(lambda rows:Once(rows),sym(identity),once)
    states=state_observed(j,final,last,b,changes,state_run,middle.observed)
    revalidated=observed_run(j,state_reg,last,job.desk,job.start,b,0,records,post,rerun,states.left)
    actual=final_words(j,state_reg,job,b,0,records,post,rerun,geometry,same_memory)
    result=reclassified_observed(job,j,post,last,records,actual,same_memory,revalidated.left,unique,holds)
    final_cells=run_cells(j,state_reg,job.desk,job.start,b,0,records,post,rerun,out,
        state_cells(j,final,b,changes,state_run,out,middle.cells))
    all_objects=callback_objects(released(w,extra),released_sight(w,s,extra),h,r,edges,cells,initial,agreement,
        first,first_seen,j,final,last,out,window,objects,object_live)
    objects_after=state_objects(j,final,b,changes,state_run,all_objects.objects,all_objects.live)
    final_objects=run_objects(j,state_reg,job.desk,job.start,b,0,records,post,rerun,all_objects.objects,objects_after)
    roster:Roster[j,post]=ObservedRoster(all_objects.objects,final_objects)
    registry=join_registries(r,final,post,middle.registry,join_registries(final,state_reg,post,states.right,revalidated.right))
    source=join_sources(h,j,adjusted(j,records),middle.source,result.right.left)
    return Revalidated(result.left,reclassified_cells(j,post,out,records,final_cells),adjusted_roster(j,post,records,roster),
        registry,source,actual,unique,result.right.right.left,result.right.right.right,world.right.left,world.right.right)
