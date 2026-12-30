"""The live method lookup supplies a callable and an optional receiver.
Only the unbound method needs it prepended. The observed call can return
the view, an invalid value or an error. It is never retried after entry.
"""
from __future__ import annotations

from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Fn, Nat


def bound(receiver: Nat, flag: Nat, plain: Bool) -> list[Nat]:
    return append([receiver] if plain else [], [flag])


def vector(receiver: Nat, flag: Nat, plain: Bool) -> list[Nat]:
    if plain:
        return [receiver, flag]
    return [flag]


def same_args(receiver: Nat, flag: Nat, plain: Bool) -> Eq[
    bound(receiver, flag, plain), vector(receiver, flag, plain)
]:
    match plain:
        case True:
            return Refl()
        case False:
            return Refl()


def same_effect(method: Nat, receiver: Nat, flag: Nat, plain: Bool,
                call: Fn[Nat, list[Nat], Nat]) -> Eq[
    call(method)(bound(receiver, flag, plain)), call(method)(vector(receiver, flag, plain))
]:
    return cong(call(method), same_args(receiver, flag, plain))
