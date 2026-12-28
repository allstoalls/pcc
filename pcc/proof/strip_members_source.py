"""The table of the ASCII characters to strip, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_strip_members``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Fn, Nat


def put(table: Fn[Nat, Nat], byte: Nat) -> Fn[Nat, Nat]:
    return lambda place: 1 if place == byte else table(place)


def members(table: Fn[Nat, Nat], text: list[Nat]) -> Fn[Nat, Nat]:
    match text:
        case []:
            return table
        case [byte, *rest]:
            return members(put(table, byte) if byte < 128 else table, rest)


def nothing(place: Nat) -> Nat:
    return 0


def taken(text: list[Nat], byte: Nat) -> Nat:
    """How many bytes a side of ``strip`` takes for a byte below 128."""
    return members(nothing, text)(byte)
