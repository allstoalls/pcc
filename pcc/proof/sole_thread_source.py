"""Where the runtime says how many threads the process has.

Written by ``python -m pcc.proof.extract_sole_thread``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def entry_says_one_before_all() -> Bool:
    """The process entry writes 1 before any code but the thread pointer's."""
    return True


def start_says_more_first() -> Bool:
    """The one place that starts a thread has written -1."""
    return True


def foreign_code_starts_them_there() -> Bool:
    """A loaded library has no function that starts a thread but that place's."""
    return True


def nobody_else_writes() -> Bool:
    """The runtime writes no 1 over another value elsewhere."""
    return True
