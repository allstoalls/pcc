"""How a write of a class leaves its method table, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_class_table``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def keeps_an_entry(entry: Bool, function: Bool) -> Bool:
    """``_class_method_alias_follow_locked``: an entry follows a function, and goes for anything else."""
    return entry and function


def written_together() -> Bool:
    """Whether the namespace, the table and the epoch change in one transaction, and the caller releases after it."""
    return True


def enters_under_the_lock() -> Bool:
    """Whether an attribute gets an entry only while the namespace has it, and the epoch then changes too."""
    return True


def epoch_before_the_lookup() -> Bool:
    """Whether a record has the epoch that was read before the lookup's transaction."""
    return True


def checked_and_counted_together() -> Bool:
    """Whether the epoch is checked and the attribute counted in one transaction that a writer waits for, or by the only thread."""
    return True


def nobody_else_enters() -> Bool:
    """Whether no other function stores in an entry of a table."""
    return True
