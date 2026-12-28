"""The operations on an index that an address does by itself, as the x86-64 back end takes them.

Written by ``python -m pcc.proof.extract_address_sum``. Do not edit: change the
back end and write it again. A number of 64 bits is below 2 ** 64.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Data, Nat


def word(n: Nat) -> Nat:
    return n % 18446744073709551616


class Step(Data):
    """An operation whose result is the index of an address."""


@dataclass(frozen=True)
class Sum(Step):
    """Plus a number, or minus one, which is plus the word of its negative."""

    n: Nat


@dataclass(frozen=True)
class Mul2(Step):
    """``mul`` by 2."""


@dataclass(frozen=True)
class Mul4(Step):
    """``mul`` by 4."""


@dataclass(frozen=True)
class Mul8(Step):
    """``mul`` by 8."""


@dataclass(frozen=True)
class Shl1(Step):
    """``shl`` by 1."""


@dataclass(frozen=True)
class Shl2(Step):
    """``shl`` by 2."""


@dataclass(frozen=True)
class Shl3(Step):
    """``shl`` by 3."""


def result(step: Step, x: Nat) -> Nat:
    """What the operation gives."""
    match step:
        case Sum(n):
            return word(x + n)
        case Mul2():
            return word(x * 2)
        case Mul4():
            return word(x * 4)
        case Mul8():
            return word(x * 8)
        case Shl1():
            return word(x * 2)
        case Shl2():
            return word(x * 4)
        case Shl3():
            return word(x * 8)


def multiplier(step: Step) -> Nat:
    """By what ``_index_step`` multiplies the scale."""
    match step:
        case Sum(n):
            return 1
        case Mul2():
            return 2
        case Mul4():
            return 4
        case Mul8():
            return 8
        case Shl1():
            return 2
        case Shl2():
            return 4
        case Shl3():
            return 8


def added(step: Step) -> Nat:
    """What it adds to the index."""
    match step:
        case Sum(n):
            return n
        case Mul2():
            return 0
        case Mul4():
            return 0
        case Mul8():
            return 0
        case Shl1():
            return 0
        case Shl2():
            return 0
        case Shl3():
            return 0


def scale_after(step: Step, scale: Nat) -> Nat:
    """``scale * multiplier``"""
    return scale * multiplier(step)


def displacement_after(step: Step, scale: Nat, displacement: Nat) -> Nat:
    """``displacement + added * scale``"""
    return displacement + added(step) * scale
