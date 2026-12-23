"""Induction and recursion that go down by a size or by a relation.

A checked function may call itself on a part of its argument. For any other
order, :func:`by_size` gives the step what is already known for every smaller
number, and :func:`by_relation` what is known below an item of a relation in
which every way down ends.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, absurd
from pcc.proof.runtime import Data, Fn, Level, Nat, Pi, Type, linear

__all__ = ["Ends", "Steps", "by_relation", "by_size", "less_ends", "measure_ends"]


def below[u: Level, P: Fn[Nat, Type[u]]](
    step: Pi[Nat, lambda n: Fn[Pi[Nat, lambda k: Fn[Eq[k < n, True], P(k)]], P(n)]], bound: Nat, k: Nat, less: Eq[k < bound, True]
) -> P(k):
    match bound:
        case 0:
            return absurd(linear(less))
        case _:
            return step(k)(lambda j: lambda e: below(step, bound - 1, j, linear(e, less)))


def by_size[u: Level, P: Fn[Nat, Type[u]]](
    step: Pi[Nat, lambda n: Fn[Pi[Nat, lambda k: Fn[Eq[k < n, True], P(k)]], P(n)]], n: Nat
) -> P(n):
    """``P(n)``, where the step may use ``P`` for every smaller number."""
    return below(step, n + 1, n, linear())


class Ends[u: Level, v: Level, A: Type[u], R: Fn[A, A, Type[v]], x: A](Data):
    """Every way down from ``x`` ends; ``R(y)(x)`` is one step down to ``y``."""


@dataclass(frozen=True)
class Steps[u: Level, v: Level, A: Type[u], R: Fn[A, A, Type[v]], x: A](Ends[A, R, x]):
    down: Pi[A, lambda y: Fn[R(y)(x), Ends[A, R, y]]]


def by_relation[u: Level, v: Level, w: Level, A: Type[u], R: Fn[A, A, Type[v]], P: Fn[A, Type[w]]](
    step: Pi[A, lambda x: Fn[Pi[A, lambda y: Fn[R(y)(x), P(y)]], P(x)]], x: A, ends: Ends[A, R, x]
) -> P(x):
    match ends:
        case Steps(down):
            return step(x)(lambda y: lambda r: by_relation(step, y, down(y)(r)))


def less_ends(bound: Nat, n: Nat, less: Eq[n < bound, True]) -> Ends[Nat, lambda j: lambda k: Eq[j < k, True], n]:
    """Going down from a natural number ends."""
    match bound:
        case 0:
            return absurd(linear(less))
        case _:
            return Steps(lambda j: lambda e: less_ends(bound - 1, j, linear(e, less)))


def measure_ends[u: Level, A: Type[u]](
    size: Fn[A, Nat], bound: Nat, x: A, less: Eq[size(x) < bound, True]
) -> Ends[A, lambda y: lambda z: Eq[size(y) < size(z), True], x]:
    """Going down in a way that shrinks a size ends."""
    match bound:
        case 0:
            return absurd(linear(less))
        case _:
            return Steps(lambda y: lambda e: measure_ends(size, bound - 1, y, linear(e, less)))
