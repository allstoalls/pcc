"""What compiled code asks after a call that may raise, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_pending_exception``. Do not edit:
change the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def py_err_occurred(count: Nat, pending: Bool) -> Nat:
    """``count`` is the word of ``py_exc_pending_threads`` at byte 192, as it is read
    here; ``pending``: this thread's slot holds an exception."""
    if count == 0:
        return 0
    if not pending:
        return 0
    return 1


def number(holds: Bool) -> Nat:
    if holds:
        return 1
    return 0


def transition(count: Nat, was_set: Nat, now_set: Nat) -> Nat:
    """The count after ``_exc_pending_transition``."""
    if was_set == now_set:
        return count
    if count + now_set < was_set:
        # Below 0: the theorems leave no such count.
        return 0
    return count + now_set - was_set


def py_tls_exc_set(count: Nat, pending: Bool, given: Bool) -> Nat:
    """The count after it. ``given``: the argument is an exception, which the
    slot then holds; else the slot is empty."""
    if given:
        return transition(count, number(pending), 1)
    return transition(count, number(pending), 0)


def py_tls_exc_swap_slot(count: Nat, pending: Bool, given: Bool, rooted: Bool) -> Nat:
    """The count after it. ``given``: the caller's slot held an exception,
    which this thread's slot then holds; else this thread's slot is empty.
    ``rooted``: the slot is registered as a root."""
    if not given and not pending and not rooted:
        return count
    return transition(count, number(pending), number(given))
