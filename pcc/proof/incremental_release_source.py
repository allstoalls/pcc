"""Actual incremental release head ownership projection.

The concurrent scanner's positive counted hold is returned by CAS when
count>1, or, at count==1, transferred unchanged into a private 16-byte
record. Count<=0 and failed allocation fail-stop without user dispatch.
The producer initializes the record's object word and refreshes its
next word before each acq_rel CAS; only CAS success publishes it.
It never dereferences the observed head, so reuse of an address
between attempts cannot create a dangling next pointer on success:
the pointer then denotes the *current* published head. Record allocation
must be fresh/disjoint from all live/private records.

The sole detacher first checks all three actual local lease predicates;
when blocked, it preserves the head and re-requests a gate (atomic OR,
without clearing other pending bits). Only the unlocked path atomically
exchanges the head with zero, obtains its exclusive private chain,
loads the next pointer before running decref, and frees each record
once. Other producers publish only to the shared head, never modify
detached records. The gate reader does not mutate the head. Shutdown
calls this same checked detacher after releasing its lifecycle gate.
Queue transitions abstract atomic linearization; successful malloc,
legitimate counted owners, platform atomic memory order and exact
thread depth contracts are required. The number of failed CAS attempts
and eventual user callback completion are not bounded here.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat
from pcc.proof.lists import append


def blocked(park: Nat,graph: Nat,world: Nat) -> Bool:
    return park!=0 or graph!=0 or world!=0


def publish(head: list[Nat],owner: Nat,success: Bool) -> list[Nat]:
    return [owner,*head] if success else head


def shared_after_detach(head: list[Nat],park: Nat,graph: Nat,world: Nat) -> list[Nat]:
    return head if blocked(park,graph,world) else []


def detached_after(head: list[Nat],private: list[Nat],park: Nat,graph: Nat,world: Nat) -> list[Nat]:
    return private if blocked(park,graph,world) else append(head,private)


def returned_after_one(owner: Nat,returned: list[Nat]) -> list[Nat]:
    return [owner,*returned]
