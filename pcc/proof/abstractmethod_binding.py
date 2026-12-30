"""The ordinary and vector binders select the same argument for a
successful one-argument binding. The setter can fail. The key table
stores only names and must not stand in for the current dictionary.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Fn, Nat


def via_tuple(args: list[Nat], failed: Bool) -> list[Nat]:
    match args:
        case [value, *rest]:
            if failed:
                return [value, 0]
            return [value, 1, value]
        case []:
            return []


def via_frame(value: Nat, failed: Bool) -> list[Nat]:
    if failed:
        return [value, 0]
    return [value, 1, value]


def same_write_and_return(value: Nat, failed: Bool) -> Eq[
    via_tuple([value], failed), via_frame(value, failed)
]:
    match failed:
        case True:
            return Refl()
        case False:
            return Refl()


def key_substitution(requested: list[Nat], saved: list[Nat], current: Nat,
                     access: Fn[Nat, list[Nat], Nat], checked: Eq[saved, requested]) -> Eq[
    access(current)(saved), access(current)(requested)
]:
    return cong(access(current), checked)
