"""The addresses that are not null, translated from the optimizer's source.

Written by ``python -m pcc.proof.extract_field_address``. Do not edit: change the
optimizer and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def of_a_field(offset: Nat) -> Bool:
    """Whether a constant offset behind a pointer is taken for that of a field."""
    return 0 < offset and offset < 4294967296
