"""Ordered union insertion for classes with identity equality (PEP 604).

The original traversal scans each retained member before appending the
right operand. A union containing two distinct ordinary classes already
has its first-occurrence order. Treat the union constructor as an arbitrary
observable operation, including generation of a new identity.
"""
from __future__ import annotations

from pcc.proof.lists import append, mapped
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl
from pcc.proof.runtime import Bool, Fn, Nat, rewrite


def seen(xs: list[Nat], key: Nat) -> Bool:
    match xs:
        case []:
            return False
        case [x, *rest]:
            return True if x == key else seen(rest, key)


def inserted(xs: list[Nat], key: Nat) -> list[Nat]:
    return xs if seen(xs, key) else append(xs, [key])


def extend(a: Nat, b: Nat, x: Nat, build: Fn[list[Nat], Nat]) -> Nat:
    if a == x:
        return build([a, b])
    if b == x:
        return build([a, b])
    return build([a, b, x])


def ordered(a: Nat, b: Nat, x: Nat, build: Fn[list[Nat], Nat]) -> Eq[
    extend(a, b, x, build), build(inserted([a, b], x))
]:
    match known(a == x):
        case Inl(first):
            return rewrite(first, Refl())
        case Inr(different):
            match known(b == x):
                case Inl(second):
                    return rewrite(different, rewrite(second, Refl()))
                case Inr(fresh):
                    return rewrite(different, rewrite(fresh, Refl()))


def singleton(parameter: Nat, lookup: Fn[Nat, Nat], apply: Fn[list[Nat], Nat]) -> Eq[
    apply([lookup(parameter)]), apply(mapped([parameter], lookup))
]:
    return Refl()
