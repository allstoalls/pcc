"""Refresh the modeled root bitmap from the stopped physical roster.

A boolean root bit is not a count of registered slots. It must not be
cleared solely because one slot was removed. At a stable stop, the real
root visitor supplies membership of the complete physical roster.
Refreshing that set preserves Sound if each currently named object has
storage. Counted owners and graph edges are unchanged.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,Refl
from pcc.proof.heap_safety import Heap,State,Sound,Good
from pcc.proof.collection import Member,Ref,into
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_verdict import listed
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal
from pcc.proof.gc_snapshot_owner_agreement import agreement_sound
from pcc.proof.gc_source_mutator_history import SourceHistory,source_sound


def refresh(h:Heap,roots:Fn[Nat,Bool])->Heap:
    return State(h.live,h.owners,h.counts,h.held,roots,h.edges)


def refresh_sound(h:Heap,roots:Fn[Nat,Bool],good:Sound[h],
        names_live:Pi[Nat,lambda q:Fn[Eq[roots(q),True],Eq[h.live(q),True]]])->Sound[refresh(h,roots)]:
    match good:
        case Good(exact,sources,targets,owned,_,holds):
            return Good(exact,sources,targets,owned,names_live,holds)


def observed_roots_snapshot(start:Heap,h:Heap,d:Deal,history:SourceHistory[start,h],starting:Sound[start],
        actual_roots_live:Pi[Nat,lambda q:Fn[Eq[d.rooted(q),True],Eq[h.live(q),True]]],
        counts:Pi[Nat,lambda q:Eq[d.counts(q),h.counts(q)]],
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        incoming:Pi[Nat,lambda q:Eq[into(snapshot_edges(d),q),into(h.edges,q)]],
        hold_bits:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda t:Fn[Member[Ref(s,t),snapshot_edges(d)],Member[Ref(s,t),h.edges]]]])->Sound[before(observed_deal(d))]:
    current=refresh(h,d.rooted)
    return agreement_sound(d,current,refresh_sound(h,d.rooted,source_sound(start,h,history,starting),actual_roots_live),
        counts,lives,incoming,hold_bits,lambda _:Refl(),edge_map)
