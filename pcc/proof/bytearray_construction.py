"""An exact immutable source and a fresh mutable payload.

The result records the class, instance, backing owner, contents and live
exports. The intermediate empty value is unobservable only for the two
inherited methods without a finalizer. A hook can observe any other call.
"""
from __future__ import annotations

from pcc.proof.lists import append, same, same_true
from pcc.proof.prelude import Eq, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat


def permitted(hit: Bool, cls: Nat, epoch: Nat, check: Fn[list[Nat], Bool]) -> Bool:
    if hit:
        return True
    return check([cls, epoch])


def same_checks(old: list[Nat], cls: Nat, epoch: Nat, hit: Bool,
                check: Fn[list[Nat], Bool],
                current: Eq[hit, same(old, [cls, epoch])],
                stored: Eq[check(old), True]) -> Eq[
    permitted(hit, cls, epoch, check), check([cls, epoch])
]:
    match hit:
        case False:
            return Refl()
        case True:
            return trans(sym(stored), cong(check, same_true(old, [cls, epoch], sym(current))))


def fill(empty: list[Nat], source: list[Nat]) -> list[Nat]:
    return append(empty, source)


def normal(cls: Nat, instance: Nat, owner: Nat, source: list[Nat]) -> list[Nat]:
    return [cls, instance, owner, 0, *fill([], source)]


def construct(plain_new: Bool, plain_init: Bool, finalizer: Bool, cls: Nat, instance: Nat,
              owner: Nat, source: list[Nat], slow: list[Nat]) -> list[Nat]:
    if plain_new and plain_init and not finalizer:
        return [cls, instance, owner, 0, *source]
    return slow


def same_initial_state(cls: Nat, instance: Nat, owner: Nat, source: list[Nat],
                       slow: list[Nat]) -> Eq[
    construct(True, True, False, cls, instance, owner, source, slow),
    normal(cls, instance, owner, source)
]:
    return Refl()


def keep_allocator(init: Bool, finalizer: Bool, cls: Nat, instance: Nat,
                   owner: Nat, source: list[Nat], slow: list[Nat]) -> Eq[
    construct(False, init, finalizer, cls, instance, owner, source, slow), slow
]:
    return Refl()


def keep_initializer(finalizer: Bool, cls: Nat, instance: Nat,
                     owner: Nat, source: list[Nat], slow: list[Nat]) -> Eq[
    construct(True, False, finalizer, cls, instance, owner, source, slow), slow
]:
    return Refl()


def keep_failure_observer(cls: Nat, instance: Nat, owner: Nat,
                          source: list[Nat], slow: list[Nat]) -> Eq[
    construct(True, True, True, cls, instance, owner, source, slow), slow
]:
    return Refl()
