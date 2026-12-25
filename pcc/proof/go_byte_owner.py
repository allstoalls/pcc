"""Conditional, source-bound postconditions for the zero-filled Go result."""
from __future__ import annotations
from pcc.proof.go_byte_owner_source import Published, Refused, outcome, retire, roots
from pcc.proof.memory import Null, Ptr
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat, suc


def invalid_slots(old: Ptr, old_length: Nat, baseline: Nat, new: Ptr, length: Nat, error: Nat) -> Eq[
        outcome(False, True, True, old, old_length, baseline, new, length, error),
        Refused(old, old_length, baseline, 3)]:
    return Refl()


def invalid_length(old: Ptr, old_length: Nat, baseline: Nat, new: Ptr, length: Nat, error: Nat) -> Eq[
        outcome(True, False, True, old, old_length, baseline, new, length, error),
        Refused(old, old_length, baseline, 2)]:
    return Refl()


def allocation_failed(old: Ptr, old_length: Nat, baseline: Nat, new: Ptr, length: Nat, error: Nat) -> Eq[
        outcome(True, True, False, old, old_length, baseline, new, length, error),
        Refused(old, old_length, baseline, error)]:
    return Refl()


def allocated(old: Ptr, old_length: Nat, baseline: Nat, new: Ptr, length: Nat) -> Eq[
        outcome(True, True, True, old, old_length, baseline, new, length, 0),
        Published(new, length, length, baseline, True)]:
    return Refl()


def fresh_root(old: Ptr, old_length: Nat, baseline: Nat, new: Ptr, length: Nat) -> Eq[
        roots(outcome(True, True, True, old, old_length, baseline, new, length, 0)), suc(baseline)]:
    return Refl()


def empty_owner_is_retained(old: Ptr, old_length: Nat, baseline: Nat, new: Ptr) -> Eq[
        outcome(True, True, True, old, old_length, baseline, new, 0, 0),
        Published(new, 0, 0, baseline, True)]:
    return Refl()


def returned_scalar_retires_once(old: Ptr, old_length: Nat, baseline: Nat, new: Ptr, length: Nat) -> Eq[
        retire(outcome(True, True, True, old, old_length, baseline, new, length, 0)),
        Refused(Null(), 0, baseline, 0)]:
    return Refl()


def failure_adds_no_root(old: Ptr, old_length: Nat, baseline: Nat, new: Ptr, length: Nat, error: Nat) -> Eq[
        roots(outcome(True, True, False, old, old_length, baseline, new, length, error)), baseline]:
    return Refl()
