"""Members, rearrangements and sorting of lists of natural numbers.

Two lists are rearrangements of each other when every number occurs in both
equally often. ``merge_sort`` is shown to give a sorted rearrangement.
"""

from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, both, le_trans
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, given, impossible, linear

__all__ = [
    "at_least",
    "count",
    "count_append",
    "merge_sort",
    "merge_sort_count",
    "merge_sort_sorted",
    "merged",
    "sorted_up",
    "split",
]


def count(x: Nat, xs: list[Nat]) -> Nat:
    """How often ``x`` occurs in ``xs``."""
    match xs:
        case []:
            return 0
        case [y, *rest]:
            if x == y:
                return count(x, rest) + 1
            return count(x, rest)


def count_append(x: Nat, xs: list[Nat], ys: list[Nat]) -> Eq[count(x, xs + ys), count(x, xs) + count(x, ys)]:
    match xs:
        case []:
            return linear()
        case [y, *rest]:
            if x == y:
                return linear(count_append(x, rest, ys))
            return linear(count_append(x, rest, ys))


def at_least(low: Nat, xs: list[Nat]) -> Bool:
    """Whether every item is ``low`` or more."""
    match xs:
        case []:
            return True
        case [x, *rest]:
            return low <= x and at_least(low, rest)


def sorted_up(xs: list[Nat]) -> Bool:
    match xs:
        case []:
            return True
        case [x, *rest]:
            return at_least(x, rest) and sorted_up(rest)


def at_least_less(low: Nat, high: Nat, xs: list[Nat], order: Eq[low <= high, True], p: Eq[at_least(high, xs), True]) -> Eq[at_least(low, xs), True]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            here = band_left(high <= x, at_least(high, rest), p)
            return both(
                le_trans(low, high, x, order, here),
                at_least_less(low, high, rest, order, band_right(high <= x, at_least(high, rest), p)),
            )


# -- merging ----------------------------------------------------------------------

def merged(a: list[Nat], b: list[Nat]) -> list[Nat]:
    match a, b:
        case ([], _):
            return b
        case ([i, *rest], []):
            return [i, *rest]
        case ([i, *rest], [j, *more]):
            if i <= j:
                return [i, *merged(rest, [j, *more])]
            return [j, *merged([i, *rest], more)]


def merged_count(x: Nat, a: list[Nat], b: list[Nat]) -> Eq[count(x, merged(a, b)), count(x, a) + count(x, b)]:
    match a, b:
        case ([], _):
            return linear()
        case ([_, *_], []):
            return linear()
        case ([i, *rest], [j, *more]):
            if i <= j:
                less = merged_count(x, rest, [j, *more])
                if x == i:
                    return linear(less)
                return linear(less)
            less = merged_count(x, [i, *rest], more)
            if x == j:
                return linear(less)
            return linear(less)


def merged_at_least(low: Nat, a: list[Nat], b: list[Nat], p: Eq[at_least(low, a), True], q: Eq[at_least(low, b), True]) -> Eq[at_least(low, merged(a, b)), True]:
    match a, b:
        case ([], _):
            return q
        case ([_, *_], []):
            return p
        case ([i, *rest], [j, *more]):
            if i <= j:
                return both(
                    band_left(low <= i, at_least(low, rest), p),
                    merged_at_least(low, rest, [j, *more], band_right(low <= i, at_least(low, rest), p), q),
                )
            return both(
                band_left(low <= j, at_least(low, more), q),
                merged_at_least(low, [i, *rest], more, p, band_right(low <= j, at_least(low, more), q)),
            )


def merged_sorted(a: list[Nat], b: list[Nat], p: Eq[sorted_up(a), True], q: Eq[sorted_up(b), True]) -> Eq[sorted_up(merged(a, b)), True]:
    match a, b:
        case ([], _):
            return q
        case ([_, *_], []):
            return p
        case ([i, *rest], [j, *more]):
            above_i = band_left(at_least(i, rest), sorted_up(rest), p)
            above_j = band_left(at_least(j, more), sorted_up(more), q)
            if i <= j:
                order: Eq[i <= j, True] = given()
                first = both(order, at_least_less(i, j, more, order, above_j))
                return both(
                    merged_at_least(i, rest, [j, *more], above_i, first),
                    merged_sorted(rest, [j, *more], band_right(at_least(i, rest), sorted_up(rest), p), q),
                )
            order: Eq[j <= i, True] = linear()
            second = both(order, at_least_less(j, i, rest, order, above_i))
            return both(
                merged_at_least(j, [i, *rest], more, second, above_j),
                merged_sorted([i, *rest], more, p, band_right(at_least(j, more), sorted_up(more), q)),
            )


# -- sorting ----------------------------------------------------------------------

def split(xs: list[Nat]) -> tuple[list[Nat], list[Nat]]:
    """The items at even and at odd places."""
    match xs:
        case []:
            return [], []
        case [x, *rest]:
            odd, even = split(rest)
            return [x, *even], odd


def split_count(x: Nat, xs: list[Nat]) -> Eq[count(x, split(xs)[0]) + count(x, split(xs)[1]), count(x, xs)]:
    match xs:
        case []:
            return Refl()
        case [y, *rest]:
            if x == y:
                return linear(split_count(x, rest))
            return linear(split_count(x, rest))


def split_length(xs: list[Nat]) -> Eq[len(split(xs)[0]) + len(split(xs)[1]), len(xs)]:
    match xs:
        case []:
            return Refl()
        case [_, *rest]:
            return linear(split_length(rest))


def split_even(xs: list[Nat]) -> And[Eq[len(split(xs)[1]) <= len(split(xs)[0]), True], Eq[len(split(xs)[0]) <= len(split(xs)[1]) + 1, True]]:
    match xs:
        case []:
            return Both(Refl(), Refl())
        case [_, *rest]:
            less = split_even(rest)
            return Both(linear(less), linear(less))


def sort_in(fuel: Nat, xs: list[Nat]) -> list[Nat]:
    match fuel, xs:
        case (0, _):
            return xs
        case (_, []):
            return []
        case (_, [x]):
            return [x]
        case (_, [x, y, *rest]):
            parts = split([x, y, *rest])
            return merged(sort_in(fuel - 1, parts[0]), sort_in(fuel - 1, parts[1]))


def merge_sort(xs: list[Nat]) -> list[Nat]:
    return sort_in(len(xs), xs)


def sort_count(x: Nat, fuel: Nat, xs: list[Nat]) -> Eq[count(x, sort_in(fuel, xs)), count(x, xs)]:
    match fuel, xs:
        case (0, _):
            return Refl()
        case (_, []):
            return Refl()
        case (_, [_]):
            return Refl()
        case (_, [y, z, *rest]):
            parts = split([y, z, *rest])
            return linear(
                merged_count(x, sort_in(fuel - 1, parts[0]), sort_in(fuel - 1, parts[1])),
                sort_count(x, fuel - 1, parts[0]),
                sort_count(x, fuel - 1, parts[1]),
                split_count(x, [y, z, *rest]),
            )


def sort_sorted(fuel: Nat, xs: list[Nat], enough: Eq[len(xs) <= fuel, True]) -> Eq[sorted_up(sort_in(fuel, xs)), True]:
    match fuel, xs:
        case (0, []):
            return Refl()
        case (0, [_, *_]):
            return impossible(enough)
        case (_, []):
            return Refl()
        case (_, [_]):
            return Refl()
        case (_, [x, y, *rest]):
            parts = split([x, y, *rest])
            sizes = split_length([x, y, *rest])
            shape = split_even([x, y, *rest])
            return merged_sorted(
                sort_in(fuel - 1, parts[0]), sort_in(fuel - 1, parts[1]),
                sort_sorted(fuel - 1, parts[0], linear(enough, sizes, shape)),
                sort_sorted(fuel - 1, parts[1], linear(enough, sizes, shape)),
            )


def merge_sort_count(x: Nat, xs: list[Nat]) -> Eq[count(x, merge_sort(xs)), count(x, xs)]:
    """The result holds every number as often as the list did."""
    return sort_count(x, len(xs), xs)


def merge_sort_sorted(xs: list[Nat]) -> Eq[sorted_up(merge_sort(xs)), True]:
    return sort_sorted(len(xs), xs, linear())
