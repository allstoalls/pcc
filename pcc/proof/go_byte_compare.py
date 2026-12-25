"""Conditional ownership and guarded read bounds of the exact Compare lane."""
from __future__ import annotations
from pcc.proof.arithmetic import le_refl, le_step, le_trans, lt_false_le, lt_from_le, lt_suc_le
from pcc.proof.go_byte_compare_source import Pair, borrowed_compare, registered_left, registered_right, retired, roots
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat, suc


def first_published(base: Nat) -> Eq[roots(registered_left(base, True)), suc(base)]:
    return Refl()


def pair_published(base: Nat) -> Eq[roots(registered_right(registered_left(base, True), True)), suc(suc(base))]:
    return Refl()


def second_failure_preserves_left(base: Nat) -> Eq[roots(registered_right(registered_left(base, True), False)), suc(base)]:
    return Refl()


def compare_preserves_roots(base: Nat, left: Bool, right: Bool) -> Eq[
        roots(borrowed_compare(Pair(base, left, right))), roots(Pair(base, left, right))]:
    return Refl()


def failure_retires_left(base: Nat) -> Eq[roots(retired(registered_right(registered_left(base, True), False))), base]:
    return Refl()


def compare_return_retires_pair(base: Nat) -> Eq[
        roots(retired(borrowed_compare(registered_right(registered_left(base, True), True)))), base]:
    return Refl()


def retire_any_live_pair(base: Nat, left: Bool, right: Bool) -> Eq[roots(retired(Pair(base, left, right))), base]:
    return Refl()


def left_extent_bounds_right(a: Nat, b: Nat, i: Nat, choose: Eq[a < b, True], guard: Eq[i < a, True]) -> Eq[i < b, True]:
    return lt_from_le(i, b, le_trans(suc(i), a, b, lt_suc_le(i, a, guard),
                       le_trans(a, suc(a), b, le_step(a, a, le_refl(a)), lt_suc_le(a, b, choose))))


def right_extent_bounds_left(a: Nat, b: Nat, i: Nat, choose: Eq[a < b, False], guard: Eq[i < b, True]) -> Eq[i < a, True]:
    return lt_from_le(i, a, le_trans(suc(i), b, a, lt_suc_le(i, b, guard), lt_false_le(a, b, choose)))


def guarded_increment_bounded(i: Nat, n: Nat, cap: Nat, guard: Eq[i < n, True], extent_bound: Eq[n <= cap, True]) -> Eq[suc(i) <= cap, True]:
    return le_trans(suc(i), n, cap, lt_suc_le(i, n, guard), extent_bound)
