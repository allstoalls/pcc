"""One comparison asks whether an integer is from one number to another.

The optimizer puts it for two comparisons of the same integer whose answers
lead one way. ``same_answer``: it says yes for the integers from ``low`` to
``high`` and for no other, for a type of any size. For an integer below ``low``
the difference goes round to a large number, which the count of the integers
in the range never reaches.

``range_test_source.py`` has the comparison as the optimizer writes it. That
the integers which take one way after both questions are such a range is
computed there from the sets, and tested for each pair of comparisons.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, monus_back, nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Both, Eq, Inl, Inr, Refl, absurd, monus, subst, sym, trans
from pcc.proof.range_test_source import asks
from pcc.proof.runtime import Bool, Fn, Nat, impossible, linear


def both(a: Bool, b: Bool, first: Eq[a, True], second: Eq[b, True]) -> Eq[a and b, True]:
    match sym(first), sym(second):
        case Refl(), Refl():
            return Refl()


def alike(a: Bool, b: Bool, forth: Fn[Eq[a, True], Eq[b, True]], back: Fn[Eq[b, True], Eq[a, True]]) -> Eq[a, b]:
    if a:
        return sym(forth(Refl()))
    if b:
        return back(Refl())
    return Refl()


def either(first: Bool, one: Bool, other: Bool, told: Bool, yes: Fn[Eq[first, True], Eq[one, told]], no: Fn[Eq[first, False], Eq[other, told]]) -> Eq[
    one if first else other, told
]:
    if first:
        return yes(Refl())
    return no(Refl())


def gone_round(
    size: Nat, positive: Eq[0 < size, True], x: Nat, low: Nat, high: Nat, of_the_type: Eq[x < size, True], some: Eq[low <= high, True],
    inside: Eq[high < size, True],
) -> Eq[(x + monus(size, low)) % size < monus(high, low) + 1, low <= x and x <= high]:
    """The difference is below the count of the integers in the range for these alone."""
    rest = monus_back(size, low, linear(some, inside))
    count = monus_back(high, low, some)
    match look(low <= x):
        case Inl(above):
            far = monus_back(x, low, above)
            match division_unique(x + monus(size, low), size, 1, monus(x, low), linear(rest, far), linear(of_the_type, far), positive):
                case Both(_, left):
                    return alike(
                        (x + monus(size, low)) % size < monus(high, low) + 1, low <= x and x <= high,
                        lambda less: both(low <= x, x <= high, above, linear(less, left, far, count)),
                        lambda within: linear(band_right(low <= x, x <= high, within), left, far, count),
                    )
        case Inr(below):
            match division_unique(x + monus(size, low), size, 0, x + monus(size, low), linear(), linear(below, rest), positive):
                case Both(_, left):
                    return alike(
                        (x + monus(size, low)) % size < monus(high, low) + 1, low <= x and x <= high,
                        lambda less: absurd(linear(less, left, rest, count, inside)),
                        lambda within: absurd(linear(below, band_left(low <= x, x <= high, within))),
                    )


def same_answer(
    size: Nat, positive: Eq[0 < size, True], x: Nat, low: Nat, high: Nat, of_the_type: Eq[x < size, True], some: Eq[low <= high, True],
    inside: Eq[high < size, True],
) -> Eq[asks(size, positive, x, low, high), low <= x and x <= high]:
    told = low <= x and x <= high
    difference = (x + monus(size, low)) % size < monus(high, low) + 1
    return either(
        low == high, x == low, x <= high if low == 0 else low <= x if high + 1 == size else difference, told,
        lambda one: alike(
            x == low, told, lambda it: both(low <= x, x <= high, linear(it), linear(it, one)),
            lambda within: linear(one, band_left(low <= x, x <= high, within), band_right(low <= x, x <= high, within)),
        ),
        lambda more: either(
            low == 0, x <= high, low <= x if high + 1 == size else difference, told,
            lambda least: alike(x <= high, told, lambda it: both(low <= x, x <= high, linear(least), it), lambda within: band_right(low <= x, x <= high, within)),
            lambda above: either(
                high + 1 == size, low <= x, difference, told,
                lambda most: alike(
                    low <= x, told, lambda it: both(low <= x, x <= high, it, linear(most, of_the_type)), lambda within: band_left(low <= x, x <= high, within),
                ),
                lambda under: gone_round(size, positive, x, low, high, of_the_type, some, inside),
            ),
        ),
    )
