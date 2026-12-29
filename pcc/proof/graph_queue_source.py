"""Actual queue tail and publication cuts.

One context per lock word: immutable prefix search, then CAS on the exact
observed head. Successful publication prepends only a new key. Waiter
exchange appends, returning the former tail or null. Each predecessor
has at most one immediate successor waiting for NEXT publication; a
singleton head can clear tail by CAS. If the tail exchanged first, that
CAS fails and the head remains live until NEXT becomes visible. A follower
with READY=OWNER inherits word=1; an ASLEEP follower returns to head CAS
only after its predecessor leaves the condition mutex. The actual TLS
retirement refuses a linked node and checks no-park/thread admission.
These projections require fresh live node identities and atomic ordering,
proved in the respective ownership and memory-order modules.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool
from pcc.proof.prelude import Maybe, Just, Nothing
from pcc.proof.lists import append


def last(head: Nat,rest: list[Nat]) -> Nat:
    match rest:
        case []:
            return head
        case [next,*more]:
            return last(next,more)


def predecessor(queue: list[Nat]) -> Maybe[Nat]:
    match queue:
        case []:
            return Nothing()
        case [head,*rest]:
            return Just(last(head,rest))


def exchange(queue: list[Nat],new: Nat) -> list[Nat]:
    return append(queue,[new])


def tail_cas_may_detach(head: Nat,rest: list[Nat]) -> Bool:
    return last(head,rest)==head


def next_word(rest: list[Nat],published: Bool) -> Maybe[Nat]:
    match rest:
        case []:
            return Nothing()
        case [next,*_]:
            return Just(next) if published else Nothing()


def dequeued(head: Nat,rest: list[Nat]) -> list[Nat]:
    return rest
