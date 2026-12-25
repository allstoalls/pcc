"""The positions of a dict's walk: two for each entry, its value and then its key.

``half`` and ``odd`` are ``n >> 1`` and ``n & 1`` of the runtime's source. The
theorems say that ``place``, the offset that the walk goes to at a position, is
a new one at each position, and that the key of an entry stays in front of the
walk until it has done with the entry's value.
"""
from __future__ import annotations

from pcc.proof.collector_refinement import look
from pcc.proof.prelude import Empty, Eq, Inl, Inr, Refl
from pcc.proof.runtime import Bool, Int, Nat, linear, negsuc, nonneg, suc


def flip(n: Nat) -> Nat:
    match n:
        case 0:
            return 1
        case _:
            return 0


def odd_nat(n: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            return flip(odd_nat(n - 1))


def half_nat(n: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            return half_nat(n - 1) + odd_nat(n - 1)


def odd(n: Int) -> Int:
    """``n & 1``."""
    match n:
        case nonneg(k):
            return nonneg(odd_nat(k))
        case _:
            return nonneg(flip(odd_nat(~n)))


def half(n: Int) -> Int:
    """``n >> 1``."""
    match n:
        case nonneg(k):
            return nonneg(half_nat(k))
        case _:
            return negsuc(half_nat(~n))


def value_at(entry: Nat) -> Nat:
    return 0 + (entry * 24 + 16)


def key_at(entry: Nat) -> Nat:
    return 0 + (entry * 24 + 8)


def place(i: Nat) -> Nat:
    """Where the walk goes at position ``i``."""
    return value_at(half_nat(i)) if odd_nat(i) == 0 else key_at(half_nat(i))


# -- the two parts of a position ----------------------------------------------

def flip_adds(o: Nat, e: Eq[o <= 1, True]) -> Eq[flip(o) + o, 1]:
    match o:
        case 0:
            return Refl()
        case _:
            return linear(e)


def odd_low(n: Nat) -> Eq[odd_nat(n) <= 1, True]:
    match n:
        case 0:
            return Refl()
        case _:
            return linear(flip_adds(odd_nat(n - 1), odd_low(n - 1)))


def parts(n: Nat) -> Eq[n, half_nat(n) * 2 + odd_nat(n)]:
    match n:
        case 0:
            return Refl()
        case _:
            return linear(parts(n - 1), flip_adds(odd_nat(n - 1), odd_low(n - 1)))


def placed(o: Nat, h: Nat, e: Eq[o <= 1, True]) -> Eq[(value_at(h) if o == 0 else key_at(h)) + o * 8, h * 24 + 16]:
    match o:
        case 0:
            return linear()
        case 1:
            return linear()
        case _:
            return linear(e)


def places(i: Nat) -> Eq[place(i) + odd_nat(i) * 8, half_nat(i) * 24 + 16]:
    return placed(odd_nat(i), half_nat(i), odd_low(i))


# -- no place comes twice -----------------------------------------------------

def place_later(i: Nat, j: Nat, more: Eq[i < j, True], same: Eq[place(j), place(i)]) -> Empty:
    match look(half_nat(i) < half_nat(j)):
        case Inl(less):
            return linear(places(i), places(j), odd_low(i), odd_low(j), same, less)
        case Inr(less):
            return linear(places(i), places(j), odd_low(i), odd_low(j), parts(i), parts(j), same, more, less)


def key_later(i: Nat, j: Nat, more: Eq[i < j, True], same: Eq[key_at(half_nat(j)), place(i)]) -> Empty:
    match look(half_nat(i) < half_nat(j)):
        case Inl(less):
            return linear(places(i), odd_low(i), same, less)
        case Inr(less):
            return linear(places(i), odd_low(i), odd_low(j), parts(i), parts(j), same, more, less)


# -- the two positions of an entry --------------------------------------------

def even_odd(n: Nat) -> Eq[odd_nat(n * 2), 0]:
    match look(half_nat(n * 2) < n):
        case Inl(less):
            return linear(parts(n * 2), odd_low(n * 2), less)
        case Inr(less):
            return linear(parts(n * 2), odd_low(n * 2), less)


def even_half(n: Nat) -> Eq[half_nat(n * 2), n]:
    return linear(parts(n * 2), even_odd(n))


def odd_half(n: Nat) -> Eq[half_nat(suc(n * 2)), n]:
    return linear(even_half(n), even_odd(n))


def at_value(o: Nat, h: Nat, n: Nat, low: Eq[o, 0], same: Eq[h, n]) -> Eq[value_at(h) if o == 0 else key_at(h), value_at(n)]:
    match low, same:
        case (Refl(), Refl()):
            return Refl()


def at_key(o: Nat, h: Nat, n: Nat, high: Eq[o, 1], same: Eq[h, n]) -> Eq[value_at(h) if o == 0 else key_at(h), key_at(n)]:
    match high, same:
        case (Refl(), Refl()):
            return Refl()


def value_place(n: Nat) -> Eq[place(n * 2), value_at(n)]:
    return at_value(odd_nat(n * 2), half_nat(n * 2), n, even_odd(n), even_half(n))


def key_place(n: Nat) -> Eq[place(suc(n * 2)), key_at(n)]:
    return at_key(
        odd_nat(suc(n * 2)), half_nat(suc(n * 2)), n, linear(flip_adds(odd_nat(n * 2), odd_low(n * 2)), even_odd(n)),
        odd_half(n),
    )
