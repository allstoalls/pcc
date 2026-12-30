"""The factory's field names are distinct and its private dict has exact
string keys. A bit per field therefore records both the result of pop and
the result of a non-destructive lookup. A key can affect only its own bit.
The ordinary iterator visits exactly the payload positions. Object IDs
may coincide, including on opposite sides of a change.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Fn, Nat


def popped(bits: list[Bool], at: Nat, old: Fn[Nat, Nat], new: Fn[Nat, Nat]) -> list[Nat]:
    match bits:
        case []:
            return []
        case [found, *rest]:
            value = new(at) if found else old(at)
            return [value, *popped(rest, at + 1, old, new)]


def bound(bits: list[Bool], at: Nat, old: Fn[Nat, Nat], new: Fn[Nat, Nat]) -> list[Nat]:
    match bits:
        case []:
            return []
        case [True, *rest]:
            return [new(at), *bound(rest, at + 1, old, new)]
        case [False, *rest]:
            return [old(at), *bound(rest, at + 1, old, new)]


def same_owners(bits: list[Bool], at: Nat, old: Fn[Nat, Nat], new: Fn[Nat, Nat]) -> Eq[
    bound(bits, at, old, new), popped(bits, at, old, new)
]:
    match bits:
        case []:
            return Refl()
        case [True, *rest]:
            return cong(lambda tail: [new(at), *tail], same_owners(rest, at + 1, old, new))
        case [False, *rest]:
            return cong(lambda tail: [old(at), *tail], same_owners(rest, at + 1, old, new))


def dispatch(ordinary: Bool, all_known: Bool, original: Nat,
             make: Fn[list[Nat], Nat], bits: list[Bool], old: Fn[Nat, Nat], new: Fn[Nat, Nat]) -> Nat:
    if ordinary:
        if all_known:
            return make(bound(bits, 0, old, new))
    return original


def same_maker(make: Fn[list[Nat], Nat], bits: list[Bool], old: Fn[Nat, Nat], new: Fn[Nat, Nat],
               original: Nat) -> Eq[
    dispatch(True, True, original, make, bits, old, new), make(popped(bits, 0, old, new))
]:
    return cong(make, same_owners(bits, 0, old, new))


def keep_override(known: Bool, make: Fn[list[Nat], Nat], bits: list[Bool], old: Fn[Nat, Nat],
                  new: Fn[Nat, Nat], original: Nat) -> Eq[
    dispatch(False, known, original, make, bits, old, new), original
]:
    return Refl()


def keep_unknown_field(make: Fn[list[Nat], Nat], bits: list[Bool], old: Fn[Nat, Nat],
                       new: Fn[Nat, Nat], original: Nat) -> Eq[
    dispatch(True, False, original, make, bits, old, new), original
]:
    return Refl()
