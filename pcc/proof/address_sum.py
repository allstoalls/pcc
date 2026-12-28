"""An address that computes its index is the address of the computed index.

The x86-64 back end leaves a sum or a product by 2, 4 or 8 to the address where
its only readers are addresses: ``[base + (x * 8 + 104)]`` becomes
``[base + x * 8 + 104]``. ``same_address``: both are the same number of 64 bits
for every ``base``, ``x``, scale and displacement, also where a sum or a product
went past 64 bits, because the address drops the same multiples of 2 ** 64.
A displacement below 0 stands for the word that it is on the machine.

``address_sum_source.py`` has the operations as the back end takes them. That
the operation has no other reader and that the scale and the displacement fit
the instruction is asked in the pass and not proved.
"""
from __future__ import annotations

from pcc.proof.address_sum_source import (
    Mul2, Mul4, Mul8, Shl1, Shl2, Shl3, Step, Sum, displacement_after, result, scale_after, word,
)
from pcc.proof.arithmetic import add_mul, mul_assoc, mul_comm
from pcc.proof.division import division, mod_less
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Both, Eq, Refl, cong, sym, trans
from pcc.proof.runtime import Nat, linear


def address(base: Nat, index: Nat, scale: Nat, displacement: Nat) -> Nat:
    """``[base + index * scale + displacement]``"""
    return word(base + index * scale + displacement)


def of_a_word(base: Nat, y: Nat, scale: Nat, displacement: Nat) -> Eq[address(base, word(y), scale, displacement), address(base, y, scale, displacement)]:
    """The multiples of 2 ** 64 that the index has dropped are dropped by the address as well."""
    size = 18446744073709551616
    q, r = y // size, y % size
    small = base + r * scale + displacement
    whole: Eq[y * scale, size * (q * scale) + r * scale] = linear(
        cong(lambda n: n * scale, division(y, size, Refl())), add_mul(size * q, r, scale), mul_assoc(size, q, scale),
    )
    match division_unique(
        base + y * scale + displacement, size, q * scale + small // size, small % size,
        linear(whole, division(small, size, Refl())), mod_less(small, size, Refl()), Refl(),
    ):
        case Both(_, rest):
            return sym(rest)


def doubled(base: Nat, x: Nat, factor: Nat, scale: Nat, displacement: Nat) -> Eq[
    address(base, word(x * factor), scale, displacement), address(base, x, scale * factor, displacement + 0 * scale)
]:
    same: Eq[base + x * factor * scale + displacement, base + x * (scale * factor) + (displacement + 0 * scale)] = linear(
        trans(mul_assoc(x, factor, scale), cong(lambda n: x * n, mul_comm(factor, scale))),
    )
    return trans(of_a_word(base, x * factor, scale, displacement), cong(lambda n: word(n), same))


def same_address(step: Step, base: Nat, x: Nat, scale: Nat, displacement: Nat) -> Eq[
    address(base, result(step, x), scale, displacement),
    address(base, x, scale_after(step, scale), displacement_after(step, scale, displacement)),
]:
    match step:
        case Sum(n):
            moved: Eq[base + (x + n) * scale + displacement, base + x * (scale * 1) + (displacement + n * scale)] = linear(add_mul(x, n, scale))
            return trans(of_a_word(base, x + n, scale, displacement), cong(lambda n: word(n), moved))
        case Mul2():
            return doubled(base, x, 2, scale, displacement)
        case Mul4():
            return doubled(base, x, 4, scale, displacement)
        case Mul8():
            return doubled(base, x, 8, scale, displacement)
        case Shl1():
            return doubled(base, x, 2, scale, displacement)
        case Shl2():
            return doubled(base, x, 4, scale, displacement)
        case Shl3():
            return doubled(base, x, 8, scale, displacement)
