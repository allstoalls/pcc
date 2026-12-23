"""Types with their own equality: quotients, and truth without its reason.

``Quotient[A, R]`` has the elements of ``A``, and a path between two of them
where ``R`` relates them. A function out of it says what it does with an
element and shows that related elements get equal results.
"""

from __future__ import annotations

from pcc.proof.paths.basics import (
    is_prop, is_set, refl,
)
from pcc.proof.paths.runtime import Data, Fn, Path, Pi, Type


class Quotient[A: Type, R: Fn[A, A, Type]](Data):
    pass


class Cls[A: Type, R: Fn[A, A, Type]](Quotient[A, R]):
    of: A


class Same[A: Type, R: Fn[A, A, Type]](Quotient[A, R]):
    """Related elements are equal."""
    x: A
    y: A
    related: R(x, y)

    def sides(i):
        return {i == 0: Cls(x), i == 1: Cls(y)}


class Flat[A: Type, R: Fn[A, A, Type]](Quotient[A, R]):
    """They are equal in one way only."""
    a: Quotient[A, R]
    b: Quotient[A, R]
    p: Path[Quotient[A, R], a, b]
    q: Path[Quotient[A, R], a, b]

    def sides(i, j):
        return {i == 0: p(j), i == 1: q(j), j == 0: a, j == 1: b}


def quotient_is_set(A: Type, R: Fn[A, A, Type]) -> is_set(Quotient[A, R]):
    return lambda a, b, p, q: lambda i: lambda j: Flat(a, b, p, q, i, j)


def lift[A: Type, R: Fn[A, A, Type], B: Type](
    flat: is_set(B), f: Fn[A, B], agree: Pi[A, lambda x: Pi[A, lambda y: Fn[R(x, y), Path[B, f(x), f(y)]]]],
    x: Quotient[A, R],
) -> B:
    """The function on the quotient that is ``f`` on the elements."""
    match x:
        case Cls(a):
            return f(a)
        case Same(a, b, r):
            return lambda i: agree(a, b, r)(i)
        case Flat(a, b, p, q):
            return lambda i, j: flat(
                lift(flat, f, agree, a), lift(flat, f, agree, b),
                lambda k: lift(flat, f, agree, p(k)), lambda k: lift(flat, f, agree, q(k)),
            )(i)(j)


def lift_computes[A: Type, R: Fn[A, A, Type], B: Type](
    flat: is_set(B), f: Fn[A, B], agree: Pi[A, lambda x: Pi[A, lambda y: Fn[R(x, y), Path[B, f(x), f(y)]]]], a: A
) -> Path[B, lift(flat, f, agree, Cls(a)), f(a)]:
    return refl(f(a))


# -- that something is so, without saying why --------------------------------------------

class Truth[A: Type](Data):
    pass


class Shown[A: Type](Truth[A]):
    by: A


class Alike[A: Type](Truth[A]):
    x: Truth[A]
    y: Truth[A]

    def sides(i):
        return {i == 0: x, i == 1: y}


def truth_is_prop(A: Type) -> is_prop(Truth[A]):
    return lambda x, y: lambda i: Alike(x, y, i)


def use_truth[A: Type, B: Type](one: is_prop(B), f: Fn[A, B], t: Truth[A]) -> B:
    match t:
        case Shown(a):
            return f(a)
        case Alike(x, y):
            return lambda i: one(use_truth(one, f, x), use_truth(one, f, y))(i)
