"""Bundle the mixed physical history and actual array hold for one deal.

The indexed answer is the actual source flag/hold call on the preceding
physical registry memory. The recorded roots and owner ledger describe
the same deal that consumes the stopped snapshot. No independent
post-hold Sound or history is stored in this input.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,nonneg
from pcc.proof.prelude import Eq,And,List
from pcc.proof.memory import Flags,Count,is_gone
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_hold import Answered,raised
from pcc.proof.collector_selection_hold import flag_hold_source
from pcc.proof.collector_batch import length
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,Residents
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_mixed_cell_lifecycle import Mixed
from pcc.proof.gc_mixed_lifecycle_live import mixed_roster
from pcc.proof.gc_collector_hold_history import hold_all
from pcc.proof.gc_root_inventory_ledger import SlotCredits,GroupCredits,FrameCredits,inventory_refs
from pcc.proof.gc_root_publication_ledger import Ledger
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal
from pcc.proof.gc_mixed_hold_snapshot import stopped_mixed_hold


class MixedHoldInput[d:Deal](Data):pass


@dataclass(frozen=True)
class HeldInput[d:Deal](MixedHoldInput[d]):
    start:Heap
    initial_r:Registry
    initial_edges:List[Edge]
    initial_cells:CellTable
    h:Heap
    r:Registry
    cells:CellTable
    initial:JointObservation[start,initial_r,initial_edges]
    cell_start:CellAgreement(start,initial_r.memory,initial_cells)
    objects:Fn[Nat,Bool]
    object_start:ObjectLive(start,initial_r.memory,objects)
    history:Mixed[start,initial_r,initial_edges,initial_cells,h,r,snapshot_edges(d),cells]
    flags:Fn[Nat,Flags]
    fuel:Nat
    answer:Answered[row_ground(d.j.s.w,d.j.s.k,h.live,r.memory),flags,raised(h.counts,d.items),nonneg(0),
        flag_hold_source(row_ground(d.j.s.w,d.j.s.k,h.live,r.memory),r.memory,d.j.desk,d.j.start,length(d.items),fuel)]
    once:Once(d.items)
    live:Pi[Nat,lambda q:Fn[Eq[listed(q,d.items),True],Eq[h.live(q),True]]]
    fresh:Pi[Nat,lambda q:Eq[h.held(q),False]]
    same_memory:Eq[answer.after,d.j.s.base]
    actual_roster:Pi[Nat,lambda q:Eq[d.live(q),
        mixed_roster(start,initial_r,initial_edges,initial_cells,h,r,snapshot_edges(d),cells,history,objects)(q)
            and not is_gone(answer.after.heap(q)(0))]]
    header:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.base.heap(q)(0),Count(nonneg(d.counts(q)))]]]
    absent:Pi[Nat,lambda q:Fn[Eq[d.live(q),False],Eq[d.counts(q),0]]]
    roots:Roots
    own:Fn[Nat,Flags]
    same_roots:Pi[Nat,lambda q:Eq[d.rooted(q),is_root(roots,own,q)]]
    pins:SlotCredits[hold_all(h,d.items),roots.pins]
    stack:FrameCredits[hold_all(h,d.items),roots.stack]
    frames:GroupCredits[hold_all(h,d.items),roots.frames]
    waiting:GroupCredits[hold_all(h,d.items),roots.waiting]
    handles:SlotCredits[hold_all(h,d.items),roots.handles]
    temporary:Nat
    other:Fn[Nat,Nat]
    ledger:Ledger(hold_all(h,d.items),inventory_refs(hold_all(h,d.items),roots,pins,stack,frames,waiting,handles),temporary,other)


def observed_input(d:Deal,data:MixedHoldInput[d])->And[
        SourceHistory[data.start,hold_all(data.h,d.items)],
        And[RegistryHistory[data.initial_r,Image(data.answer.after,data.r.block_of,data.r.read)],
            And[Residents(Image(data.answer.after,data.r.block_of,data.r.read)),Sound[before(observed_deal(d))]]]]:
    return stopped_mixed_hold(d,data.start,data.initial_r,data.initial_edges,data.initial_cells,data.h,data.r,data.cells,
        data.initial,data.cell_start,data.objects,data.object_start,data.history,data.flags,nonneg(0),
        flag_hold_source(row_ground(d.j.s.w,d.j.s.k,data.h.live,data.r.memory),data.r.memory,d.j.desk,d.j.start,length(d.items),data.fuel),
        data.answer,data.once,data.live,data.fresh,data.same_memory,data.actual_roster,data.header,data.absent,data.roots,data.own,data.same_roots,
        data.pins,data.stack,data.frames,data.waiting,data.handles,data.temporary,data.other,data.ledger)
