"""Derive the actual stopped root snapshot from source ownership history.

The physical root visitor supplies a roster. Owning entries have their
counted credits, borrowed entries their protected live count, and static
entries their admitted storage. These per-entry contracts yield root
liveness rather than requiring an independent SlotsLive witness.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq
from pcc.proof.memory import Flags
from pcc.proof.collection import Ref,Member,into
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal
from pcc.proof.gc_source_mutator_history import SourceHistory,source_sound
from pcc.proof.gc_snapshot_root_refresh import refresh
from pcc.proof.gc_snapshot_owner_agreement import agreement_sound
from pcc.proof.gc_root_owner_witnesses import RootSlots,RootGroups,RootFrames,protected_root_refresh


def protected_source_snapshot(start:Heap,h:Heap,d:Deal,history:SourceHistory[start,h],starting:Sound[start],
        r:Roots,own:Fn[Nat,Flags],pins:RootSlots[h,r.pins],stack:RootFrames[h,r.stack],
        frames:RootGroups[h,r.frames],waiting:RootGroups[h,r.waiting],handles:RootSlots[h,r.handles],
        counts:Pi[Nat,lambda q:Eq[d.counts(q),h.counts(q)]],
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        incoming:Pi[Nat,lambda q:Eq[into(snapshot_edges(d),q),into(h.edges,q)]],
        hold_bits:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        root_bits:Pi[Nat,lambda q:Eq[d.rooted(q),is_root(r,own,q)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda q:Fn[Member[Ref(s,q),snapshot_edges(d)],Member[Ref(s,q),h.edges]]]])->Sound[
        before(observed_deal(d))]:
    prior=source_sound(start,h,history,starting)
    current=refresh(h,lambda q:is_root(r,own,q))
    good=protected_root_refresh(h,r,own,prior,pins,stack,frames,waiting,handles)
    return agreement_sound(d,current,good,counts,lives,incoming,hold_bits,root_bits,edge_map)
