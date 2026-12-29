"""Private survivor owners survive a new collection; return restores leases."""
from __future__ import annotations
from pcc.proof.collection import Edge, Exact, reclaimed, look
from pcc.proof.collector_safety import Marked, unowned
from pcc.proof.heap_safety import owner_clash
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, List, Refl, absurd
from pcc.proof.runtime import Bool, Fn, Nat, linear, suc
from pcc.proof.private_return_source import (
    table_at_release, world_at_release, table_at_return, world_at_return,
)
from pcc.proof.table_callback_handoff import (
    releases_every_level, world_releases_every_level, callback_restores_depth, world_restores_depth,
)


def tail_with_survivors_is_open(more: Nat,table: Nat,world: Nat) -> And[
        Eq[table_at_release(suc(more),0,table),0],
        Eq[world_at_release(suc(more),0,world),0]]:
    return Both(releases_every_level(table),world_releases_every_level(world))


def tail_with_deferred_drops_is_open(more: Nat,table: Nat,world: Nat) -> And[
        Eq[table_at_release(0,suc(more),table),0],
        Eq[world_at_release(0,suc(more),world),0]]:
    return Both(releases_every_level(table),world_releases_every_level(world))


def tail_returns_caller_depths(survivors: Nat,drops: Nat,table: Nat,world: Nat) -> And[
        Eq[table_at_return(survivors,drops,table),table],
        Eq[world_at_return(survivors,drops,world),world]]:
    match survivors,drops:
        case 0,0:
            return Both(Refl(),Refl())
        case 0,_:
            return Both(callback_restores_depth(table),world_restores_depth(world))
        case _,_:
            return Both(callback_restores_depth(table),world_restores_depth(world))


def empty_tail_does_not_open(table: Nat,world: Nat) -> And[
        Eq[table_at_release(0,0,table),table],Eq[world_at_release(0,0,world),world]]:
    return Both(Refl(),Refl())


def private_hold_survives_next_collection(
        batch: Fn[Nat,Bool], edges: List[Edge], owners: Fn[Nat,Nat], counts: Fn[Nat,Nat],
        held: Fn[Nat,Bool], rooted: Fn[Nat,Bool], finalized: Fn[Nat,Bool], marked: Fn[Nat,Bool],
        exact: Exact(edges,owners,counts,held),
        done: Marked[batch,edges,counts,held,rooted,finalized,marked], v: Nat,
        external: Nat, private: Nat,
        owned: Eq[owners(v),external+suc(private)]) -> Eq[reclaimed(batch,marked,v),False]:
    """Any later exact mark sees the still-outstanding prior collection
    hold as an outside owner, irrespective of current edges/other owners.

    Only the releasing collector may discharge its private hold. The
    theorem is parameterized by all changes to the other owners; it does
    not assume a frozen mutator graph.
    """
    match look(reclaimed(batch,marked,v)):
        case Inr(stays):
            return stays
        case Inl(gone):
            return absurd(owner_clash(owners(v),linear(owned),
                unowned(batch,edges,owners,counts,held,rooted,finalized,marked,exact,done,v,gone)))
