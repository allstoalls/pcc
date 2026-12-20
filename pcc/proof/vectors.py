"""Length-indexed vectors and finite positions for checked slot operations.

The checker rejects out-of-range indices. At run time, like other proof
families, the constructors erase their indices. Only checked terms carry
the totality guarantee.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Data, Nat, Type, suc


class Fin[n: Nat](Data):
    """A position strictly less than n."""


@dataclass(frozen=True)
class FZero[n: Nat](Fin[suc(n)]):
    pass


@dataclass(frozen=True)
class FSucc[n: Nat](Fin[suc(n)]):
    previous: Fin[n]


class Vec[A: Type, n: Nat](Data):
    """Exactly n values of A."""


@dataclass(frozen=True)
class VNil[A: Type](Vec[A, 0]):
    pass


@dataclass(frozen=True)
class VCons[A: Type, n: Nat](Vec[A, suc(n)]):
    head: A
    tail: Vec[A, n]


def lookup[A: Type, n: Nat](values: Vec[A, n], index: Fin[n]) -> A:
    match values, index:
        case (VCons(head, _), FZero()):
            return head
        case (VCons(_, tail), FSucc(previous)):
            return lookup(tail, previous)


def update[A: Type, n: Nat](values: Vec[A, n], index: Fin[n], value: A) -> Vec[A, n]:
    match values, index:
        case (VCons(_, tail), FZero()):
            return VCons(value, tail)
        case (VCons(head, tail), FSucc(previous)):
            return VCons(head, update(tail, previous, value))


def read_after_update[A: Type, n: Nat](
    values: Vec[A, n], index: Fin[n], value: A,
) -> Eq[lookup(update(values, index, value), index), value]:
    match values, index:
        case (VCons(_, _), FZero()):
            return Refl()
        case (VCons(_, tail), FSucc(previous)):
            return read_after_update(tail, previous, value)
