"""The list and the trim queue of a slab after cells were put back.

Written by ``python -m pcc.proof.extract_carved_cells``. Do not edit: change
the allocator and write it again.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def wanted(free: Nat, cells: Nat) -> Nat:
    return 3 if cells <= free else (2 if cells <= free * 2 else (1 if 0 < free else 0))


def asked(sparse: Bool, same: Bool, mark: Bool) -> Bool:
    return (True if (False if same else True) else mark) if sparse else False


def queues(free: Nat, cells: Nat, previous: Nat) -> Bool:
    """Whether placing the slab puts it in the trim queue."""
    return asked(wanted(free, cells) == 2, previous == wanted(free, cells),
                 True if free == monus(cells, 1) else free == cells * 3 // 4)


def list_after(cells: Nat, puts: Nat) -> Nat:
    """The slab's list after ``puts`` cells went back one by one, from none."""
    match puts:
        case 0:
            return 0
        case _:
            return wanted(puts, cells)


def queued_after(cells: Nat, queued: Bool, puts: Nat) -> Bool:
    match puts:
        case 0:
            return queued
        case _:
            return True if queues(puts, cells, list_after(cells, puts - 1)) else queued_after(cells, queued, puts - 1)


def list_at_once(cells: Nat, free: Nat) -> Nat:
    return wanted(free, cells)


def queued_at_once(cells: Nat, queued: Bool, free: Nat) -> Bool:
    return True if queues(free, cells, 0) else queued
