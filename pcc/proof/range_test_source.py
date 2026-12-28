"""The comparison that asks whether an integer is from one number to another, as the optimizer writes it.

Written by ``python -m pcc.proof.extract_range_test``. Do not edit: change the
optimizer and write it again. All are counted from the least integer of a type
that has ``size`` of them.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, monus
from pcc.proof.runtime import Bool, Nat


def asks(size: Nat, positive: Eq[0 < size, True], x: Nat, low: Nat, high: Nat) -> Bool:
    """What the comparison answers."""
    return (
        x == low if low == high
        else x <= high if low == 0
        else low <= x if high + 1 == size
        else (x + monus(size, low)) % size < monus(high, low) + 1
    )
