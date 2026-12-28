"""The marks that the runtime puts on the bytes of a word when it looks for one.

Written by ``python -m pcc.proof.extract_first_byte``. Do not edit: change the
runtime and write it again. A word is the list of its bytes, the lowest first.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def owed(borrow: Bool) -> Nat:
    return 1 if borrow else 0


def borrows(a: Nat, b: Nat, borrow: Bool) -> Bool:
    return a < b + owed(borrow)


def less(a: Nat, b: Nat, borrow: Bool) -> Nat:
    """The byte of a difference, after the byte below it has taken its borrow."""
    return monus(a + (256 if borrows(a, b, borrow) else 0), b + owed(borrow))


def marked(differ: Nat, borrow: Bool) -> Bool:
    """``(FEW - differ) & differ & TOPS`` in one byte: its top bit."""
    return 128 <= less(254, differ, borrow) and 128 <= differ


def goes_on(differ: Nat, borrow: Bool) -> Bool:
    return borrows(254, differ, borrow)


def under(mark: Bool, borrow: Bool) -> Nat:
    """``(lowest - 1) & (lowest ^ -1) & ONES`` in one byte: its lowest bit. ``lowest`` has 1 for a mark."""
    match mark, borrow:
        case True, True:
            return 0
        case True, False:
            return 0
        case False, True:
            return 1
        case False, False:
            return 0


def counted(ones: Nat) -> Nat:
    """The top byte of ``below * ONES``, where this many of the lowest bytes of ``below`` are 1."""
    match ones:
        case 0:
            return 0
        case 1:
            return 1
        case 2:
            return 2
        case 3:
            return 3
        case 4:
            return 4
        case 5:
            return 5
        case 6:
            return 6
        case 7:
            return 7
        case _:
            return 0
