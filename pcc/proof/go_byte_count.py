"""Conditional owner/root stability and finite unsigned byte count bounds."""
from __future__ import annotations
from pcc.proof.arithmetic import le_refl, le_step, le_trans, lt_suc_le
from pcc.proof.go_byte_count_source import advance_count, begin_count, borrowed_count
from pcc.proof.go_byte_compare_source import Pair, roots, retired
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat, suc


def count_registered(base: Nat) -> Eq[roots(begin_count(base, True)), suc(base)]:
    return Refl()


def count_nil(base: Nat) -> Eq[roots(begin_count(base, False)), base]:
    return Refl()


def count_borrow_preserves_root(base: Nat, acquired: Bool) -> Eq[
        roots(borrowed_count(base, acquired)), roots(Pair(base, acquired, False))]:
    return Refl()


def count_return_retires(base: Nat, acquired: Bool) -> Eq[roots(retired(borrowed_count(base, acquired))), base]:
    return Refl()


def count_failed_acquisition_retires(base: Nat) -> Eq[roots(retired(begin_count(base, False))), base]:
    return Refl()


def count_read_in_extent(index: Nat, extent: Nat, cap: Nat,
        guard: Eq[index < extent, True], size: Eq[extent <= cap, True]) -> Eq[suc(index) <= cap, True]:
    return le_trans(suc(index), extent, cap, lt_suc_le(index, extent, guard), size)


def count_match_bound(total: Nat, index: Nat,
        prior: Eq[total <= index, True]) -> Eq[advance_count(total, True) <= suc(index), True]:
    return prior


def count_miss_bound(total: Nat, index: Nat,
        prior: Eq[total <= index, True]) -> Eq[advance_count(total, False) <= suc(index), True]:
    return le_step(total, index, prior)


def count_result_bound(total: Nat, index: Nat, extent: Nat,
        prior: Eq[total <= index, True], within: Eq[index <= extent, True]) -> Eq[total <= extent, True]:
    return le_trans(total, index, extent, prior, within)
