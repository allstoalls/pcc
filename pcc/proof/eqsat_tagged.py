"""Truth of a masked tagged integer without making an intermediate object.

A tagged word stores 63 payload bits, low bit first, above the tag bit 1.
The payload of a negative integer is its low 63 two's-complement bits. A
nonnegative mask below 2**62 clears every higher bit, so those bits alone
determine the result, which fits in a tag. No payload denotes a heap owner.
The frontend first tests the tag on a bound, private, native object slot.
All other values still run Python's operator and truth protocols.
"""

from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, le_refl, mul_mono, nat_eq_true
from pcc.proof.division import division, mod_less
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Eq, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Nat, linear, rewrite, suc


def tag(payload: Nat) -> Nat:
    return 2 * payload + 1


def untag(word: Nat) -> Nat:
    return word // 2


def round_trip(payload: Nat) -> Eq[untag(tag(payload)), payload]:
    return division_unique(tag(payload), 2, payload, 1, Refl(), Refl(), Refl()).left


def masked(x: Nat, y: Nat, width: Nat) -> Nat:
    """The low width bits of x AND y."""
    match width:
        case 0:
            return 0
        case _:
            return (x % 2) * (y % 2) + 2 * masked(x // 2, y // 2, width - 1)


def boxed_test(word: Nat, mask: Nat, width: Nat) -> Bool:
    value = masked(untag(word), mask, width)
    return 0 < untag(tag(value))


def word_test(word: Nat, shifted: Nat, width: Nat) -> Bool:
    return 0 < masked(word, shifted, suc(width))


def accepts(mask: Nat, shifted: Nat) -> Bool:
    return mask < 4611686018427387904 and shifted == 2 * mask


def mask_bound(x: Nat, y: Nat, width: Nat) -> Eq[masked(x, y, width) <= y, True]:
    match width:
        case 0:
            return Refl()
        case _:
            low = mul_mono(x % 2, 1, y % 2, y % 2, linear(mod_less(x, 2, Refl())), le_refl(y % 2))
            return linear(low, mask_bound(x // 2, y // 2, width - 1), division(y, 2, Refl()))


def no_heap_box(payload: Nat, mask: Nat, shifted: Nat, width: Nat,
                yes: Eq[accepts(mask, shifted), True]) -> Eq[
    masked(untag(tag(payload)), mask, width) < 4611686018427387904, True
]:
    room = band_left(mask < 4611686018427387904, shifted == 2 * mask, yes)
    return linear(room, mask_bound(untag(tag(payload)), mask, width))


def twice_positive(n: Nat) -> Eq[0 < 2 * n, 0 < n]:
    match n:
        case 0:
            return Refl()
        case _:
            return Refl()


def same_truth(payload: Nat, mask: Nat, shifted: Nat, width: Nat,
               yes: Eq[accepts(mask, shifted), True]) -> Eq[
    word_test(tag(payload), shifted, width), boxed_test(tag(payload), mask, width)
]:
    exact = nat_eq_true(shifted, 2 * mask, band_right(mask < 4611686018427387904, shifted == 2 * mask, yes))
    parts = division_unique(shifted, 2, mask, 0, linear(exact), Refl(), Refl())
    value = masked(untag(tag(payload)), mask, width)
    scaled: Eq[masked(tag(payload), shifted, suc(width)), 2 * value] = rewrite(
        parts.right, rewrite(parts.left, linear()))
    return trans(cong(lambda n: 0 < n, scaled),
                 trans(twice_positive(value), cong(lambda n: 0 < n, sym(round_trip(value)))))
