"""Linear owner transfer, actual scope order, and FIFO conservation."""
from __future__ import annotations
from pcc.proof.deferred_drop_scope_source import (
    Event, Open, Close, RunUser, Disposal, Drain, allowed, next_scope, source_scope,
    may_defer, enqueue,
)
from pcc.proof.lists import append, length, length_append
from pcc.proof.prelude import And, Both, Eq, Refl, trans, List
from pcc.proof.runtime import Bool, Nat, Fn, linear, suc
from pcc.proof.collection import Edge, Exact, reclaimed
from pcc.proof.collector_safety import Marked
from pcc.proof.private_return import private_hold_survives_next_collection


def allowed_run(active: Bool,events: list[Event]) -> Bool:
    match events:
        case []:
            return not active
        case [event,*rest]:
            return allowed(active,event) and allowed_run(next_scope(active,event),rest)


def actual_scope_balanced(user: Bool) -> Eq[allowed_run(False,source_scope(user)),True]:
    match user:
        case False:
            return Refl()
        case True:
            return Refl()


def last_owner_transfer() -> And[Eq[may_defer(True,True,1),True],
        Eq[0+1,1]]:
    # Logical debit of the original reference, actual count unchanged:
    # the local FIFO now has its one counted owner.
    return Both(Refl(),Refl())


def no_transfer_outside_stop(active: Bool,count: Nat) -> Eq[
        may_defer(active,False,count),False]:
    match active:
        case False:
            return Refl()
        case True:
            return Refl()


def enqueue_exactly_one(items: list[Nat],owner: Nat) -> Eq[
        length(enqueue(items,owner)),suc(length(items))]:
    return length_append(items,[owner])


def physically_held_after_debit(other_owners: Nat,queue_owners: Nat) -> And[
        Eq[other_owners+suc(queue_owners),suc(other_owners+queue_owners)],
        Eq[1<=other_owners+suc(queue_owners),True]]:
    return Both(linear(),linear())


def fifo_append_order(head: Nat,rest: list[Nat],owner: Nat) -> Eq[
        enqueue([head,*rest],owner),[head,*enqueue(rest,owner)]]:
    return Refl()

def transfer_requires_no_previous_queue_owner(logical: Nat,queued: Nat,
        owner: Eq[1<=logical,True],physical: Eq[logical+queued,1]) -> And[
        Eq[logical,1],Eq[queued,0]]:
    # A raw queue record is an actual counted owner, not a zero-count
    # pointer. With one legitimate owner to consume and physical count 1,
    # there cannot already be another queue owner for this identity.
    return Both(linear(owner,physical),linear(owner,physical))


def ordinary_debit_preserves_refinement(logical: Nat,queued: Nat) -> Eq[
        suc(logical)+queued, suc(logical+queued)]:
    return linear()


def release_finishes_transferred_count(logical: Nat,other: Nat) -> Eq[
        logical+suc(other),suc(logical+other)]:
    return linear()


def queued_hold_is_outside_owner_of_next_collection(
        batch: Fn[Nat,Bool],edges: List[Edge],owners: Fn[Nat,Nat],counts: Fn[Nat,Nat],
        held: Fn[Nat,Bool],rooted: Fn[Nat,Bool],finalized: Fn[Nat,Bool],marked: Fn[Nat,Bool],
        exact: Exact(edges,owners,counts,held),
        done: Marked[batch,edges,counts,held,rooted,finalized,marked],v: Nat,
        other: Nat,more: Nat,physical_owner: Eq[owners(v),other+suc(more)]) -> Eq[reclaimed(batch,marked,v),False]:
    return private_hold_survives_next_collection(batch,edges,owners,counts,held,rooted,finalized,marked,
        exact,done,v,other,more,physical_owner)
