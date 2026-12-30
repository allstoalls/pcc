"""input compares only against descriptors 0 and 1 and catches every
exception from the selected method. A natural number n encodes fd n-1.
Zero encodes the negative answer. Errors converting a returned object
are distinct from the errors caught during the call.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Just, Maybe, Nothing, Refl
from pcc.proof.runtime import Bool, Fn, Nat


def compare(fd: Maybe[Nat], stdout: Bool) -> Bool:
    match fd:
        case Nothing():
            return False
        case Just(number):
            if stdout:
                return number == 2
            return number == 1


def discarded(stdout: Bool) -> Eq[compare(Nothing(), stdout), compare(Just(0), stdout)]:
    match stdout:
        case True:
            return Refl()
        case False:
            return Refl()


def choose(known: Bool, selected: Nat, call: Fn[Nat, Maybe[Nat]]) -> Maybe[Nat]:
    if known:
        return Just(0)
    return call(selected)


def keep_override(selected: Nat, call: Fn[Nat, Maybe[Nat]]) -> Eq[
    choose(False, selected, call), call(selected)
]:
    return Refl()


def known_unsupported(selected: Nat, call: Fn[Nat, Maybe[Nat]], stdout: Bool) -> Eq[
    compare(Nothing(), stdout), compare(choose(True, selected, call), stdout)
]:
    return discarded(stdout)
