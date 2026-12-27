"""Bounds on AArch64 branches between verified sections.

Assume the actual site and the addend-free target lie in their section
extents. The integer displacement is encoded in address comparisons to
avoid truncated subtraction. Counts refer to branch sites, not executions.
"""
from __future__ import annotations

from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl
from pcc.proof.runtime import Bool, Nat, linear, rewrite


def distant(site: Nat, target: Nat, reach: Nat) -> Bool:
    return site + reach <= target or target + reach < site


def guaranteed(start: Nat, end: Nat, first: Nat, last: Nat, reach: Nat) -> Bool:
    return end + reach <= first or last + reach < start


def possible(start: Nat, end: Nat, first: Nat, last: Nat, reach: Nat) -> Bool:
    return start + reach <= last or first + reach < end


def right_case(a: Bool, b: Bool, either: Eq[a or b, True], miss: Eq[a, False]) -> Eq[b, True]:
    match miss:
        case Refl():
            return either


def from_right(a: Bool, b: Bool, right: Eq[b, True]) -> Eq[a or b, True]:
    match known(a):
        case Inl(yes):
            return rewrite(yes, Refl())
        case Inr(no):
            return rewrite(no, right)


def every_site_needs_thunk(start: Nat, end: Nat, first: Nat, last: Nat, reach: Nat,
        site: Nat, target: Nat, at: Eq[start <= site, True], inside: Eq[site <= end, True],
        lo: Eq[first <= target, True], hi: Eq[target <= last, True],
        counted: Eq[guaranteed(start, end, first, last, reach), True]) -> Eq[distant(site, target, reach), True]:
    match known(end + reach <= first):
        case Inl(forward):
            far: Eq[site + reach <= target, True] = linear(inside, forward, lo)
            return rewrite(far, Refl())
        case Inr(miss):
            back = right_case(end + reach <= first, last + reach < start, counted, miss)
            return from_right(site + reach <= target, target + reach < site, linear(hi, back, at))


def every_long_site_counted(start: Nat, end: Nat, first: Nat, last: Nat, reach: Nat,
        site: Nat, target: Nat, at: Eq[start <= site, True], inside: Eq[site <= end, True],
        lo: Eq[first <= target, True], hi: Eq[target <= last, True],
        far: Eq[distant(site, target, reach), True]) -> Eq[possible(start, end, first, last, reach), True]:
    match known(site + reach <= target):
        case Inl(forward):
            counted: Eq[start + reach <= last, True] = linear(at, forward, hi)
            return rewrite(counted, Refl())
        case Inr(miss):
            back = right_case(site + reach <= target, target + reach < site, far, miss)
            return from_right(start + reach <= last, first + reach < end, linear(lo, back, inside))


def combine(count: Nat, bound: Nat, extra: Nat, allowance: Nat,
        first: Eq[count <= bound, True], more: Eq[extra <= allowance, True]) -> Eq[
        count + extra <= bound + allowance, True]:
    return linear(first, more)


def strictly_fewer(old: Nat, new: Nat, minimum: Nat, maximum: Nat,
        lower: Eq[minimum <= old, True], upper: Eq[new <= maximum, True],
        chosen: Eq[maximum < minimum, True]) -> Eq[new < old, True]:
    return linear(lower, upper, chosen)


def slot_reachable(site: Nat, through: Nat, begin: Nat, last_slot: Nat,
        slot: Nat, reach: Nat,
        next_site: Eq[through <= site, True], covered: Eq[site <= begin + reach, True],
        first: Eq[begin <= slot, True], last: Eq[slot <= last_slot, True],
        overlap: Eq[last_slot < through + reach, True]) -> Eq[distant(site, slot, reach), False]:
    """Reach any slot from the previous boundary to this island's far edge."""
    forward: Eq[site + reach <= slot, False] = linear(last, overlap, next_site)
    backward: Eq[slot + reach < site, False] = linear(first, covered)
    return rewrite(forward, backward)
