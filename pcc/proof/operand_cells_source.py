"""The stack of operand cells, read from the code generator.

Written by ``python -m pcc.proof.extract_operand_cells``. Do not edit: change
the code generator and write it again.

``ended`` says of each cell whether an end was written for the owner that it
has. ``cursor`` is the first cell that no operand has.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def when_taken() -> Bool:
    return False


def when_new() -> Bool:
    return False


def when_ended() -> Bool:
    return True


def give_back(ended: Fn[Nat, Bool], start: Nat, result: Nat, cursor: Nat) -> Nat:
    """``result`` is the index of the cell that has the value, or none of them."""
    match cursor:
        case 0:
            return 0
        case _:
            if start < cursor and ended(cursor - 1) and (not cursor - 1 == result):
                return give_back(ended, start, result, cursor - 1)
            return cursor


def leaves(ended: Bool) -> Bool:
    """Whether a cell leaves the stack when its statement is over."""
    return not ended
