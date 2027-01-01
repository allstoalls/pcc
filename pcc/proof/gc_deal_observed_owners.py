"""Construct the disposal heap's counted owners from the actual snapshot."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,List
from pcc.proof.collection import Edge,Ref,Member,into
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collector_dispose import Deal,Dealt,before
from pcc.proof.collector_verdict import graph,listed
from pcc.proof.heap_safety import Sound
from pcc.proof.gc_observed_heap_sound import required,outside_credit,owners_from_counts,sound_from_observed_counts,covers_actual_external


def snapshot_edges(d:Deal)->List[Edge]:
    return graph(d.refs,d.items,d.others)


def observed_deal(d:Deal)->Deal:
    return Dealt(d.j,d.active,d.g,d.counts,d.m,d.live,
        owners_from_counts(snapshot_edges(d),d.counts,lambda q:listed(q,d.items)),
        d.rooted,d.finalized,d.refs,d.owned,d.items,d.others,d.final,d.spare)


def observed_deal_sound(d:Deal,
        covered:Pi[Nat,lambda q:Eq[required(into(snapshot_edges(d),q),listed(q,d.items))<=d.counts(q),True]],
        sources:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),snapshot_edges(d)],Eq[d.live(s),True]]]],
        targets:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),snapshot_edges(d)],Eq[d.live(v),True]]]],
        counted_live:Pi[Nat,lambda q:Fn[Eq[1<=d.counts(q),True],Eq[d.live(q),True]]],
        root_live:Pi[Nat,lambda q:Fn[Eq[d.rooted(q),True],Eq[d.live(q),True]]],
        hold_live:Pi[Nat,lambda q:Fn[Eq[listed(q,d.items),True],Eq[d.live(q),True]]])->Sound[before(observed_deal(d))]:
    return sound_from_observed_counts(d.live,d.counts,lambda q:listed(q,d.items),d.rooted,
        snapshot_edges(d),covered,sources,targets,counted_live,root_live,hold_live)


def observed_deal_covers_external(d:Deal,q:Nat,external:Nat,
        covered:Eq[counted(external,into(snapshot_edges(d),q),listed(q,d.items))<=d.counts(q),True])->Eq[
        external<=observed_deal(d).owners(q),True]:
    return covers_actual_external(d.counts(q),into(snapshot_edges(d),q),listed(q,d.items),external,covered)
