"""An entry of the environment that begins with another byte than the name is no match.

``same_lookup``: whatever the environment holds, looking at the first byte
before the whole comparison finds the same entries. Case counts there, as it
does everywhere but on Windows, and there every entry is compared.
"""
from __future__ import annotations

from pcc.proof.collector_refinement import look
from pcc.proof.env_first_byte_source import asked, matches, same_from
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, subst, sym
from pcc.proof.runtime import Bool, Fn, Nat, linear


def not_alike(entry: Fn[Nat, Nat], name: Fn[Nat, Nat], size: Nat, some: Eq[1 <= size, True], other: Eq[entry(0) == name(0), False]) -> Eq[
    matches(False, entry, name, size), False
]:
    match size:
        case 0:
            return absurd(linear(some))
        case _:
            return subst(lambda b: Eq[(b and same_from(False, entry, name, 0 + 1, size - 1)) and entry(size) == 189, False], sym(other), Refl())


def same_lookup(any_byte: Bool, windows: Bool, entry: Fn[Nat, Nat], name: Fn[Nat, Nat], size: Nat, some: Eq[1 <= size, True],
                case_counts: Eq[(True if windows else False) and (False if any_byte else True), False]) -> Eq[
    asked(any_byte, windows, entry, name, size), matches(windows, entry, name, size)
]:
    """``case_counts``: on Windows every byte is asked about."""
    if any_byte:
        return Refl()
    if windows:
        return absurd(linear(case_counts))
    match look(entry(0) == name(0)):
        case Inl(same):
            return subst(lambda b: Eq[matches(False, entry, name, size) if b else False, matches(False, entry, name, size)], sym(same), Refl())
        case Inr(other):
            none = not_alike(entry, name, size, some, other)
            return subst(lambda b: Eq[matches(False, entry, name, size) if b else False, matches(False, entry, name, size)], sym(other), sym(none))
