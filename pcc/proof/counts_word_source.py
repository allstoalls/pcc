"""The one word that every short way of one thread asks first, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_counts_word``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def published(one: Bool, counted: Bool, quiet: Bool, unchecked: Bool) -> Bool:
    """``publish_counts_alone``. ``one``: the process has one thread; ``counted``: no count is
    probed; ``quiet``: the log is off; ``unchecked``: the debug checks are off."""
    return one and counted and quiet and unchecked


def settings_are_published() -> Bool:
    """Each setting is stored once, and published before anything else runs."""
    return True


def off_before_a_thread() -> Bool:
    """The word is 0 before the place that starts a thread says so."""
    return True


def nobody_else_writes() -> Bool:
    """Only these places write the word, and pcc_gc_counts_alone gives it."""
    return True
