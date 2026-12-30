"""Bounds and reduction order for math's short immutable inputs.

Values and partials are represented by IDs. No associativity or other
algebraic property of a floating point operation is assumed. Numeric
rounding and exceptional paths are also compared with CPython directly.
"""
from __future__ import annotations

from pcc.proof.arithmetic import add_mono, mul_mono
from pcc.proof.lists import each, kept, length, length_kept, mapped
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Fn, Nat, linear


def product_magnitude(x: Nat, y: Nat, prefix: Nat,
                      left: Eq[x <= 1073741824, True],
                      right: Eq[y <= 1073741824, True],
                      fits: Eq[prefix <= 2305843009213693952, True]) -> Eq[
    prefix + x * y <= 3458764513820540928, True
]:
    return add_mono(prefix, 2305843009213693952, x * y, 1152921504606846976, fits,
                    mul_mono(x, 1073741824, y, 1073741824, left, right))


def room_for_one_more(lows: list[Nat], nonzero: Fn[Nat, Bool], processed: Nat,
                      previous: Eq[length(lows) <= processed, True], room: Eq[processed < 32, True]) -> Eq[
    length(kept(lows, nonzero)) + 1 <= 32, True
]:
    return linear(length_kept(lows, nonzero), previous, room)


def direct(xs: list[Nat], state: Nat, value: Fn[Nat, Nat], step: Fn[Nat, Nat, Nat]) -> Nat:
    match xs:
        case []:
            return state
        case [x, *rest]:
            return direct(rest, step(value(x))(state), value, step)


def same_order(xs: list[Nat], state: Nat, value: Fn[Nat, Nat], step: Fn[Nat, Nat, Nat]) -> Eq[
    direct(xs, state, value, step), each(step, mapped(xs, value), state)
]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return same_order(rest, step(value(x))(state), value, step)
