"""What a thread drops from its young log, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_swept_log``. Do not edit: change
``freestanding_gc_tracking.py`` and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def dropped(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], address: Nat) -> Bool:
    """Whether ``_young_log_sweep`` leaves an entry out: ``living`` is a cell
    with an object, ``wanted`` one whose object is tracked and young, and
    ``cell`` any cell."""
    return not wanted(address) if living(address) else cell(address)


def write(log: Fn[Nat, Nat], place: Nat, address: Nat) -> Fn[Nat, Nat]:
    return lambda other: address if other == place else log(other)


def swept(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, kept: Nat, left: Nat) -> Fn[Nat, Nat]:
    """The log after its last ``left`` entries, from ``place`` on, are looked
    at, when ``kept`` of those before stay. Entry ``n`` stands in chunk
    ``n // 1018`` of the chain at ``n % 1018``."""
    match left:
        case 0:
            return log
        case _:
            return (swept(living, wanted, cell, log, place + 1, kept, left - 1) if dropped(living, wanted, cell, log(place)) else
                    swept(living, wanted, cell, write(log, kept, log(place)), place + 1, kept + 1, left - 1))


def staying(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, kept: Nat, left: Nat) -> Nat:
    """How many entries the log has then."""
    match left:
        case 0:
            return kept
        case _:
            return (staying(living, wanted, cell, log, place + 1, kept, left - 1) if dropped(living, wanted, cell, log(place)) else
                    staying(living, wanted, cell, write(log, kept, log(place)), place + 1, kept + 1, left - 1))
