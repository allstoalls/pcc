"""Checked integers: Python's ``int``, negative numbers included.

An ``Int`` is ``nonneg(n)``, the number ``n``, or ``negsuc(n)``, the number
``-n - 1``, so every integer is written in exactly one way.  When a module
runs, an ``Int`` is an ordinary ``int``.  Match on one like this:

    match i:
        case nonneg(n):     # i >= 0 and n is i
            ...
        case _:             # i < 0 and ~i is the natural number -i - 1
            ...

The functions ``int_add``, ``int_mul``, ``int_neg``, ``int_le``, ``int_lt`` and
``int_eq`` give the operators ``+ * - <= < ==`` their meaning on integers.

The theorems describe them through two natural numbers: ``i`` is
``pos(i) - neg(i)``.  That turns every linear statement about integers into one
about natural numbers, which is how ``linear(...)`` proves them.
"""

from __future__ import annotations

from pcc.proof.arithmetic import cong_suc, le_false_lt, mul_comm, zero_add
from pcc.proof.prelude import Eq, Refl, cong, cong2, monus, sym
from pcc.proof.runtime import Bool, Int, Nat, impossible, linear, negsuc, nonneg, suc


# -- operations --------------------------------------------------------------------

def pos(i: Int) -> Nat:
    """``i`` when it is not negative, else 0."""
    match i:
        case nonneg(n):
            return n
        case _:
            return 0


def neg(i: Int) -> Nat:
    """``-i`` when ``i`` is negative, else 0."""
    match i:
        case nonneg(_):
            return 0
        case _:
            return suc(~i)


def pick(t: Bool, p: Nat, n: Nat) -> Int:
    match t:
        case True:
            return nonneg(monus(p, n))
        case False:
            return negsuc(monus(n, suc(p)))


def difference(p: Nat, n: Nat) -> Int:
    """The integer ``p - n``."""
    return pick(n <= p, p, n)


def opposite(n: Nat) -> Int:
    """The integer ``-n``."""
    match n:
        case 0:
            return nonneg(0)
        case _:
            return negsuc(n - 1)


def int_neg(i: Int) -> Int:
    match i:
        case nonneg(n):
            return opposite(n)
        case _:
            return nonneg(suc(~i))


def int_add(i: Int, j: Int) -> Int:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return nonneg(a + b)
                case _:
                    return difference(a, suc(~j))
        case _:
            match j:
                case nonneg(b):
                    return difference(b, suc(~i))
                case _:
                    return negsuc(suc(~i + ~j))


def int_sub(i: Int, j: Int) -> Int:
    return int_add(i, int_neg(j))


def int_mul(i: Int, j: Int) -> Int:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return nonneg(a * b)
                case _:
                    return opposite(a * suc(~j))
        case _:
            match j:
                case nonneg(b):
                    return opposite(suc(~i) * b)
                case _:
                    return nonneg(suc(~i) * suc(~j))


def int_le(i: Int, j: Int) -> Bool:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return a <= b
                case _:
                    return False
        case _:
            match j:
                case nonneg(_):
                    return True
                case _:
                    return ~j <= ~i


def int_lt(i: Int, j: Int) -> Bool:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return a < b
                case _:
                    return False
        case _:
            match j:
                case nonneg(_):
                    return True
                case _:
                    return ~j < ~i


def int_eq(i: Int, j: Int) -> Bool:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return a == b
                case _:
                    return False
        case _:
            match j:
                case nonneg(_):
                    return False
                case _:
                    return ~i == ~j


# -- what each operation means for ``pos`` and ``neg`` ---------------------------------

def monus_add(p: Nat, n: Nat, le: Eq[n <= p, True]) -> Eq[monus(p, n) + n, p]:
    match n:
        case 0:
            return Refl()
        case _:
            match p:
                case 0:
                    return impossible(le)
                case _:
                    return cong_suc(monus_add(p - 1, n - 1, le))


def pick_balance(
    t: Bool, p: Nat, n: Nat, seen: Eq[n <= p, t]
) -> Eq[pos(pick(t, p, n)) + n, neg(pick(t, p, n)) + p]:
    match t:
        case True:
            return linear(monus_add(p, n, seen))
        case False:
            return linear(monus_add(n, suc(p), le_false_lt(n, p, seen)))


def difference_balance(
    p: Nat, n: Nat
) -> Eq[pos(difference(p, n)) + n, neg(difference(p, n)) + p]:
    return pick_balance(n <= p, p, n, Refl())


def opposite_balance(n: Nat) -> Eq[pos(opposite(n)) + n, neg(opposite(n))]:
    match n:
        case 0:
            return Refl()
        case _:
            return linear()


def neg_balance(i: Int) -> Eq[pos(int_neg(i)) + pos(i), neg(int_neg(i)) + neg(i)]:
    match i:
        case nonneg(n):
            return linear(opposite_balance(n))
        case _:
            return linear()


def add_balance(
    i: Int, j: Int
) -> Eq[pos(int_add(i, j)) + (neg(i) + neg(j)), neg(int_add(i, j)) + (pos(i) + pos(j))]:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return linear()
                case _:
                    return linear(difference_balance(a, suc(~j)))
        case _:
            match j:
                case nonneg(b):
                    return linear(difference_balance(b, suc(~i)))
                case _:
                    return linear()


def mul_balance(i: Int, j: Int) -> Eq[
    pos(int_mul(i, j)) + (pos(i) * neg(j) + neg(i) * pos(j)),
    neg(int_mul(i, j)) + (pos(i) * pos(j) + neg(i) * neg(j)),
]:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return linear()
                case _:
                    return linear(opposite_balance(a * suc(~j)))
        case _:
            match j:
                case nonneg(b):
                    return linear(opposite_balance(suc(~i) * b))
                case _:
                    return linear()


def le_balance(i: Int, j: Int) -> Eq[int_le(i, j), pos(i) + neg(j) <= pos(j) + neg(i)]:
    match i:
        case nonneg(_):
            match j:
                case nonneg(_):
                    return Refl()
                case _:
                    return Refl()
        case _:
            match j:
                case nonneg(_):
                    return Refl()
                case _:
                    return cong2(
                        lambda x: lambda y: x <= y, sym(zero_add(~j)), sym(zero_add(~i))
                    )


def lt_balance(i: Int, j: Int) -> Eq[int_lt(i, j), pos(i) + neg(j) < pos(j) + neg(i)]:
    match i:
        case nonneg(_):
            match j:
                case nonneg(_):
                    return Refl()
                case _:
                    return Refl()
        case _:
            match j:
                case nonneg(_):
                    return Refl()
                case _:
                    return cong2(
                        lambda x: lambda y: x < y, sym(zero_add(~j)), sym(zero_add(~i))
                    )


def int_ext(i: Int, j: Int, same: Eq[pos(i) + neg(j), pos(j) + neg(i)]) -> Eq[i, j]:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return cong(lambda n: nonneg(n), same)
                case _:
                    return impossible(same)
        case _:
            match j:
                case nonneg(b):
                    return impossible(same)
                case _:
                    inside: Eq[~j, ~i] = linear(same)
                    return cong(lambda n: negsuc(n), sym(inside))


def int_balance(i: Int, j: Int, e: Eq[i, j]) -> Eq[pos(i) + neg(j), pos(j) + neg(i)]:
    match e:
        case Refl():
            return Refl()


def int_eq_true(i: Int, j: Int, p: Eq[int_eq(i, j), True]) -> Eq[i, j]:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    same: Eq[a, b] = linear(p)
                    return cong(lambda n: nonneg(n), same)
                case _:
                    return impossible(p)
        case _:
            match j:
                case nonneg(b):
                    return impossible(p)
                case _:
                    same: Eq[~i, ~j] = linear(p)
                    return cong(lambda n: negsuc(n), same)


def int_eq_of_eq(i: Int, j: Int, e: Eq[i, j]) -> Eq[int_eq(i, j), True]:
    match e:
        case Refl():
            match i:
                case nonneg(n):
                    return linear()
                case _:
                    return linear()


# -- products and natural numbers ---------------------------------------------------------

def int_mul_comm(i: Int, j: Int) -> Eq[int_mul(i, j), int_mul(j, i)]:
    match i:
        case nonneg(a):
            match j:
                case nonneg(b):
                    return cong(lambda n: nonneg(n), mul_comm(a, b))
                case _:
                    return cong(lambda n: opposite(n), mul_comm(a, suc(~j)))
        case _:
            match j:
                case nonneg(b):
                    return cong(lambda n: opposite(n), mul_comm(suc(~i), b))
                case _:
                    return cong(lambda n: nonneg(n), mul_comm(suc(~i), suc(~j)))


def as_nat(i: Int, p: Eq[int_le(nonneg(0), i), True]) -> Eq[nonneg(pos(i)), i]:
    """An integer that is not negative is the natural number ``pos(i)``."""
    match i:
        case nonneg(_):
            return Refl()
        case _:
            return impossible(p)
