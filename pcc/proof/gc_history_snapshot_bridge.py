"""Use the checked source-event segment to justify the next collection.

After a verified prior retirement the next ordinary mutator segment
starts from its Sound result, rather than requiring a new empty heap.
Exact stopped physical counts/edges/roots/hold agreement remains a
witness of that actual collection snapshot.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi
from pcc.proof.prelude import Eq
from pcc.proof.collection import Member,Ref,into
from pcc.proof.heap_safety import Heap,Sound,empty_heap,empty_good
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_verdict import listed
from pcc.proof.gc_deal_observed_owners import observed_deal,snapshot_edges
from pcc.proof.gc_snapshot_owner_agreement import agreement_sound
from pcc.proof.gc_source_mutator_history import SourceHistory,source_sound


def next_snapshot(start:Heap,h:Heap,d:Deal,history:SourceHistory[start,h],starting:Sound[start],
        counts:Pi[Nat,lambda q:Eq[d.counts(q),h.counts(q)]],
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        incoming:Pi[Nat,lambda q:Eq[into(snapshot_edges(d),q),into(h.edges,q)]],
        hold_bits:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        root_bits:Pi[Nat,lambda q:Eq[d.rooted(q),h.rooted(q)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda t:Fn[Member[Ref(s,t),snapshot_edges(d)],Member[Ref(s,t),h.edges]]]])->Sound[before(observed_deal(d))]:
    return agreement_sound(d,h,source_sound(start,h,history,starting),counts,lives,incoming,hold_bits,root_bits,edge_map)


def first_snapshot(h:Heap,d:Deal,history:SourceHistory[empty_heap(),h],
        counts:Pi[Nat,lambda q:Eq[d.counts(q),h.counts(q)]],
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        incoming:Pi[Nat,lambda q:Eq[into(snapshot_edges(d),q),into(h.edges,q)]],
        hold_bits:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        root_bits:Pi[Nat,lambda q:Eq[d.rooted(q),h.rooted(q)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda t:Fn[Member[Ref(s,t),snapshot_edges(d)],Member[Ref(s,t),h.edges]]]])->Sound[before(observed_deal(d))]:
    return next_snapshot(empty_heap(),h,d,history,empty_good(),counts,lives,incoming,hold_bits,root_bits,edge_map)
