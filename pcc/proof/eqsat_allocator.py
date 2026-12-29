"""Send an already selected super allocator the original argument roots.

The lookup precedes the operands. Each word denotes an occurrence, so
two positions with the same value still occupy two slots. The call may
observe the ordered list in any way, including by throwing.

The second theorem covers only the live int and float allocator entries
on a genuine subclass with one exact, matching value. The normal binder
would supply (cls, (value,), {}). Keep the int owner or copy the float,
then construct the instance. The copy and construction functions are
opaque. They can observe all bits of a float, including signed zero.
"""

from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, nat_eq_true
from pcc.proof.lists import length, same, same_true, taken
from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Fn, Nat, rewrite


def accepts(original: list[Nat], order: list[Nat], count: Nat) -> Bool:
    return same(original, order) and count == length(original)


def whole(xs: list[Nat]) -> Eq[taken(xs, length(xs)), xs]:
    match xs:
        case []:
            return Refl()
        case [head, *rest]:
            return cong(lambda items: [head, *items], whole(rest))


def supplied(original: list[Nat], order: list[Nat], count: Nat,
             valid: Eq[accepts(original, order, count), True]) -> Eq[
    taken(order, count), original
]:
    check = same(original, order)
    size = count == length(original)
    agreed = same_true(original, order, band_left(check, size, valid))
    amount = nat_eq_true(count, length(original), band_right(check, size, valid))
    return rewrite(amount, rewrite(agreed, whole(order)))


def same_call(original: list[Nat], order: list[Nat], count: Nat, invoke: Fn[list[Nat], Nat],
              valid: Eq[accepts(original, order, count), True]) -> Eq[
    invoke(taken(order, count)), invoke(original)
]:
    return cong(invoke, supplied(original, order, count, valid))


def bound(floating: Bool, cls: Nat, args: list[Nat], copy: Fn[Nat, Nat],
          build: Fn[Nat, Nat, Nat]) -> Nat:
    match args:
        case [value]:
            payload = copy(value) if floating else value
            return build(cls)(payload)
        case _:
            return 0


def exact(floating: Bool, inputs: list[Nat], copy: Fn[Nat, Nat],
          build: Fn[Nat, Nat, Nat]) -> Nat:
    match inputs:
        case [cls, value]:
            if floating:
                return build(cls)(copy(value))
            return build(cls)(value)
        case _:
            return 0


def same_instance(floating: Bool, cls: Nat, value: Nat, order: list[Nat], count: Nat,
                  copy: Fn[Nat, Nat], build: Fn[Nat, Nat, Nat],
                  valid: Eq[accepts([cls, value], order, count), True]) -> Eq[
    exact(floating, taken(order, count), copy, build), bound(floating, cls, [value], copy, build)
]:
    inputs = supplied([cls, value], order, count, valid)
    match floating:
        case True:
            return rewrite(inputs, Refl())
        case False:
            return rewrite(inputs, Refl())
