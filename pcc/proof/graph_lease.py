"""An actual acquired graph lock owns a no-park level.

The packed word project's radix and guarded arithmetic match the source.
A queued waiter and the physically released deferred-tripwire path each
retain a lease before/after graph depth itself is zero. The graph
critical section has positive no-park depth and cannot reach a park via
ordinary safepoint. Caller-owned other leases are not consumed by graph
release. Physical admission, registration and actual queue handoff remain
separate synchronized effects.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import monus_back, nat_eq_true
from pcc.proof.collector_refinement import differ
from pcc.proof.graph_lease_source import (
    direct_acquire, enter_no_park, graph_depth, graph_mask, leave_graph,
    leave_no_park, may_poll, may_suspend, nested_acquire, park_depth, park_mask, radix,
)
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import And, Both, Eq, Refl, cong, trans
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite, suc


class Lease(Data):
    pass


@dataclass(frozen=True)
class Idle(Lease):
    pass


@dataclass(frozen=True)
class Waiting(Lease):
    pass


@dataclass(frozen=True)
class Locked(Lease):
    more: Nat


@dataclass(frozen=True)
class PhysicallyReleased(Lease):
    pass


def depth(lease: Lease) -> Nat:
    match lease:
        case Locked(more):
            return suc(more)
        case _:
            return 0


def owns_level(lease: Lease) -> Nat:
    match lease:
        case Idle():
            return 0
        case _:
            return 1


def park_count(other: Nat,lease: Lease) -> Nat:
    return other+owns_level(lease)


def packed(other: Nat,lease: Lease,high: Nat) -> Nat:
    return radix()*(radix()*high+depth(lease))+park_count(other,lease)


def source_mask_geometry() -> And[Eq[park_mask(),radix()-1],Eq[graph_mask(),radix()*(radix()-1)]]:
    return Both(Refl(),Refl())


def read_park(other: Nat,lease: Lease,high: Nat,room: Eq[park_count(other,lease)<radix(),True]) -> Eq[
        park_depth(packed(other,lease,high)),park_count(other,lease)]:
    return division_unique(packed(other,lease,high),radix(),radix()*high+depth(lease),
        park_count(other,lease),Refl(),room,Refl()).right


def read_graph(other: Nat,lease: Lease,high: Nat,room: Eq[park_count(other,lease)<radix(),True],
        graph_room: Eq[depth(lease)<radix(),True]) -> Eq[
        graph_depth(packed(other,lease,high)),depth(lease)]:
    first=division_unique(packed(other,lease,high),radix(),radix()*high+depth(lease),
        park_count(other,lease),Refl(),room,Refl()).left
    return trans(cong(lambda n:n%radix(),first),
        division_unique(radix()*high+depth(lease),radix(),high,depth(lease),Refl(),graph_room,Refl()).right)


def start_direct(other: Nat,high: Nat) -> Eq[direct_acquire(packed(other,Idle(),high)),packed(other,Locked(0),high)]:
    return linear()


def start_queue(other: Nat,high: Nat) -> Eq[enter_no_park(packed(other,Idle(),high)),packed(other,Waiting(),high)]:
    return linear()


def grant_queued(other: Nat,high: Nat) -> Eq[nested_acquire(packed(other,Waiting(),high)),packed(other,Locked(0),high)]:
    return linear()


def recurse_lock(other: Nat,more: Nat,high: Nat) -> Eq[
        nested_acquire(packed(other,Locked(more),high)),packed(other,Locked(suc(more)),high)]:
    return linear()


def return_nested(other: Nat,more: Nat,high: Nat) -> Eq[
        leave_graph(packed(other,Locked(suc(more)),high)),packed(other,Locked(more),high)]:
    return linear()


def physical_release(other: Nat,high: Nat) -> Eq[
        leave_graph(packed(other,Locked(0),high)),packed(other,PhysicallyReleased(),high)]:
    return linear()


def finish_release(other: Nat,high: Nat) -> Eq[
        leave_no_park(packed(other,PhysicallyReleased(),high)),packed(other,Idle(),high)]:
    return linear()


def held_barred(other: Nat,more: Nat,high: Nat,room: Eq[park_count(other,Locked(more))<radix(),True]) -> Eq[
        may_poll(packed(other,Locked(more),high)),False]:
    return rewrite(read_park(other,Locked(more),high,room),differ(park_count(other,Locked(more)),0,lambda e:linear(e)))


def waiting_barred(other: Nat,high: Nat,room: Eq[park_count(other,Waiting())<radix(),True]) -> Eq[
        may_poll(packed(other,Waiting(),high)),False]:
    return rewrite(read_park(other,Waiting(),high,room),differ(park_count(other,Waiting()),0,lambda e:linear(e)))


def released_barred(other: Nat,high: Nat,room: Eq[park_count(other,PhysicallyReleased())<radix(),True]) -> Eq[
        may_poll(packed(other,PhysicallyReleased(),high)),False]:
    return rewrite(read_park(other,PhysicallyReleased(),high,room),differ(park_count(other,PhysicallyReleased()),0,lambda e:linear(e)))

def direct_fits(other: Nat,room: Eq[other<radix()-1,True]) -> And[
        Eq[park_count(other,Locked(0))<radix(),True],Eq[depth(Locked(0))<radix(),True]]:
    return Both(linear(room),Refl())


def nested_fits(other: Nat,more: Nat,park: Eq[park_count(other,Locked(more))<radix(),True],
        room: Eq[depth(Locked(more))<radix()-1,True]) -> And[
        Eq[park_count(other,Locked(suc(more)))<radix(),True],
        Eq[depth(Locked(suc(more)))<radix(),True]]:
    return Both(park,linear(room))


def queued_fits(other: Nat,park: Eq[park_count(other,Waiting())<radix(),True]) -> And[
        Eq[park_count(other,Locked(0))<radix(),True],Eq[depth(Locked(0))<radix(),True]]:
    return Both(park,Refl())


def enter_other(other: Nat,lease: Lease,high: Nat) -> Eq[
        enter_no_park(packed(other,lease,high)),packed(suc(other),lease,high)]:
    return linear()


def exit_other(other: Nat,lease: Lease,high: Nat) -> Eq[
        leave_no_park(packed(suc(other),lease,high)),packed(other,lease,high)]:
    return linear()


def locked_cannot_suspend(other: Nat,more: Nat,high: Nat,scheduler: Bool,blocking: Bool,
        room: Eq[park_count(other,Locked(more))<radix(),True]) -> Eq[
        may_suspend(packed(other,Locked(more),high),scheduler,blocking),False]:
    return rewrite(held_barred(other,more,high,room),Refl())


def waiting_cannot_suspend(other: Nat,high: Nat,scheduler: Bool,blocking: Bool,
        room: Eq[park_count(other,Waiting())<radix(),True]) -> Eq[
        may_suspend(packed(other,Waiting(),high),scheduler,blocking),False]:
    return rewrite(waiting_barred(other,high,room),Refl())


def deferred_release_cannot_suspend(other: Nat,high: Nat,scheduler: Bool,blocking: Bool,
        room: Eq[park_count(other,PhysicallyReleased())<radix(),True]) -> Eq[
        may_suspend(packed(other,PhysicallyReleased(),high),scheduler,blocking),False]:
    return rewrite(released_barred(other,high,room),Refl())
