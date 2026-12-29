"""Actual packed graph/no-park field project and successful updates.

The no-park field is the low 24 bits; graph nesting occupies the next
24. These source masks project into quotient/remainder over a positive
word (compiler bitfield semantics). Successful direct acquisition adds
both fields; queued acquisition already entered no-park, and increments
only graph depth. Nested acquisition/release changes just graph depth.
Outermost unlock physically releases or hands off first, then exits
no-park, including the deferred-tripwire wrapper path. Saturated depths
abort; high state bits, registration/queue ownership and caller lease
discipline remain separately witnessed.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat, Bool
from pcc.proof.prelude import monus


def radix() -> Nat:
    return 16777216


def park_mask() -> Nat:
    return 16777215


def graph_mask() -> Nat:
    return 281474959933440


def park_depth(word: Nat) -> Nat:
    return word % radix()


def graph_depth(word: Nat) -> Nat:
    return (word // radix()) % radix()


def direct_acquire(word: Nat) -> Nat:
    return word + 16777217


def nested_acquire(word: Nat) -> Nat:
    return word + 16777216


def enter_no_park(word: Nat) -> Nat:
    return word + 1


def leave_graph(word: Nat) -> Nat:
    return monus(word,16777216)


def leave_no_park(word: Nat) -> Nat:
    return monus(word,1)


def may_poll(word: Nat) -> Bool:
    return park_depth(word)==0


def may_suspend(word: Nat,scheduler_locked: Bool,blocking: Bool) -> Bool:
    return may_poll(word) and (not scheduler_locked and not blocking)
