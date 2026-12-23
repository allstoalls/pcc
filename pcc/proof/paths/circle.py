"""The circle, and counting how often a loop goes round it.

``winding`` carries zero along a loop in the type of numbers that lies over the
circle; going round once is "one more", made a path by univalence. The count is
computed, so ``twice()`` is the number 2.
"""

from __future__ import annotations

from pcc.proof.paths.basics import Nat, Suc, Zero, refl, sym, trans
from pcc.proof.paths.runtime import Data, Path, Type, transport
from pcc.proof.paths.univalence import iso_to_equiv, ua


class Int(Data):
    pass


class Pos(Int):
    size: Nat


class Neg(Int):
    """The negative number ``-(size + 1)``."""
    size: Nat


def after(n: Int) -> Int:
    match n:
        case Pos(k):
            return Pos(Suc(k))
        case Neg(k):
            match k:
                case Zero():
                    return Pos(Zero())
                case Suc(m):
                    return Neg(m)


def before(n: Int) -> Int:
    match n:
        case Pos(k):
            match k:
                case Zero():
                    return Neg(Zero())
                case Suc(m):
                    return Pos(m)
        case Neg(k):
            return Neg(Suc(k))


def after_before(n: Int) -> Path[Int, after(before(n)), n]:
    match n:
        case Pos(k):
            match k:
                case Zero():
                    return refl(Pos(Zero()))
                case Suc(m):
                    return refl(Pos(Suc(m)))
        case Neg(k):
            return refl(Neg(k))


def before_after(n: Int) -> Path[Int, before(after(n)), n]:
    match n:
        case Pos(k):
            return refl(Pos(k))
        case Neg(k):
            match k:
                case Zero():
                    return refl(Neg(Zero()))
                case Suc(m):
                    return refl(Neg(Suc(m)))


def one_more() -> Path[Type, Int, Int]:
    return ua(iso_to_equiv(after, before, after_before, before_after))


class Circle(Data):
    pass


class Base(Circle):
    pass


class Loop(Circle):
    def sides(i):
        return {i == 0: Base(), i == 1: Base()}


def cover(x: Circle) -> Type:
    """Over each place of the circle lie the numbers, one further after a round."""
    match x:
        case Base():
            return Int
        case Loop():
            return lambda i: one_more()(i)


def once() -> Path[Circle, Base(), Base()]:
    return lambda i: Loop(i)


def winding(p: Path[Circle, Base(), Base()]) -> Int:
    return transport(lambda i: cover(p(i)), Pos(Zero()))


def none() -> Int:
    return winding(refl(Base()))


def twice() -> Int:
    return winding(trans(once(), once()))


def back_three() -> Int:
    return winding(trans(sym(once()), trans(sym(once()), sym(once()))))


def there_and_back() -> Int:
    return winding(trans(once(), sym(once())))


def twice_is_two() -> Path[Int, twice(), Pos(2)]:
    return refl(Pos(2))
