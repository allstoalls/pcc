"""Who may start a collection, read from the runtime.

Written by ``python -m pcc.proof.extract_collection_entry``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def enters(collecting: Bool) -> Bool:
    """Whether a thread that has stopped the world goes on with its collection."""
    return not collecting


def begins_with_the_world_stopped() -> Bool:
    """The word becomes 1 in the stop that the thread has just made."""
    return True


def keeps_it_while_finalizers_run() -> Bool:
    """The world runs once within a collection, and the word is not written then."""
    return True


def ends_before_the_world_runs() -> Bool:
    """The word becomes 0 in the stop that ends the collection."""
    return True


def nobody_else_writes() -> Bool:
    """No other function of the runtime writes the word."""
    return True
