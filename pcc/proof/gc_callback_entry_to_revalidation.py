"""Use the held-and-captured entry directly in the released world theorem.

The initial ownership, physical record words, cell/object rosters and
registry history are fields of the same successful source capture over
the actual stopped hold. Compose that entry with the admitted actual
callback events, state stores and revalidation with physical index queries. Both histories start
before the hold, not at an independently assumed post-callback image.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Bool,Data,suc
from pcc.proof.prelude import Eq,List,Maybe,trans,sym
from pcc.proof.memory import Memory
from pcc.proof.collection import Edge
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_plan import Job
from pcc.proof.collector_batch import length
from pcc.proof.heap_safety import Heap
from pcc.proof.world_stop import World,Running,Fair
from pcc.proof.world_sight import Sight,Clear,held
from pcc.proof.gc_callback_world_depth_run import released,released_sight
from pcc.proof.gc_mixed_callback_window import Window,project
from pcc.proof.gc_callback_hold_preservation import OrdinaryHistory
from pcc.proof.gc_callback_private_block_frame import WindowApart
from pcc.proof.gc_callback_record_identity_words import Change
from pcc.proof.gc_callback_record_state_observed import StateRun,finished
from pcc.proof.gc_callback_revalidation_observed_run import Run
from pcc.proof.gc_callback_revalidation_record_reads import RunNodeApart
from pcc.proof.gc_callback_revalidation_source_reads import complete_count
from pcc.proof.gc_callback_revalidation_physical_reads import PhysicalReads,source_reads
from pcc.proof.arithmetic import zero_add
from pcc.proof.gc_callback_revalidation_final_rows import Geometry
from pcc.proof.gc_callback_actual_post_revalidation import Result,actual_post_revalidated
from pcc.proof.gc_callback_reclassified_history import adjusted
from pcc.proof.gc_callback_hold_capture_entry import Entry
from pcc.proof.gc_collector_hold_history import hold_all
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_raw_ordinary_lifecycle import join_registries,join_sources
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects


def after_capture(r:Registry,m:Memory)->Registry:
    return Image(m,r.block_of,r.read)


class Callback[w:World,first:World,seen:Sight,extra:Nat,h:Heap,j:Heap,r:Registry,captured:Registry,post:Registry,
        items:List[Maybe[Nat]],last:List[Edge],out:CellTable,job:Job,records:List[Record]](Data):pass


@dataclass(frozen=True)
class Rechecked[w:World,first:World,seen:Sight,extra:Nat,h:Heap,j:Heap,r:Registry,captured:Registry,post:Registry,
        items:List[Maybe[Nat]],last:List[Edge],out:CellTable,job:Job,records:List[Record]](
        Callback[w,first,seen,extra,h,j,r,captured,post,items,last,out,job,records]):
    current:Result[w,first,seen,extra,hold_all(h,items),j,captured,post,last,out,job,records]
    source:SourceHistory[h,adjusted(j,records)]
    registry:RegistryHistory[r,post]


def recheck_entry(w:World,s:Sight,ground:Ground,h:Heap,r:Registry,m:Memory,edges:List[Edge],cells:CellTable,
        objects:Fn[Nat,Bool],array:Nat,start:Nat,items:List[Maybe[Nat]],
        entry:Entry[ground,h,r,m,edges,cells,objects,array,start,items],
        extra:Nat,depth:Eq[w.depth,suc(extra)],running:Eq[w.status(w.owner),Running()],stopped:Eq[held(w),True],
        first:World,first_seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[released(w,extra),released_sight(w,s,extra),hold_all(h,items),after_capture(r,entry.capture.end),edges,cells,
            entry.capture.observed,entry.capture.cell_words,first,first_seen,j,final,last,out],
        first_depth:Eq[first.depth,1],first_running:Eq[first.status(first.owner),Running()],
        first_held:Eq[held(first),True],same_owner:Eq[first.owner,w.owner],fair:Fair[w],clear:Clear[w,s],
        ordinary:OrdinaryHistory(hold_all(h,items),j,project(released(w,extra),released_sight(w,s,extra),
            hold_all(h,items),after_capture(r,entry.capture.end),edges,cells,entry.capture.observed,entry.capture.cell_words,
            first,first_seen,j,final,last,out,window).source),
        private:WindowApart(released(w,extra),released_sight(w,s,extra),hold_all(h,items),after_capture(r,entry.capture.end),
            edges,cells,entry.capture.observed,entry.capture.cell_words,first,first_seen,j,final,last,out,window,m.next),
        changes:List[Change],state_run:StateRun[j,final,m.next,changes],
        job:Job,records:List[Record],post:Registry,
        rerun:Run[j,finished(final,m.next,changes),job.desk,job.start,m.next,0,records,post],
        array_apart:Eq[m.next==job.desk,False],
        node_apart:RunNodeApart(j,finished(final,m.next,changes),job.desk,job.start,m.next,0,records,post,rerun),
        physical_reads:PhysicalReads(job.s.w,j,finished(final,m.next,changes),job.desk,job.start,m.next,0,length(items),records,post,rerun),
        geometry:Geometry(j,finished(final,m.next,changes),job,m.next,0,records,post,rerun),
        same_memory:Eq[post.memory,job.s.base])->Callback[w,first,first_seen,extra,h,j,r,after_capture(r,entry.capture.end),post,items,last,out,job,records]:
    captured=after_capture(r,entry.capture.end)
    logical_reads=source_reads(job.s.w,j,finished(final,m.next,changes),job.desk,job.start,m.next,0,length(items),records,post,rerun,physical_reads)
    count=trans(sym(zero_add(length(original_objects(records)))),complete_count(job.s.w,j,finished(final,m.next,changes),
        job.desk,job.start,m.next,0,length(items),records,post,rerun,logical_reads))
    current=actual_post_revalidated(w,s,hold_all(h,items),captured,edges,cells,entry.capture.observed,
        entry.capture.cell_words,objects,entry.capture.live,
        extra,depth,running,stopped,first,first_seen,j,final,last,out,window,first_depth,first_running,
        first_held,same_owner,fair,clear,items,entry.once,entry.held,ordinary,m.next,entry.capture.captured,
        private,changes,state_run,job,records,post,rerun,array_apart,node_apart,count,geometry,same_memory)
    source=join_sources(h,hold_all(h,items),adjusted(j,records),entry.holds,current.source)
    before=Image(m,r.block_of,r.read)
    registry=join_registries(r,captured,post,join_registries(r,before,captured,entry.registry,entry.capture.registry),current.registry)
    return Rechecked(current,source,registry)
