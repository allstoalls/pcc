"""Derive a real stopped disposal snapshot from the ordinary physical history.

The history ends at the same physical memory and edge roster consumed
by disposal. Its source history and count/edge agreement are produced
together. Registry liveness, actual collector holds and the stopped
root protection witnesses must still refer to that same snapshot.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,And,Both,List
from pcc.proof.memory import Memory,Count
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_verdict import listed
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal
from pcc.proof.gc_source_mutator_history import SourceHistory
from pcc.proof.gc_ordinary_physical_history import Observation,PhysicalHistory,observed_history
from pcc.proof.gc_snapshot_physical_agreement import sound_from_physical_snapshot


def actual_ordinary_snapshot(d:Deal,start:Heap,m:Memory,edges:List[Edge],h:Heap,
        initial:Observation[start,m,edges],
        history:PhysicalHistory[start,m,edges,h,d.j.s.base,snapshot_edges(d)],
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        header:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.base.heap(q)(0),Count(nonneg(d.counts(q)))]]],
        absent:Pi[Nat,lambda q:Fn[Eq[d.live(q),False],Eq[d.counts(q),0]]],
        holds:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        roots:Pi[Nat,lambda q:Fn[Eq[d.rooted(q),True],Eq[h.live(q),True]]])->And[
            SourceHistory[start,h],Sound[before(observed_deal(d))]]:
    actual=observed_history(start,m,edges,h,d.j.s.base,snapshot_edges(d),initial,history)
    return Both(actual.right,sound_from_physical_snapshot(d,h,actual.left.good,actual.left.words,
        lives,header,absent,actual.left.graph,holds,roots))
