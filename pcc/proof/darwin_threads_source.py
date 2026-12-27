"""Where a program on macOS says how many threads it has.

Written by ``python -m pcc.proof.extract_darwin_threads``. Do not edit: change
the source and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def main_says_one_before_all() -> Bool:
    """A Python program's main writes 1 before it runs any code of the program."""
    return True


def runtime_start_says_more_first() -> Bool:
    """The runtime's one place that starts a thread has written -1."""
    return True


def runtime_announces_foreign_code() -> Bool:
    """The runtime writes -1 before it runs an extension or opens a library that is not quiet."""
    return True


def own_modules_are_quiet() -> Bool:
    """pcc's own modules can start no thread but through the runtime, or write -1 first."""
    return True


def modules_announce_foreign_code() -> Bool:
    """A module of the program that can call foreign code writes -1 before its first statement."""
    return True


def nobody_else_says_one() -> Bool:
    """1 is written over 0 by that main alone."""
    return True
