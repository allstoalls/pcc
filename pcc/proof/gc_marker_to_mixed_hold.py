"""Derive the stopped hold snapshot from the actual pre-marker history.

The marker and selector consume a single physical state. The hold call
consumes the selector's output, not an independently supplied heap
observation. Count/roster/root witnesses still delimit the admitted cut.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,And,Both,List,Unit
from pcc.proof.memory import Memory,Flags,Count,Out,is_gone,Ptr,At
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_hold import Answered,raised
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_select import Picked
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_disposal_source import collect_select_loop2
from pcc.proof.collector_selection_hold import flag_hold_source
from pcc.proof.collector_batch import length
from pcc.proof.materialized_census import as_batch
from pcc.proof.gc_root_inventory_ledger import SlotCredits,GroupCredits,FrameCredits,inventory_refs
from pcc.proof.gc_root_publication_ledger import Ledger
from pcc.proof.gc_registry_source_history import Registry,Image,Residents,RegistryHistory
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,join_sources,join_registries
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,MixedEnd
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster
from pcc.proof.gc_collector_hold_history import hold_all
from pcc.proof.gc_mixed_hold_snapshot import stopped_mixed_hold
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal
from pcc.proof.gc_mixed_marker_path import marker_path


def after_marker_hold(d:Deal,start:Heap,initial_r:Registry,initial_edges:List[Edge],initial_cells:CellTable,
        h:Heap,r:Registry,cells:CellTable,initial:JointObservation[start,initial_r,initial_edges],
        initial_cell:CellAgreement(start,initial_r.memory,initial_cells),objects:Fn[Nat,Bool],
        initial_live:ObjectLive(start,initial_r.memory,objects),
        history:Mixed[start,initial_r,initial_edges,initial_cells,h,r,snapshot_edges(d),cells],
        batch:Fn[Nat,Bool],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        base:Fn[Nat,Flags],marker_fuel:Nat,
        judge:Judged[d.j.s.k,r.memory,batch,snapshot_edges(d),counts,held,rooted,finalized,base,
            recompute_reachability(marker_fuel,d.j.s.w,r.memory)],
        us:List[Nat],selection_fuel:Nat,head:Ptr,
        chosen:Picked[d.j.s.k,judge.after,d.j.desk,d.j.start,0,us,
            collect_select_loop2(selection_fuel,d.j.s.w,judge.after,At(d.j.desk,d.j.start),nonneg(0),head)],
        same_rows:Eq[d.items,as_batch(us)],
        object_bound:Pi[Nat,lambda q:Fn[Eq[mixed_roster(start,initial_r,initial_edges,initial_cells,h,r,snapshot_edges(d),cells,history,objects)(q),True],
            And[Eq[q<r.memory.next,True],Eq[q==d.j.desk,False]]]],
        resident_bound:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],
            And[Eq[r.block_of(r.read(q))<r.memory.next,True],Eq[r.block_of(r.read(q))==d.j.desk,False]]]],
        cell_bound:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],And[Eq[cells.block(q)<r.memory.next,True],Eq[cells.block(q)==d.j.desk,False]]]],
        flags:Fn[Nat,Flags],hold_fuel:Nat,
        answer:Answered[row_ground(d.j.s.w,d.j.s.k,h.live,chosen.after),flags,raised(h.counts,d.items),nonneg(0),
            flag_hold_source(row_ground(d.j.s.w,d.j.s.k,h.live,chosen.after),chosen.after,d.j.desk,d.j.start,length(d.items),hold_fuel)],
        once:Once(d.items),live:Pi[Nat,lambda q:Fn[Eq[listed(q,d.items),True],Eq[h.live(q),True]]],
        fresh:Pi[Nat,lambda q:Eq[h.held(q),False]],same_memory:Eq[answer.after,d.j.s.base],
        actual_roster:Pi[Nat,lambda q:Eq[d.live(q),
            mixed_roster(start,initial_r,initial_edges,initial_cells,h,r,snapshot_edges(d),cells,history,objects)(q)
                and not is_gone(answer.after.heap(q)(0))]],
        header:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.base.heap(q)(0),Count(nonneg(d.counts(q)))]]],
        absent:Pi[Nat,lambda q:Fn[Eq[d.live(q),False],Eq[d.counts(q),0]]],
        roots:Roots,own:Fn[Nat,Flags],same_roots:Pi[Nat,lambda q:Eq[d.rooted(q),is_root(roots,own,q)]],
        pins:SlotCredits[hold_all(h,d.items),roots.pins],stack:FrameCredits[hold_all(h,d.items),roots.stack],
        frames:GroupCredits[hold_all(h,d.items),roots.frames],waiting:GroupCredits[hold_all(h,d.items),roots.waiting],
        handles:SlotCredits[hold_all(h,d.items),roots.handles],temporary:Nat,other:Fn[Nat,Nat],
        ledger:Ledger(hold_all(h,d.items),inventory_refs(hold_all(h,d.items),roots,pins,stack,frames,waiting,handles),temporary,other))->And[
            SourceHistory[start,hold_all(h,d.items)],And[RegistryHistory[initial_r,Image(answer.after,r.block_of,r.read)],
                And[Residents(Image(answer.after,r.block_of,r.read)),Sound[before(observed_deal(d))]]]]:
    actual=marker_path(d.j.s.k,start,initial_r,initial_edges,initial_cells,h,r,snapshot_edges(d),cells,initial,initial_cell,objects,
        initial_live,history,batch,counts,held,rooted,finalized,base,recompute_reachability(marker_fuel,d.j.s.w,r.memory),judge,d.j.desk,d.j.start,0,us,
        collect_select_loop2(selection_fuel,d.j.s.w,judge.after,At(d.j.desk,d.j.start),nonneg(0),head),chosen,object_bound,resident_bound,cell_bound)
    m=Image(chosen.after,r.block_of,r.read)
    roster=mixed_roster(start,initial_r,initial_edges,initial_cells,h,r,snapshot_edges(d),cells,history,objects)
    after=stopped_mixed_hold(d,h,m,snapshot_edges(d),cells,h,m,cells,actual.left,actual.right.left,roster,
        actual.right.right.left,MixedEnd(),flags,nonneg(0),
        flag_hold_source(row_ground(d.j.s.w,d.j.s.k,h.live,chosen.after),chosen.after,d.j.desk,d.j.start,length(d.items),hold_fuel),
        answer,once,live,fresh,same_memory,actual_roster,header,absent,
        roots,own,same_roots,pins,stack,frames,waiting,handles,temporary,other,ledger)
    end=Image(answer.after,r.block_of,r.read)
    return Both(join_sources(start,h,hold_all(h,d.items),actual.right.right.right.left,after.left),
        Both(join_registries(initial_r,m,end,actual.right.right.right.right,after.right.left),after.right.right))
