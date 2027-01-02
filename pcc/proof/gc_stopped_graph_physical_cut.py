"""Construct the physical pre-resume cut with its derived current graph.

The previous stopped-history connector required an independently
supplied EdgeWords for the final physical graph. Here the actual
candidate Reads, transported exterior and exact retirement derive that
field and its edge list directly. Registry/object/slab observations,
source raw frame admission and roots remain explicit; the existing
FIFO and survivor tail consumes the resulting PhysicalCut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data
from pcc.proof.prelude import Eq,List,Nil,Unit,Tt
from pcc.proof.memory import Link,Done,Out
from pcc.proof.collector_dispose import Deal,once_less
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,QueueWords,head
from pcc.proof.gc_stopped_queue_late_append import queue_last
from pcc.proof.gc_registry_source_history import Registry,Residents,RegistryHistory
from pcc.proof.gc_cell_roster_agreement import CellTable
from pcc.proof.gc_disposal_cell_registry_frame import PhysicalCells
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_rechecked_ready_prefix import ReadySource
from pcc.proof.gc_disposal_before_append import observed_before_append
from pcc.proof.gc_ready_initial_fifo import PhysicalCut,tail_heap
from pcc.proof.gc_stopped_overlay_finite_history import AtPoint
from pcc.proof.gc_stopped_overlay_ready_bridge import (PhysicalRest,ActualRest,StoppedObserved,stopped_operation,physical_from_stopped_history,
    clear_context,base_context,clear_initial)
from pcc.proof.gc_stopped_reserved_debit_budget import base_kids
from pcc.proof.gc_stopped_actual_candidate_roster import OriginalReads,HistoryReadAdmission,current_candidate_edges
from pcc.proof.gc_stopped_graph_projection import (StoppedGraph,ExteriorOrigin,ExteriorAdmission,exterior_edges,actual_stopped_graph_from_origin)


class GraphFreeRest[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],r:Registry,cells:CellTable,objects:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class PhysicalWithoutGraph[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],r:Registry,cells:CellTable,objects:Fn[Nat,Bool]](
        GraphFreeRest[d,out,p,early,late,r,cells,objects]):
    ready:ReadySource[d,out]
    same:Pi[Nat,lambda q:Eq[d.live(q),d.j.s.thing(q)]]
    bag_frame:Pi[Nat,lambda o:Eq[r.memory.heap(d.j.bag)(o),observed_before_append(d,out,ready).cut.memory.heap(d.j.bag)(o)]]
    first:Registry
    first_memory:Eq[first.memory,d.m]
    first_residents:Residents(first)
    registry_history:RegistryHistory[first,r]
    object_live:ObjectLive(tail_heap(d,late),r.memory,objects)
    physical_cells:PhysicalCells(r.memory,cells)
    cell_object:Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],Eq[objects(cells.block(key)),True]]]
    early_head:Eq[d.m.heap(p)(0),Link(head(early))]
    early_tail:Eq[d.m.heap(p)(8),Link(queue_last(early))]
    early_queue:QueueWords[d.m,early]


class ExactGraphPhysical[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],r:Registry,cells:CellTable,objects:Fn[Nat,Bool],
        owners:List[Nat],ready:ReadySource[d,out],actual:StoppedObserved[d,out,p,early,late,r.memory,ready]](Data):pass


@dataclass(frozen=True)
class GraphPhysical[d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],r:Registry,cells:CellTable,objects:Fn[Nat,Bool],
        owners:List[Nat],ready:ReadySource[d,out],actual:StoppedObserved[d,out,p,early,late,r.memory,ready]](
        ExactGraphPhysical[d,out,p,early,late,r,cells,objects,owners,ready,actual]):
    graph:StoppedGraph[d,r.memory,late,owners]
    ended:Eq[stopped_operation(d,out,p,early,late,r.memory,ready,actual),Done(r.memory,Tt())]
    physical:PhysicalCut[d,out,early,late,r,current_candidate_edges(d,r.memory,d.items,graph.candidates,exterior_edges(d,owners)),cells,objects]


def physical_cut_with_source_graph(d:Deal,out:Out[Unit],p:Nat,early:List[QueueRow],late:List[QueueRow],r:Registry,cells:CellTable,objects:Fn[Nat,Bool],
        rest:GraphFreeRest[d,out,p,early,late,r,cells,objects],actual:StoppedObserved[d,out,p,early,late,r.memory,rest.ready],
        original:OriginalReads[d],admitted:HistoryReadAdmission[d,out,p,early,late,r.memory,rest.ready,actual],
        owners:List[Nat],origin:ExteriorOrigin[d,owners],
        clear_admission:ExteriorAdmission(d,clear_context(d,p,early),clear_initial(d),AtPoint(actual.mid_f,actual.middle,actual.middle_rows,Nil()),actual.clear),
        base_admission:ExteriorAdmission(d,base_context(d,p,early),AtPoint(once_less(d),actual.middle,actual.middle_rows,base_kids(d)),
            AtPoint(actual.end_f,r.memory,late,Nil()),actual.bases))->ExactGraphPhysical[d,out,p,early,late,r,cells,objects,owners,rest.ready,actual]:
    graph=actual_stopped_graph_from_origin(d,out,p,early,late,r.memory,rest.ready,actual,original,admitted,rest.early_head,rest.early_tail,
        rest.early_queue,owners,origin,clear_admission,base_admission)
    edges=current_candidate_edges(d,r.memory,d.items,graph.candidates,exterior_edges(d,owners))
    exact:PhysicalRest[d,out,p,early,late,r,edges,cells,objects]=ActualRest(rest.ready,rest.same,rest.bag_frame,graph.words,
        rest.first,rest.first_memory,rest.first_residents,rest.registry_history,rest.object_live,rest.physical_cells,rest.cell_object,
        rest.early_head,rest.early_tail,rest.early_queue)
    physical=physical_from_stopped_history(d,out,p,early,late,r,edges,cells,objects,exact,actual)
    return GraphPhysical(graph,physical.left,physical.right)
