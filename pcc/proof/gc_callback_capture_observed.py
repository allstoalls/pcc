"""Construct the observed capture directly from actual selected rows.

This wrapper uses the proved allocation/row construction and the
separate physical capture-run frame. The capture result is derived
from the same source-selected array, not independently asserted.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,linear
from pcc.proof.prelude import Eq,List,Maybe
from pcc.proof.memory import Gone
from pcc.proof.collection import Edge
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_hold import Spread
from pcc.proof.collector_batch import length
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_callback_capture_allocation import capture_site,allocated_spread,fresh_raw,allocation_room
from pcc.proof.gc_callback_capture_from_rows import from_selected_rows
from pcc.proof.gc_callback_capture_run_observed import Ready,capture_run_ready


def capture_ready(s:Ground,r:Registry,h:Heap,edges:List[Edge],cells:CellTable,objects:Fn[Nat,Bool],
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),live:ObjectLive(h,r.memory,objects),
        memory:Eq[r.memory,s.base],array:Nat,start:Nat,items:List[Maybe[Nat]],rows:Spread[s,array,start,0,items],
        array_apart:Eq[array==s.base.next,False],fresh:Eq[s.base.heap(s.base.next)(0),Gone()],
        success:Eq[s.w.room(s.base.next),True],positive:Eq[0<length(items),True],bounded:Eq[length(items)<=576460752303423487,True],
        cell_apart:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],Eq[cells.block(q)==s.base.next,False]]],
        roster:Eq[objects(s.base.next),False])->Ready[s,r,h,edges,cells,objects,array,start,items]:
    n=length(items)
    ground=capture_site(s,n)
    selected=allocated_spread(s,n,array,start,0,items,rows,array_apart,fresh)
    raw=fresh_raw(s.base,n*16,0,linear(positive))
    built=from_selected_rows(ground,array,start,s.base.next,items,selected,raw,array_apart,allocation_room(s.base,n))
    return capture_run_ready(s,r,h,edges,cells,objects,initial,agreement,live,memory,array,start,items,built.end,built.run,
        fresh,success,positive,bounded,cell_apart,roster)
