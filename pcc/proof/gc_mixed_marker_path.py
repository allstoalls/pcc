"""Actual mixed lifetime history followed by the exact marker/selector frame.

The pre-marker source and registry histories end at the memory consumed
by the actual Judged marker; the Picked selector consumes that very
output. Their metadata frame preserves the mixed logical allocation
roster and count/graph observation. This exposes the precise post-select
physical state for the subsequent actual hold call.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Int
from pcc.proof.prelude import Eq,And,Both,List,Unit,trans,sym
from pcc.proof.memory import Flags,Out,is_gone
from pcc.proof.arithmetic import band_left
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_recheck import Judged
from pcc.proof.collector_select import Picked
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,join_registries
from pcc.proof.gc_mixed_cell_lifecycle import Mixed,mixed_observed
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster,mixed_live
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_marker_selection_physical_frame import physical_frame


def marker_path(k:Layout,start:Heap,initial_r:Registry,initial_edges:List[Edge],initial_cells:CellTable,
        h:Heap,r:Registry,edges:List[Edge],cells:CellTable,initial:JointObservation[start,initial_r,initial_edges],
        initial_cell:CellAgreement(start,initial_r.memory,initial_cells),objects:Fn[Nat,Bool],
        initial_live:ObjectLive(start,initial_r.memory,objects),
        history:Mixed[start,initial_r,initial_edges,initial_cells,h,r,edges,cells],
        batch:Fn[Nat,Bool],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],
        base:Fn[Nat,Flags],out:Out[Unit],judge:Judged[k,r.memory,batch,edges,counts,held,rooted,finalized,base,out],
        array:Nat,off:Nat,index:Nat,us:List[Nat],selected:Out[Int],chosen:Picked[k,judge.after,array,off,index,us,selected],
        object_bound:Pi[Nat,lambda q:Fn[Eq[mixed_roster(start,initial_r,initial_edges,initial_cells,h,r,edges,cells,history,objects)(q),True],
            And[Eq[q<r.memory.next,True],Eq[q==array,False]]]],
        resident_bound:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],
            And[Eq[r.block_of(r.read(q))<r.memory.next,True],Eq[r.block_of(r.read(q))==array,False]]]],
        cell_bound:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],And[Eq[cells.block(q)<r.memory.next,True],Eq[cells.block(q)==array,False]]]])->And[
            JointObservation[h,Image(chosen.after,r.block_of,r.read),edges],
            And[CellAgreement(h,chosen.after,cells),And[ObjectLive(h,chosen.after,
                mixed_roster(start,initial_r,initial_edges,initial_cells,h,r,edges,cells,history,objects)),
                And[SourceHistory[start,h],RegistryHistory[initial_r,Image(chosen.after,r.block_of,r.read)]]]]]:
    actual=mixed_observed(start,initial_r,initial_edges,initial_cells,h,r,edges,cells,initial,initial_cell,history)
    universe=mixed_roster(start,initial_r,initial_edges,initial_cells,h,r,edges,cells,history,objects)
    lives=mixed_live(start,initial_r,initial_edges,initial_cells,h,r,edges,cells,history,initial,initial_cell,objects,initial_live)
    counted_bound:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],And[Eq[q<r.memory.next,True],Eq[q==array,False]]]]=lambda q:lambda yes:object_bound(q)(
        band_left(universe(q),not is_gone(r.memory.heap(q)(0)),trans(sym(lives(q)),yes)))
    observed=physical_frame(k,h,r,edges,cells,universe,batch,counts,held,rooted,finalized,base,out,judge,array,off,index,us,selected,chosen,
        actual.left,actual.right.left,lives,object_bound,counted_bound,resident_bound,cell_bound)
    return Both(observed.left,Both(observed.right.right.left,Both(observed.right.right.right,
        Both(actual.right.right.left,join_registries(initial_r,r,Image(chosen.after,r.block_of,r.read),actual.right.right.right,observed.right.left)))))
