"""The stores that fill a constant number of bytes, translated from the backend's source.

Written by ``python -m pcc.proof.extract_filled_bytes``. Do not edit: change the
backend and write it again.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def store_place(filled: Nat, count: Nat) -> Nat:
    """Where the next store of 16 bytes goes."""
    return filled if filled + 16 <= count else monus(count, 16)


def stored(turns: Nat, filled: Nat, count: Nat, byte: Nat) -> Bool:
    """Whether one of the next ``turns`` stores writes this byte."""
    match turns:
        case 0:
            return False
        case _:
            if filled < count:
                if store_place(filled, count) <= byte and byte < store_place(filled, count) + 16:
                    return True
                return stored(turns - 1, store_place(filled, count) + 16, count, byte)
            return False
