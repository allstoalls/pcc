"""A first-byte index may remove only records with a different initial.

A record holds its initial, the remaining name (an arbitrary identity),
and the value of one field. Zero represents no text. The same selection
argument applies to the special-method table after the leading underscores.
Order matters even when the same name occurs more than once.
"""
from __future__ import annotations

from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr
from pcc.proof.runtime import Nat, rewrite


def full(records: list[tuple[Nat, Nat, Nat]], initial: Nat, name: Nat) -> Nat:
    match records:
        case []:
            return 0
        case [(first, rest, value), *tail]:
            if first == initial:
                if rest == name:
                    return value
            return full(tail, initial, name)


def bucket(records: list[tuple[Nat, Nat, Nat]], initial: Nat) -> list[tuple[Nat, Nat]]:
    match records:
        case []:
            return []
        case [(first, rest, value), *tail]:
            if first == initial:
                return [(rest, value), *bucket(tail, initial)]
            return bucket(tail, initial)


def within(entries: list[tuple[Nat, Nat]], name: Nat) -> Nat:
    match entries:
        case []:
            return 0
        case [(rest, value), *tail]:
            if rest == name:
                return value
            return within(tail, name)


def same_field(records: list[tuple[Nat, Nat, Nat]], initial: Nat, name: Nat) -> Eq[
    within(bucket(records, initial), name), full(records, initial, name)
]:
    match records:
        case []:
            return Refl()
        case [(first, rest, value), *tail]:
            after = same_field(tail, initial, name)
            match known(first == initial):
                case Inr(other):
                    return rewrite(other, after)
                case Inl(found):
                    match known(rest == name):
                        case Inl(hit):
                            return rewrite(found, rewrite(hit, Refl()))
                        case Inr(miss):
                            return rewrite(found, rewrite(miss, after))
