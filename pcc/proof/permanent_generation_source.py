"""What ``gc.freeze()`` and ``gc.unfreeze()`` do to an object, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_permanent_generation``. Do not edit:
change ``freestanding_gc_permanent.py`` and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


class Flags(Data):
    """Flags of an object's header."""


@dataclass(frozen=True)
class Marks(Flags):
    """The ones that matter here, of an object or in a mask."""

    tracked: Bool
    permanent: Bool
    young: Bool
    dying: Bool


def met(held: Flags, kept_out: Flags, apart: Bool, flags: Flags) -> Bool:
    """Whether ``_each`` changes an object: it has all flags of ``held`` and none of ``kept_out``."""
    match held:
        case Marks(a, b, c, d):
            match kept_out:
                case Marks(e, f, g, h):
                    match flags:
                        case Marks(tracked, permanent, young, dying):
                            return (((not a or tracked) and (not b or permanent) and (not c or young) and (not d or dying))
                                    and not ((e and tracked) or (f and permanent) or (g and young) or (h and dying)) and not apart)


def changed(taken: Flags, given: Flags, flags: Flags) -> Flags:
    """``(flags & ~taken) | given``."""
    match taken:
        case Marks(a, b, c, d):
            match given:
                case Marks(e, f, g, h):
                    match flags:
                        case Marks(tracked, permanent, young, dying):
                            return Marks(e or (not a and tracked), f or (not b and permanent), g or (not c and young), h or (not d and dying))


def each(held: Flags, kept_out: Flags, taken: Flags, given: Flags, apart: Bool, flags: Flags) -> Flags:
    """An object's flags after ``_each``."""
    return changed(taken, given, flags) if met(held, kept_out, apart, flags) else flags


def frozen(apart: Bool, flags: Flags) -> Flags:
    """An object after ``gc.freeze()``."""
    return each(Marks(True, False, False, False), Marks(False, False, False, True), Marks(True, False, True, False), Marks(False, True, False, False), apart, flags)


def moved(apart: Bool, flags: Flags) -> Nat:
    """What it takes off the count of tracked objects."""
    return 1 if met(Marks(True, False, False, False), Marks(False, False, False, True), apart, flags) else 0


def settled(apart: Bool, flags: Flags) -> Flags:
    """The first walk of ``gc.unfreeze()``: what is tracked again anyway."""
    return each(Marks(True, True, False, False), Marks(False, False, False, True), Marks(False, True, False, False), Marks(False, False, False, False), apart, flags)


def thawed(apart: Bool, flags: Flags) -> Flags:
    """An object after ``gc.unfreeze()``."""
    return each(Marks(False, True, False, False), Marks(False, False, False, True), Marks(False, True, False, False), Marks(True, False, False, False), apart, settled(apart, flags))


def returned(apart: Bool, flags: Flags) -> Nat:
    """What it adds to the count of tracked objects."""
    return 1 if met(Marks(False, True, False, False), Marks(False, False, False, True), apart, settled(apart, flags)) else 0
