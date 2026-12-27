"""Bounds for the native macOS worker's memory estimate after a valid sample.

The counter ABI and pressure checks have their own native tests. File pages
exclude speculative pages already in the available count. These inequalities
bound an estimate, not the memory the OS will make available to a later job.
"""
from __future__ import annotations

from pcc.proof.arithmetic import add_mono_right, le_flip, le_refl, mul_mono
from pcc.proof.prelude import And, Both, Eq, decided
from pcc.proof.runtime import Nat, linear, rewrite


def estimate(available: Nat, inactive: Nat, file_pages: Nat, page_size: Nat) -> Nat:
    if inactive <= file_pages:
        return (available + inactive) * page_size
    return (available + file_pages) * page_size


def scaled(a: Nat, b: Nat, c: Nat, p: Nat, order: Eq[b <= c, True]) -> Eq[
    (a + b) * p <= (a + c) * p, True
]:
    return mul_mono(a + b, a + c, p, p, add_mono_right(a, b, c, order), le_refl(p))


def bounded(a: Nat, b: Nat, c: Nat, p: Nat) -> And[
    Eq[estimate(a, b, c, p) <= (a + b) * p, True],
    Eq[estimate(a, b, c, p) <= (a + c) * p, True],
]:
    return decided(b <= c,
        lambda yes: rewrite(yes, Both(le_refl((a + b) * p), scaled(a, b, c, p, yes))),
        lambda no: rewrite(no, Both(scaled(a, c, b, p, le_flip(b, c, no)), le_refl((a + c) * p))))


def large_worker_limit(regular: Nat, large: Nat, capacity: Nat, other: Nat,
                       minimum: Nat, first: Nat, second: Nat,
                       split: Eq[large + regular, capacity],
                       heavier: Eq[regular < large, True],
                       two_exceed: Eq[regular < minimum + minimum, True],
                       left: Eq[minimum <= first, True],
                       right: Eq[minimum <= second, True]) -> And[
    Eq[capacity < other + large + large, True],
    Eq[capacity < other + large + first + second, True],
]:
    """No admissible set has two large jobs, or a large job and two neighbours.

    A large job leaves one regular slot. Each neighbour pays at least
    the minimum charge. Other sums the remaining reservations. This
    concerns charged sets within capacity, independent of actual RSS.
    """
    return Both(linear(split, heavier), linear(split, two_exceed, left, right))
