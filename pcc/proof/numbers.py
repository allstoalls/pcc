"""Division, divisors and powers of natural numbers.

``division`` and ``mod_less`` in ``pcc.proof.division`` say what ``n // m`` and
``n % m`` are; ``linear`` knows both where ``m`` is written out.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import monus_back, mul_mono_right
from pcc.proof.division import division, mod_less
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, cong, monus, trans
from pcc.proof.loops import known
from pcc.proof.runtime import Data, Nat, linear, rewrite

__all__ = [
    "Divides",
    "Multiple",
    "divides_add",
    "divides_greatest",
    "divides_mul",
    "divides_refl",
    "divides_rest",
    "divides_trans",
    "divides_zero",
    "division_unique",
    "gcd",
    "gcd_divides",
    "power",
    "power_add",
    "power_mul",
]


# -- quotients are unique ---------------------------------------------------------

def quotient_at_most(m: Nat, q: Nat, r: Nat, k: Nat, s: Nat, same: Eq[m * q + r, m * k + s], small: Eq[r < m, True], less: Eq[s < m, True]) -> Eq[q <= k, True]:
    """Two ways to write a number as a multiple of ``m`` and a rest below ``m``."""
    match known(q <= k):
        case Inl(yes):
            return yes
        case Inr(no):
            more: Eq[k + 1 <= q, True] = linear(no)
            return absurd(linear(same, small, less, mul_mono_right(m, k + 1, q, more)))


def division_unique(n: Nat, m: Nat, q: Nat, r: Nat, same: Eq[n, m * q + r], small: Eq[r < m, True], positive: Eq[0 < m, True]) -> And[Eq[n // m, q], Eq[n % m, r]]:
    """The only quotient and the only rest."""
    whole = division(n, m, positive)
    less = mod_less(n, m, positive)
    first = quotient_at_most(m, n // m, n % m, q, r, linear(same, whole), less, small)
    second = quotient_at_most(m, q, r, n // m, n % m, linear(same, whole), small, less)
    equal: Eq[n // m, q] = linear(first, second)
    return Both(equal, linear(same, whole, cong(lambda o: m * o, equal)))


# -- divisors ---------------------------------------------------------------------

class Divides[d: Nat, n: Nat](Data):
    """``n`` is a multiple of ``d``."""


@dataclass(frozen=True)
class Multiple[d: Nat, n: Nat](Divides[d, n]):
    times: Nat
    same: Eq[d * times, n]


def divides_refl(n: Nat) -> Divides[n, n]:
    return Multiple(1, linear())


def divides_zero(n: Nat) -> Divides[n, 0]:
    return Multiple(0, Refl())


def divides_same[d: Nat, a: Nat, b: Nat](p: Divides[d, a], e: Eq[a, b]) -> Divides[d, b]:
    match p:
        case Multiple(i, f):
            return Multiple(i, trans(f, e))


def divides_trans[a: Nat, b: Nat, c: Nat](p: Divides[a, b], q: Divides[b, c]) -> Divides[a, c]:
    match p, q:
        case (Multiple(i, e), Multiple(j, f)):
            return Multiple(i * j, linear(f, cong(lambda o: o * j, e)))


def divides_add[d: Nat, a: Nat, b: Nat](p: Divides[d, a], q: Divides[d, b]) -> Divides[d, a + b]:
    match p, q:
        case (Multiple(i, e), Multiple(j, f)):
            return Multiple(i + j, linear(e, f))


def divides_mul[d: Nat, a: Nat](p: Divides[d, a], k: Nat) -> Divides[d, a * k]:
    match p:
        case Multiple(i, e):
            return Multiple(i * k, linear(cong(lambda o: o * k, e)))


def divides_rest(d: Nat, a: Nat, b: Nat, p: Divides[d, a + b], q: Divides[d, a]) -> Divides[d, b]:
    """A divisor of a sum and of one part divides the other part."""
    match p, q:
        case (Multiple(i, e), Multiple(j, f)):
            match known(j <= i):
                case Inl(yes):
                    return Multiple(monus(i, j), linear(e, f, cong(lambda o: d * o, monus_back(i, j, yes))))
                case Inr(no):
                    more: Eq[i <= j, True] = linear(no)
                    return Multiple(0, linear(e, f, mul_mono_right(d, i, j, more)))


# -- the greatest common divisor --------------------------------------------------

def gcd_in(fuel: Nat, a: Nat, b: Nat) -> Nat:
    match fuel:
        case 0:
            return a
        case _:
            if b == 0:
                return a
            return gcd_in(fuel - 1, b, a % b)


def gcd(a: Nat, b: Nat) -> Nat:
    """Euclid's algorithm; ``b`` rounds are always enough."""
    return gcd_in(b, a, b)


def gcd_divides_in(fuel: Nat, a: Nat, b: Nat, enough: Eq[b <= fuel, True]) -> And[Divides[gcd_in(fuel, a, b), a], Divides[gcd_in(fuel, a, b), b]]:
    match fuel:
        case 0:
            nothing: Eq[b, 0] = linear(enough)
            return Both(divides_refl(a), rewrite(nothing, divides_zero(a)))
        case _:
            if b == 0:
                nothing: Eq[b, 0] = linear()
                return Both(divides_refl(a), rewrite(nothing, divides_zero(a)))
            positive: Eq[0 < b, True] = linear()
            less = gcd_divides_in(fuel - 1, b, a % b, linear(enough, mod_less(a, b, positive)))
            match less:
                case Both(of_b, of_rest):
                    whole = divides_add(divides_mul(of_b, a // b), of_rest)
                    return Both(divides_same(whole, linear(division(a, b, positive))), of_b)


def gcd_divides(a: Nat, b: Nat) -> And[Divides[gcd(a, b), a], Divides[gcd(a, b), b]]:
    return gcd_divides_in(b, a, b, linear())


def gcd_greatest_in(fuel: Nat, d: Nat, a: Nat, b: Nat, p: Divides[d, a], q: Divides[d, b]) -> Divides[d, gcd_in(fuel, a, b)]:
    match fuel:
        case 0:
            return p
        case _:
            if b == 0:
                return p
            positive: Eq[0 < b, True] = linear()
            whole: Divides[d, b * (a // b) + a % b] = divides_same(p, division(a, b, positive))
            rest = divides_rest(d, b * (a // b), a % b, whole, divides_mul(q, a // b))
            return gcd_greatest_in(fuel - 1, d, b, a % b, q, rest)


def divides_greatest(d: Nat, a: Nat, b: Nat, p: Divides[d, a], q: Divides[d, b]) -> Divides[d, gcd(a, b)]:
    """Every common divisor divides the greatest one."""
    return gcd_greatest_in(b, d, a, b, p, q)


# -- powers -----------------------------------------------------------------------

def power(a: Nat, n: Nat) -> Nat:
    match n:
        case 0:
            return 1
        case _:
            return a * power(a, n - 1)


def power_add(a: Nat, m: Nat, n: Nat) -> Eq[power(a, m + n), power(a, m) * power(a, n)]:
    match n:
        case 0:
            return linear()
        case _:
            return linear(cong(lambda o: a * o, power_add(a, m, n - 1)))


def power_mul(a: Nat, b: Nat, n: Nat) -> Eq[power(a * b, n), power(a, n) * power(b, n)]:
    match n:
        case 0:
            return Refl()
        case _:
            return linear(cong(lambda o: (a * b) * o, power_mul(a, b, n - 1)))
