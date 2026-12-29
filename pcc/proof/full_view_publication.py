"""Publication, invalidation, and revalidation of an owned full-view record."""
from __future__ import annotations
from pcc.proof.full_view_publication_source import (
    Publication,Slot,private_node,release_publish,release_remove_index,
    release_clear_identity,acquires_index,hold_result,held_count,eligible,
    PhaseBits,Bits,mark_reached,mark_grouped,mark_packed,
)
from pcc.proof.collection import Edge,Exact,reclaimed
from pcc.proof.collector_safety import Marked
from pcc.proof.private_return import private_hold_survives_next_collection
from pcc.proof.prelude import And,Both,Eq,Refl,List
from pcc.proof.runtime import Bool,Fn,Nat,linear,suc,rewrite


def release_then_acquire_initialized() -> And[
        Eq[acquires_index(release_publish(private_node())),True],
        Eq[release_publish(private_node()).initialized,True]]:
    return Both(Refl(),Refl())


def removed_index_is_miss() -> Eq[
        acquires_index(release_remove_index(release_publish(private_node()))),False]:
    return Refl()


def old_node_reader_retains_storage() -> And[
        Eq[release_clear_identity(release_remove_index(release_publish(private_node()))).block_alive,True],
        Eq[release_clear_identity(release_remove_index(release_publish(private_node()))).names_object,False]]:
    return Both(Refl(),Refl())


def retirement_first_refuses_hold(immortal: Bool,count: Nat) -> Eq[
        hold_result(release_clear_identity(release_remove_index(release_publish(private_node()))).names_object,
            immortal,count),0]:
    return Refl()


def live_identity_positive_count_takes_owner(n: Nat) -> And[
        Eq[hold_result(True,False,suc(n)),1],
        Eq[held_count(suc(n),hold_result(True,False,suc(n))),suc(suc(n))]]:
    return Both(Refl(),linear())


def last_release_has_started_not_resurrected() -> Eq[hold_result(True,False,0),0]:
    return Refl()


def immortal_requires_no_counted_owner(n: Nat) -> And[
        Eq[hold_result(True,True,n),2],Eq[held_count(n,hold_result(True,True,n)),n]]:
    return Both(Refl(),Refl())


def only_current_old_tracked_cells_admitted(tracked: Bool,young: Bool) -> Eq[
        eligible(False,tracked,young),False]:
    return Refl()


def new_young_tracking_cannot_enter_old_view(live: Bool) -> Eq[eligible(live,True,True),False]:
    match live:
        case False:
            return Refl()
        case True:
            return Refl()


def acquired_counted_scan_owner_survives_untrack_and_other_collection(
        batch: Fn[Nat,Bool],edges: List[Edge],owners: Fn[Nat,Nat],counts: Fn[Nat,Nat],
        held: Fn[Nat,Bool],rooted: Fn[Nat,Bool],finalized: Fn[Nat,Bool],marked: Fn[Nat,Bool],
        exact: Exact(edges,owners,counts,held),
        verdict: Marked[batch,edges,counts,held,rooted,finalized,marked],v: Nat,
        other: Nat,scan: Nat,physical: Eq[owners(v),other+suc(scan)]) -> Eq[
        reclaimed(batch,marked,v),False]:
    return private_hold_survives_next_collection(batch,edges,owners,counts,held,rooted,finalized,marked,
        exact,verdict,v,other,scan,physical)


def phase_updates_preserve_the_untrack_view_bit(bits: PhaseBits) -> And[
        Eq[mark_reached(bits).view,bits.view],And[Eq[mark_grouped(bits).view,bits.view],
        Eq[mark_packed(bits).view,bits.view]]]:
    return Both(Refl(),Both(Refl(),Refl()))
