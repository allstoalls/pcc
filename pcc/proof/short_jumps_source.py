"""Which jumps of a text section take the short form, as the assembler decides it.

Written by ``python -m pcc.proof.extract_short_jumps``. Do not edit: change the
assembler and write it again. Places are those with all jumps long.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Data, Nat


class Jumps(Data):
    """The jumps of a section in order."""


@dataclass(frozen=True)
class Done(Jumps):
    """No more."""


@dataclass(frozen=True)
class Jump(Jumps):
    start: Nat
    end: Nat
    short: Bool
    rest: Jumps


def saving(start: Nat, end: Nat) -> Nat:
    """The bytes that a jump gives up when it is short."""
    return monus(monus(end, start), 2)


def given(jumps: Jumps, position: Nat) -> Nat:
    """What the short jumps that start before a position give up."""
    match jumps:
        case Done():
            return 0
        case Jump(start, end, short, rest):
            return (saving(start, end) if start < position and short else 0) + given(rest, position)


def moved(jumps: Jumps, position: Nat) -> Nat:
    """Where a position is afterwards."""
    return monus(position, given(jumps, position))


def near_ahead(jumps: Jumps, end: Nat, target: Nat) -> Bool:
    """A jump that ends at ``end`` reaches a target ahead of it with one signed byte."""
    return monus(monus(target, end), monus(given(jumps, target), given(jumps, end))) <= 127


def near_behind(jumps: Jumps, end: Nat, target: Nat) -> Bool:
    """The same for a target behind it. ``jumps`` has the jump as a short one."""
    return monus(monus(end, target), monus(given(jumps, end), given(jumps, target))) <= 128
