"""A function gives its caller back every register that it saved.

``saved`` are the values that the registers have on entry. The function pushes
them in the order ``pushes`` and pops them in the order ``pops``. Each pop
then takes the value of the register that it names, and the last one leaves
the stack as the pushes found it: ``each_register_gets_its_value`` and
``the_stack_is_as_before``.

That the body leaves the stack pointer and the pushed words alone is a premise:
the typed route gives a function a frame of one size.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Nat, rewrite
from pcc.proof.saved_registers_source import onto, pops, pushes


def join(values: list[Nat], stack: list[Nat]) -> list[Nat]:
    match values:
        case []:
            return stack
        case [first, *rest]:
            return [first, *join(rest, stack)]


def taken(names: list[Nat], stack: list[Nat]) -> list[Nat]:
    """What one pop for each of ``names`` takes."""
    match names:
        case []:
            return []
        case [_, *rest]:
            match stack:
                case []:
                    return []
                case [top, *below]:
                    return [top, *taken(rest, below)]


def under(names: list[Nat], stack: list[Nat]) -> list[Nat]:
    """The stack after one pop for each of ``names``."""
    match names:
        case []:
            return stack
        case [_, *rest]:
            match stack:
                case []:
                    return []
                case [_, *below]:
                    return under(rest, below)


def turned_twice(values: list[Nat], more: list[Nat], stack: list[Nat]) -> Eq[
    onto(onto(values, more), stack), onto(more, join(values, stack))
]:
    match values:
        case []:
            return Refl()
        case [first, *rest]:
            return turned_twice(rest, [first, *more], stack)


def pushed_from_the_last(saved: list[Nat], stack: list[Nat]) -> Eq[onto(pushes(saved), stack), join(saved, stack)]:
    return turned_twice(saved, [], stack)


def taken_from_a_join(saved: list[Nat], stack: list[Nat]) -> Eq[taken(saved, join(saved, stack)), saved]:
    match saved:
        case []:
            return Refl()
        case [first, *rest]:
            return cong(lambda others: [first, *others], taken_from_a_join(rest, stack))


def under_a_join(saved: list[Nat], stack: list[Nat]) -> Eq[under(saved, join(saved, stack)), stack]:
    match saved:
        case []:
            return Refl()
        case [_, *rest]:
            return under_a_join(rest, stack)


def each_register_gets_its_value(saved: list[Nat], stack: list[Nat]) -> Eq[
    taken(pops(saved), onto(pushes(saved), stack)), pops(saved)
]:
    return rewrite(pushed_from_the_last(saved, stack), taken_from_a_join(saved, stack))


def the_stack_is_as_before(saved: list[Nat], stack: list[Nat]) -> Eq[
    under(pops(saved), onto(pushes(saved), stack)), stack
]:
    return rewrite(pushed_from_the_last(saved, stack), under_a_join(saved, stack))
