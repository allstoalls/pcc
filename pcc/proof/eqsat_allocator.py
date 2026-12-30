"""Send a selected allocator the original argument roots.

The lookup precedes the operands. Each word denotes an occurrence, so
two positions with the same value still occupy two slots. The call may
observe the ordered list in any way, including by throwing.

The second theorem covers only the live int and float allocator entries
on a genuine subclass with one exact, matching value. The normal binder
would supply (cls, (value,), {}). Keep the int owner or copy the float,
then construct the instance. The copy and construction functions are
opaque. They can observe all bits of a float, including signed zero.

The outer class call starts after argument evaluation and selection of
the live numeric allocator. Its result determines whether to initialize
and which class to query. A trace interpreter may observe side effects,
an exception, or a non-None initializer result at the recorded calls.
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


# Event 1 calls the selected __new__. An empty result means failure.
# Event 2 asks for the actual class of the returned object, or zero for
# a foreign object. Event 3 looks up __init__ there after __new__ ran.
# A nonzero lookup selects the function called by event 4.
def packed_number(method: Nat, cls: Nat, args: list[Nat], made: list[Nat],
                  owner: Fn[Nat, Nat], select: Fn[Nat, Nat]) -> list[tuple[Nat, list[Nat]]]:
    call = (1, [method, cls, *args])
    match made:
        case []:
            return [call]
        case [instance, *_]:
            check = (2, [instance, cls])
            actual = owner(instance)
            if actual == 0:
                return [call, check]
            lookup = (3, [actual])
            init = select(actual)
            if init == 0:
                return [call, check, lookup]
            return [call, check, lookup, (4, [init, instance, *args])]


def rooted_number(method: Nat, cls: Nat, values: list[Nat], made: list[Nat],
                  owner: Fn[Nat, Nat], select: Fn[Nat, Nat]) -> list[tuple[Nat, list[Nat]]]:
    match values:
        case [value]:
            entered = (1, [method, cls, value])
            match made:
                case []:
                    return [entered]
                case [result, *_]:
                    test = (2, [result, cls])
                    receiver = owner(result)
                    if receiver == 0:
                        return [entered, test]
                    resolve = (3, [receiver])
                    chosen = select(receiver)
                    if chosen == 0:
                        return [entered, test, resolve]
                    return [entered, test, resolve, (4, [chosen, result, value])]
        case _:
            return []


def same_number_trace(method: Nat, cls: Nat, value: Nat, made: list[Nat],
                      owner: Fn[Nat, Nat], select: Fn[Nat, Nat]) -> Eq[
    rooted_number(method, cls, [value], made, owner, select),
    packed_number(method, cls, [value], made, owner, select)
]:
    match made:
        case []:
            return Refl()
        case [obj, *_]:
            match owner(obj) == 0:
                case True:
                    return Refl()
                case False:
                    match select(owner(obj)) == 0:
                        case True:
                            return Refl()
                        case False:
                            return Refl()


def same_construction(method: Nat, cls: Nat, value: Nat, order: list[Nat], count: Nat,
                      made: list[Nat], owner: Fn[Nat, Nat], select: Fn[Nat, Nat],
                      observe: Fn[list[tuple[Nat, list[Nat]]], list[Nat]],
                      valid: Eq[accepts([value], order, count), True]) -> Eq[
    observe(rooted_number(method, cls, taken(order, count), made, owner, select)),
    observe(packed_number(method, cls, [value], made, owner, select))
]:
    words = supplied([value], order, count, valid)
    return rewrite(words, cong(observe, same_number_trace(method, cls, value, made, owner, select)))
