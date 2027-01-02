"""What the thread kernel asks before a thread runs alone and before another one runs.

Written by ``python -m pcc.proof.extract_one_runs``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def begins_alone() -> Bool:
    """The word becomes 1 where no other thread runs, none waits to run and the caller holds no lock."""
    return True


def ends_outside_transactions() -> Bool:
    """The word becomes 0 where the thread is inside no transaction that left its lock out."""
    return True


def wakes_after_the_end() -> Bool:
    """Each place that lets a thread run waits before that until the word is 0."""
    return True


def rests_after_the_end() -> Bool:
    """Each place that takes a thread away writes the word 0 before."""
    return True


def lock_asks_the_word() -> Bool:
    """A lock is left out if the word is 1, and counted then, and the unlock asks the same."""
    return True


def nobody_else_writes() -> Bool:
    """Every other write is a 0 where other threads may come to be, or a 1 where the process begins."""
    return True
