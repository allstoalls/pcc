"""Constructor words and own fields of a fresh PEP 585 alias.

The two inputs are identities, including when both are the same object.
An argument tuple supplied by the caller remains a single argument.
The vector binder owns dispatch, including a fallback to ordinary packing.
Observation of a stored field uses its name index, in declaration order.
"""
from __future__ import annotations

from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr
from pcc.proof.runtime import Fn, Nat, rewrite
from pcc.proof.selected_binary import words


def constructor(origin: Nat, arguments: Nat, invoke: Fn[list[Nat], Nat]) -> Eq[
    invoke(words([0, 1], origin, arguments)), invoke([origin, arguments])
]:
    return Refl()


def by_name(field: Nat, origin: Nat, args: Nat, cache: Nat, unpacked: Nat) -> Nat:
    if field == 0:
        return origin
    if field == 1:
        return args
    if field == 2:
        return cache
    return unpacked


def by_slot(field: Nat, slots: tuple[Nat, Nat, Nat, Nat]) -> Nat:
    match slots:
        case (first, second, third, last):
            if field == 0:
                return first
            if field == 1:
                return second
            if field == 2:
                return third
            return last


def same_members(field: Nat, origin: Nat, args: Nat, cache: Nat, unpacked: Nat) -> Eq[
    by_slot(field, (origin, args, cache, unpacked)), by_name(field, origin, args, cache, unpacked)
]:
    match known(field == 0):
        case Inl(first):
            return rewrite(first, Refl())
        case Inr(not_first):
            match known(field == 1):
                case Inl(second):
                    return rewrite(not_first, rewrite(second, Refl()))
                case Inr(not_second):
                    match known(field == 2):
                        case Inl(third):
                            return rewrite(not_first, rewrite(not_second, rewrite(third, Refl())))
                        case Inr(last):
                            return rewrite(not_first, rewrite(not_second, rewrite(last, Refl())))
