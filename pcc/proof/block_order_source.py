"""The order of a function's blocks, translated from the backend's source.

Written by ``python -m pcc.proof.extract_block_order``. Do not edit: change the
backend and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def placed(order: list[Nat], block: Nat) -> Bool:
    """The mark of a block: it is set where the block is put into the order."""
    match order:
        case []:
            return False
        case [last, *before]:
            return True if last == block else placed(before, block)


def put(order: list[Nat], tries: list[Nat]) -> list[Nat]:
    """The order, the last block first, after these blocks have been tried one after the other."""
    match tries:
        case []:
            return order
        case [block, *more]:
            return put(order, more) if placed(order, block) else put([block, *order], more)
