"""A question with an answer for each number up to a bound is settled by asking it for each.

``each(p, n)`` asks ``p`` for 0 to ``n``. Where a source has a table of
constants, the checker computes the answers, and ``each_holds`` gives the one for a
number that is not known.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, le_antisym, le_false_lt
from pcc.proof.collection import look
from pcc.proof.prelude import Eq, Inl, Inr, Refl, band, subst, sym
from pcc.proof.runtime import Bool, Fn, Nat


def each(p: Fn[Nat, Bool], n: Nat) -> Bool:
    match n:
        case 0:
            return p(0)
        case _:
            return band(p(n), each(p, n - 1))


def each_holds(p: Fn[Nat, Bool], n: Nat, i: Nat, inside: Eq[i <= n, True], all: Eq[each(p, n), True]) -> Eq[p(i), True]:
    match n:
        case 0:
            return subst(lambda k: Eq[p(k), True], sym(le_antisym(i, 0, inside, Refl())), all)
        case _:
            match look(n <= i):
                case Inl(there):
                    return subst(lambda k: Eq[p(k), True], le_antisym(n, i, there, inside), band_left(p(n), each(p, n - 1), all))
                case Inr(below):
                    return each_holds(p, n - 1, i, le_false_lt(n, i, below), band_right(p(n), each(p, n - 1), all))
