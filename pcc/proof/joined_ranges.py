"""One range tells whether some bytes of a frame are taken.

``self_backend_x86_mir`` asks for each value whether its home lies over a stack
variable or a root. It asked every range of these. ``_join_ranges`` sorts them
and joins the ones that overlap or touch, and ``_overlaps`` asks the first
range that ends above the first byte. ``first_tells``: that gives the answer of
all of them, for any ranges in the order of their first bytes and for any run
of bytes that is not empty.

``joined_the_same``: the joined ranges meet a run of bytes when the ranges do.
``joined_apart``: each joined range begins after the one before it ends.
``one_tells``: in such ranges the first one that ends above a byte tells. The
ends rise, so ``bisect_right`` finds that range.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right
from pcc.proof.collection import or_cases, or_left, or_right
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, cong, sym, trans
from pcc.proof.range_test import alike, both
from pcc.proof.runtime import Bool, Nat, linear, rewrite


def meets(low: Nat, high: Nat, begin: Nat, end: Nat) -> Bool:
    """Whether a byte from ``low`` up to ``high`` is in one range."""
    return low < end and begin < high


def some(low: Nat, high: Nat, ranges: list[tuple[Nat, Nat]]) -> Bool:
    match ranges:
        case []:
            return False
        case [(begin, end), *rest]:
            return meets(low, high, begin, end) or some(low, high, rest)


def told(low: Nat, high: Nat, ranges: list[tuple[Nat, Nat]]) -> Bool:
    """What the first range that ends above ``low`` says."""
    match ranges:
        case []:
            return False
        case [(begin, end), *rest]:
            return begin < high if low < end else told(low, high, rest)


def larger(a: Nat, b: Nat) -> Nat:
    return b if a <= b else a


def joined(begin: Nat, end: Nat, ranges: list[tuple[Nat, Nat]]) -> list[tuple[Nat, Nat]]:
    """The ranges behind an open one, joined."""
    match ranges:
        case []:
            return [(begin, end)]
        case [(first, last), *rest]:
            alone: list[tuple[Nat, Nat]] = [(begin, end), *joined(first, last, rest)]
            return joined(begin, larger(end, last), rest) if first <= end else alone


def in_order(least: Nat, ranges: list[tuple[Nat, Nat]]) -> Bool:
    """Whether the ranges are sorted by their first bytes, from ``least`` on."""
    match ranges:
        case []:
            return True
        case [(begin, end), *rest]:
            return least <= begin and (begin <= end and in_order(begin, rest))


def apart(least: Nat, ranges: list[tuple[Nat, Nat]]) -> Bool:
    """Whether each range begins behind the end of the one before it."""
    match ranges:
        case []:
            return True
        case [(begin, end), *rest]:
            return least <= begin and (begin <= end and apart(end + 1, rest))


def sorted_from_less(less: Nat, least: Nat, ranges: list[tuple[Nat, Nat]], below: Eq[less <= least, True], order: Eq[in_order(least, ranges), True]) -> Eq[
    in_order(less, ranges), True
]:
    match ranges:
        case []:
            return Refl()
        case [(begin, end), *rest]:
            others = begin <= end and in_order(begin, rest)
            return both(less <= begin, others, linear(below, band_left(least <= begin, others, order)), band_right(least <= begin, others, order))


def early(low: Nat, high: Nat, begin: Nat, end: Nat, first: Nat, last: Nat, run: Eq[low < high, True], touch: Eq[first <= end, True], met: Eq[low < last and begin < high, True]) -> Eq[
    meets(low, high, begin, end) or meets(low, high, first, last), True
]:
    one = meets(low, high, begin, end)
    other = meets(low, high, first, last)
    match known(low < end):
        case Inl(yes):
            return or_left(one, other, both(low < end, begin < high, yes, band_right(low < last, begin < high, met)))
        case Inr(no):
            return or_right(one, other, both(low < last, first < high, band_left(low < last, begin < high, met), linear(no, touch, run)))


def late(low: Nat, high: Nat, begin: Nat, end: Nat, first: Nat, last: Nat, order: Eq[begin <= first, True], longer: Eq[end <= last, True], met: Eq[
    meets(low, high, begin, end) or meets(low, high, first, last), True
]) -> Eq[low < last and begin < high, True]:
    match or_cases(meets(low, high, begin, end), meets(low, high, first, last), met):
        case Inl(one):
            return both(low < last, begin < high, linear(band_left(low < end, begin < high, one), longer), band_right(low < end, begin < high, one))
        case Inr(other):
            return both(low < last, begin < high, band_left(low < last, first < high, other), linear(band_right(low < last, first < high, other), order))


def inside(low: Nat, high: Nat, begin: Nat, end: Nat, first: Nat, last: Nat, order: Eq[begin <= first, True], shorter: Eq[end <= last, False], met: Eq[
    meets(low, high, begin, end) or meets(low, high, first, last), True
]) -> Eq[meets(low, high, begin, end), True]:
    match or_cases(meets(low, high, begin, end), meets(low, high, first, last), met):
        case Inl(one):
            return one
        case Inr(other):
            return both(low < end, begin < high, linear(band_left(low < last, first < high, other), shorter), linear(band_right(low < last, first < high, other), order))


def of_two(low: Nat, high: Nat, begin: Nat, end: Nat, first: Nat, last: Nat, run: Eq[low < high, True], order: Eq[begin <= first, True], touch: Eq[first <= end, True]) -> Eq[
    meets(low, high, begin, larger(end, last)), meets(low, high, begin, end) or meets(low, high, first, last)
]:
    """Two ranges with no gap between them are met as one range is."""
    one = meets(low, high, begin, end)
    other = meets(low, high, first, last)
    match known(end <= last):
        case Inl(longer):
            return rewrite(longer, alike(
                low < last and begin < high, one or other,
                lambda met: early(low, high, begin, end, first, last, run, touch, met),
                lambda met: late(low, high, begin, end, first, last, order, longer, met)))
        case Inr(shorter):
            return rewrite(shorter, alike(
                one, one or other, lambda met: or_left(one, other, met),
                lambda met: inside(low, high, begin, end, first, last, order, shorter, met)))


def one_after_another(a: Bool, b: Bool, c: Bool) -> Eq[(a or b) or c, a or (b or c)]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def joined_the_same(low: Nat, high: Nat, run: Eq[low < high, True], begin: Nat, end: Nat, ranges: list[tuple[Nat, Nat]], order: Eq[in_order(begin, ranges), True]) -> Eq[
    some(low, high, joined(begin, end, ranges)), meets(low, high, begin, end) or some(low, high, ranges)
]:
    match ranges:
        case []:
            return Refl()
        case [(first, last), *rest]:
            others = first <= last and in_order(first, rest)
            behind = band_left(begin <= first, others, order)
            later = band_right(first <= last, in_order(first, rest), band_right(begin <= first, others, order))
            here = meets(low, high, begin, end)
            there = meets(low, high, first, last)
            match known(first <= end):
                case Inl(touch):
                    return rewrite(touch, trans(
                        joined_the_same(low, high, run, begin, larger(end, last), rest, sorted_from_less(begin, first, rest, behind, later)),
                        trans(
                            cong(lambda met: met or some(low, high, rest), of_two(low, high, begin, end, first, last, run, behind, touch)),
                            one_after_another(here, there, some(low, high, rest)))))
                case Inr(gap):
                    return rewrite(gap, cong(lambda met: here or met, joined_the_same(low, high, run, first, last, rest, later)))


def at_least(begin: Nat, end: Nat, last: Nat, some_bytes: Eq[begin <= end, True]) -> Eq[begin <= larger(end, last), True]:
    match known(end <= last):
        case Inl(longer):
            return rewrite(longer, linear(some_bytes, longer))
        case Inr(shorter):
            return rewrite(shorter, some_bytes)


def joined_apart(least: Nat, begin: Nat, end: Nat, ranges: list[tuple[Nat, Nat]], start: Eq[least <= begin, True], some_bytes: Eq[begin <= end, True], order: Eq[in_order(begin, ranges), True]) -> Eq[
    apart(least, joined(begin, end, ranges)), True
]:
    match ranges:
        case []:
            return both(least <= begin, begin <= end and True, start, both(begin <= end, True, some_bytes, Refl()))
        case [(first, last), *rest]:
            others = first <= last and in_order(first, rest)
            behind = band_left(begin <= first, others, order)
            its_bytes = band_left(first <= last, in_order(first, rest), band_right(begin <= first, others, order))
            later = band_right(first <= last, in_order(first, rest), band_right(begin <= first, others, order))
            match known(first <= end):
                case Inl(touch):
                    return rewrite(touch, joined_apart(
                        least, begin, larger(end, last), rest, start, at_least(begin, end, last, some_bytes), sorted_from_less(begin, first, rest, behind, later)))
                case Inr(gap):
                    more = joined_apart(end + 1, first, last, rest, linear(gap), its_bytes, later)
                    after = apart(end + 1, joined(first, last, rest))
                    return rewrite(gap, both(least <= begin, begin <= end and after, start, both(begin <= end, after, some_bytes, more)))


def neither(a: Bool, b: Bool) -> Eq[(a and False) or b, b]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def none_behind(low: Nat, high: Nat, least: Nat, ranges: list[tuple[Nat, Nat]], far: Eq[high <= least, True], order: Eq[apart(least, ranges), True]) -> Eq[
    some(low, high, ranges), False
]:
    match ranges:
        case []:
            return Refl()
        case [(begin, end), *rest]:
            others = begin <= end and apart(end + 1, rest)
            start = band_left(least <= begin, others, order)
            its_bytes = band_left(begin <= end, apart(end + 1, rest), band_right(least <= begin, others, order))
            later = band_right(begin <= end, apart(end + 1, rest), band_right(least <= begin, others, order))
            above: Eq[begin < high, False] = linear(far, start)
            rest_of_them = none_behind(low, high, end + 1, rest, linear(far, start, its_bytes), later)
            return trans(cong(lambda met: (low < end and met) or some(low, high, rest), above), trans(neither(low < end, some(low, high, rest)), rest_of_them))


def or_none(a: Bool, b: Bool, none: Eq[b, False]) -> Eq[a or b, a]:
    match a:
        case True:
            return Refl()
        case False:
            return none


def one_tells(low: Nat, high: Nat, least: Nat, ranges: list[tuple[Nat, Nat]], order: Eq[apart(least, ranges), True]) -> Eq[
    told(low, high, ranges), some(low, high, ranges)
]:
    match ranges:
        case []:
            return Refl()
        case [(begin, end), *rest]:
            others = begin <= end and apart(end + 1, rest)
            its_bytes = band_left(begin <= end, apart(end + 1, rest), band_right(least <= begin, others, order))
            later = band_right(begin <= end, apart(end + 1, rest), band_right(least <= begin, others, order))
            match known(low < end):
                case Inl(above):
                    match known(begin < high):
                        case Inl(yes):
                            return rewrite(above, rewrite(yes, Refl()))
                        case Inr(no):
                            return rewrite(above, rewrite(no, sym(none_behind(low, high, end + 1, rest, linear(no, its_bytes), later))))
                case Inr(under):
                    return rewrite(under, one_tells(low, high, end + 1, rest, later))


def first_tells(low: Nat, high: Nat, run: Eq[low < high, True], begin: Nat, end: Nat, some_bytes: Eq[begin <= end, True], ranges: list[tuple[Nat, Nat]], order: Eq[in_order(begin, ranges), True]) -> Eq[
    told(low, high, joined(begin, end, ranges)), some(low, high, [(begin, end), *ranges])
]:
    """The first joined range that ends above ``low`` answers for all ranges."""
    return trans(
        one_tells(low, high, begin, joined(begin, end, ranges), joined_apart(begin, begin, end, ranges, linear(), some_bytes, order)),
        joined_the_same(low, high, run, begin, end, ranges, order))
