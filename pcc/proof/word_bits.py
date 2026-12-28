"""The length and the set bits of a word, found in six steps each.

``int.bit_length`` shifted a word until it was 0 and ``int.bit_count`` added
its bits one after the other. ``_word_bit_length`` asks whether anything is set
from bit 32 on and goes on with that half, then with bit 16 and so on.
``either_half`` is a step for any place to cut: the length of the bits is the
length of the high part plus what lies below it, or that of the low part when
the high part is 0.

``_word_bit_count`` adds neighbours: pairs of bits, then pairs of these counts,
until one count is left. ``same_sum``: a step leaves the sum as it is, and
``no_overflow``: a count of a field is at most the number of its bits, so the
next field never gets a carry. ``one_count`` puts the steps together.

Bits are listed lowest first.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right
from pcc.proof.lists import append, length, total
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, cong, sym, trans
from pcc.proof.range_test import both
from pcc.proof.runtime import Bool, Nat, linear, rewrite
from pcc.proof.word_carry import zero


def highest(bits: list[Bool]) -> Nat:
    """One more than the place of the highest set bit, 0 without one."""
    match bits:
        case []:
            return 0
        case [bit, *rest]:
            alone: Nat = 1 if bit else 0
            return alone if zero(rest) else highest(rest) + 1


def zero_both(low: list[Bool], high: list[Bool], clear: Eq[zero(high), True]) -> Eq[zero(append(low, high)), zero(low)]:
    match low:
        case []:
            return clear
        case [bit, *rest]:
            return cong(lambda none: not bit and none, zero_both(rest, high, clear))


def set_above(low: list[Bool], high: list[Bool], some: Eq[zero(high), False]) -> Eq[zero(append(low, high)), False]:
    match low:
        case []:
            return some
        case [bit, *rest]:
            match bit:
                case True:
                    return Refl()
                case False:
                    return set_above(rest, high, some)


def none_set(bits: list[Bool], clear: Eq[zero(bits), True]) -> Eq[highest(bits), 0]:
    match bits:
        case []:
            return Refl()
        case [bit, *rest]:
            match bit:
                case True:
                    return linear(clear)
                case False:
                    return rewrite(clear, Refl())


def high_half(low: list[Bool], high: list[Bool], some: Eq[zero(high), False]) -> Eq[highest(append(low, high)), highest(high) + length(low)]:
    match low:
        case []:
            return linear()
        case [_, *rest]:
            return rewrite(set_above(rest, high, some), cong(lambda n: n + 1, high_half(rest, high, some)))


def low_half(low: list[Bool], high: list[Bool], clear: Eq[zero(high), True]) -> Eq[highest(append(low, high)), highest(low)]:
    match low:
        case []:
            return none_set(high, clear)
        case [bit, *rest]:
            match known(zero(rest)):
                case Inl(none):
                    return rewrite(none, rewrite(trans(zero_both(rest, high, clear), none), Refl()))
                case Inr(more):
                    return rewrite(more, rewrite(trans(zero_both(rest, high, clear), more), cong(lambda n: n + 1, low_half(rest, high, clear))))


def either_half(low: list[Bool], high: list[Bool]) -> Eq[highest(append(low, high)), highest(low) if zero(high) else highest(high) + length(low)]:
    match known(zero(high)):
        case Inl(clear):
            return rewrite(clear, low_half(low, high, clear))
        case Inr(some):
            return rewrite(some, high_half(low, high, some))


def added(counts: list[Nat]) -> list[Nat]:
    """Each count and the one above it."""
    match counts:
        case [one, other, *rest]:
            return [one + other, *added(rest)]
        case _:
            return counts


def same_sum(counts: list[Nat]) -> Eq[total(added(counts)), total(counts)]:
    match counts:
        case []:
            return Refl()
        case [_]:
            return Refl()
        case [one, other, *rest]:
            later = same_sum(rest)
            return linear(later)


def at_most(counts: list[Nat], width: Nat) -> Bool:
    match counts:
        case []:
            return True
        case [one, *rest]:
            return one <= width and at_most(rest, width)


def no_overflow(counts: list[Nat], width: Nat, small: Eq[at_most(counts, width), True]) -> Eq[at_most(added(counts), width + width), True]:
    match counts:
        case []:
            return Refl()
        case [one]:
            return both(one <= width + width, True, linear(band_left(one <= width, True, small)), Refl())
        case [one, other, *rest]:
            others = other <= width and at_most(rest, width)
            behind = band_right(one <= width, others, small)
            return both(
                one + other <= width + width, at_most(added(rest), width + width),
                linear(band_left(one <= width, others, small), band_left(other <= width, at_most(rest, width), behind)),
                no_overflow(rest, width, band_right(other <= width, at_most(rest, width), behind)))


def after(steps: Nat, counts: list[Nat]) -> list[Nat]:
    match steps:
        case 0:
            return counts
        case _:
            return after(steps - 1, added(counts))


def one_count(steps: Nat, counts: list[Nat]) -> Eq[total(after(steps, counts)), total(counts)]:
    """However many steps there are, the counts that are left have the sum of
    the bits. For the 64 bits of a word one count is left after six."""
    match steps:
        case 0:
            return Refl()
        case _:
            return trans(one_count(steps - 1, added(counts)), same_sum(counts))
