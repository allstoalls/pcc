"""Which bytes a test of a str against a short literal loads.

Written by ``python -m pcc.proof.extract_text_pieces``. Do not edit: change
the code generator and write it again.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def size_of(count: Nat) -> Nat:
    """How many bytes each load reads."""
    return 8 if 8 <= count else (4 if 4 <= count else (2 if 2 <= count else 1))


def single(count: Nat) -> Bool:
    """Whether one load reads them all; else there are two."""
    return count == size_of(count)


def second_place(count: Nat) -> Nat:
    return monus(count, size_of(count))


def taken(count: Nat) -> Bool:
    """Literals that are compared like this."""
    return 1 <= count and count <= 16
