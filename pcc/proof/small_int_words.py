"""Small ints are added, compared and masked by the words that hold them.

A small int x is the word 2x+1. codegen/tagged_int_words.py does not take the
words apart: the sum of 2x+1 and 2y is the word of x+y (``adds``), 2x times y
is the word of x*y without its low bit (``multiplies``), and words are in the
order of their numbers (``in_order``). A word of twice as many numbers holds
the result exactly where the number is a small int (``fits``, ``fits_even``),
so the overflow flag of the machine's operation is the whole question of
whether the result is one: ``sum_or_not``, ``difference_or_not`` and
``product_or_not`` compare that with unpacking, computing, asking for the range
and packing again.

``&``, ``|`` and ``^`` work on the bits of the words. An int is here the list
of its bits, lowest first, and the bit that goes on without end above them,
which is set for a negative int (``number``). ``tagged``: one more set bit
below them is the word. ``and_word``, ``or_word`` and ``xor_word`` have the
three operations, and ``masked_word`` the remainder for a power of two: the
low bits of any number, negative ones included, are what is left when a
multiple of that power is taken away (``low_bits``), and they are less than it
(``below``).

``x << n`` is the product of x and the machine's ``1 << n`` (``shift_or_not``).
The machine's shift of a word to the right drops its lowest bits, the tag among
them; what was the lowest bit of the result's number lies above the place of
the tag then, which is set again (``shifted_word``). The bits that are left are
the quotient, rounded down: ``low_bits`` and ``below`` again. A quotient by a
constant is taken from a number that is not negative (constant_division.py) and
is not more than it (``small_quotient``).
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.constant_division import at_most_all
from pcc.proof.integer import int_ext, int_mul_comm, mul_balance, neg, pos
from pcc.proof.lists import append, dropped, length
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, linear, negsuc, nonneg, rewrite
from pcc.proof.word_carry import combined


def twice(x: Int) -> Int:
    return x + x


def word(x: Int) -> Int:
    return x + x + 1


def adds(x: Int, y: Int) -> Eq[word(x) + twice(y), word(x + y)]:
    return linear()


def subtracts(x: Int, y: Int) -> Eq[word(x) + -twice(y), word(x + -y)]:
    return linear()


def twice_up(x: Int) -> Eq[pos(twice(x)), pos(x) + pos(x)]:
    match x:
        case nonneg(_):
            return Refl()
        case _:
            return Refl()


def twice_down(x: Int) -> Eq[neg(twice(x)), neg(x) + neg(x)]:
    match x:
        case nonneg(_):
            return Refl()
        case _:
            return linear()


def multiplies(x: Int, y: Int) -> Eq[twice(x) * y, twice(x * y)]:
    up: Eq[pos(twice(x)) * pos(y), (pos(x) + pos(x)) * pos(y)] = cong(lambda n: n * pos(y), twice_up(x))
    up_down: Eq[pos(twice(x)) * neg(y), (pos(x) + pos(x)) * neg(y)] = cong(lambda n: n * neg(y), twice_up(x))
    down: Eq[neg(twice(x)) * neg(y), (neg(x) + neg(x)) * neg(y)] = cong(lambda n: n * neg(y), twice_down(x))
    down_up: Eq[neg(twice(x)) * pos(y), (neg(x) + neg(x)) * pos(y)] = cong(lambda n: n * pos(y), twice_down(x))
    return int_ext(twice(x) * y, twice(x * y), linear(
        mul_balance(twice(x), y), mul_balance(x, y), twice_up(x * y), twice_down(x * y), up, up_down, down, down_up))


# -- what fits ---------------------------------------------------------------------

def alike(first: Bool, second: Bool, there: Fn[Eq[second, True], Eq[first, True]], back: Fn[Eq[second, False], Eq[first, False]]) -> Eq[first, second]:
    match known(second):
        case Inl(yes):
            return trans(there(yes), sym(yes))
        case Inr(no):
            return trans(back(no), sym(no))


def holds(w: Int, half: Nat) -> Bool:
    """Whether a signed word with ``half`` numbers on each side of 0 holds ``w``."""
    return -nonneg(half) <= w and w < nonneg(half)


def in_order(x: Int, y: Int) -> Eq[word(x) <= word(y), x <= y]:
    return alike(word(x) <= word(y), x <= y, lambda yes: linear(yes), lambda no: linear(no))


def in_strict_order(x: Int, y: Int) -> Eq[word(x) < word(y), x < y]:
    return alike(word(x) < word(y), x < y, lambda yes: linear(yes), lambda no: linear(no))


def same_word(x: Int, y: Int, e: Eq[word(x), word(y)]) -> Eq[x, y]:
    return linear(e)


def fits(x: Int, half: Nat) -> Eq[holds(word(x), half + half), holds(x, half)]:
    low: Eq[-nonneg(half + half) <= word(x), -nonneg(half) <= x] = alike(
        -nonneg(half + half) <= word(x), -nonneg(half) <= x, lambda yes: linear(yes), lambda no: linear(no))
    high: Eq[word(x) < nonneg(half + half), x < nonneg(half)] = alike(
        word(x) < nonneg(half + half), x < nonneg(half), lambda yes: linear(yes), lambda no: linear(no))
    return rewrite(low, rewrite(high, Refl()))


def fits_even(x: Int, half: Nat) -> Eq[holds(twice(x), half + half), holds(x, half)]:
    low: Eq[-nonneg(half + half) <= twice(x), -nonneg(half) <= x] = alike(
        -nonneg(half + half) <= twice(x), -nonneg(half) <= x, lambda yes: linear(yes), lambda no: linear(no))
    high: Eq[twice(x) < nonneg(half + half), x < nonneg(half)] = alike(
        twice(x) < nonneg(half + half), x < nonneg(half), lambda yes: linear(yes), lambda no: linear(no))
    return rewrite(low, rewrite(high, Refl()))


# -- the operations ----------------------------------------------------------------

class Way(Data):
    pass


@dataclass(frozen=True)
class Fast(Way):
    word: Int


@dataclass(frozen=True)
class Slow(Way):
    pass


def packed(x: Int, half: Nat) -> Way:
    """The word of a number that is a small int; for any other the runtime is called."""
    return Fast(word(x)) if holds(x, half) else Slow()


def checked(result: Int, tag: Int, half: Nat) -> Way:
    """A signed operation with a result of ``result``, and ``tag`` added where it did not overflow."""
    return Fast(result + tag) if holds(result, half + half) else Slow()


def no_tag(w: Int) -> Eq[w + 0, w]:
    return linear()


def sum_or_not(x: Int, y: Int, half: Nat) -> Eq[checked(word(x) + twice(y), 0, half), packed(x + y, half)]:
    return rewrite(adds(x, y), rewrite(fits(x + y, half), rewrite(no_tag(word(x + y)), Refl())))


def difference_or_not(x: Int, y: Int, half: Nat) -> Eq[checked(word(x) + -twice(y), 0, half), packed(x + -y, half)]:
    return rewrite(subtracts(x, y), rewrite(fits(x + -y, half), rewrite(no_tag(word(x + -y)), Refl())))


def product_or_not(x: Int, y: Int, half: Nat) -> Eq[checked(twice(x) * y, 1, half), packed(x * y, half)]:
    return rewrite(multiplies(x, y), rewrite(fits_even(x * y, half), Refl()))


# -- bits --------------------------------------------------------------------------

def number(bits: list[Bool], sign: Bool) -> Int:
    """The int with these bits, lowest first, and ``sign`` for all above them."""
    match bits:
        case []:
            return negsuc(0) if sign else nonneg(0)
        case [bit, *rest]:
            low: Int = nonneg(1) if bit else nonneg(0)
            return low + twice(number(rest, sign))


def tagged(bits: list[Bool], sign: Bool) -> Eq[number([True, *bits], sign), word(number(bits, sign))]:
    return linear()


def both(xs: list[Bool], ys: list[Bool]) -> list[Bool]:
    return combined(lambda x: lambda y: x and y, xs, ys)


def either(xs: list[Bool], ys: list[Bool]) -> list[Bool]:
    return combined(lambda x: lambda y: x or y, xs, ys)


def differ(xs: list[Bool], ys: list[Bool]) -> list[Bool]:
    return combined(lambda x: lambda y: not y if x else y, xs, ys)


def and_word(xs: list[Bool], ys: list[Bool], minus_x: Bool, minus_y: Bool) -> Eq[
    number(both([True, *xs], [True, *ys]), minus_x and minus_y),
    word(number(both(xs, ys), minus_x and minus_y)),
]:
    return tagged(both(xs, ys), minus_x and minus_y)


def or_word(xs: list[Bool], ys: list[Bool], minus_x: Bool, minus_y: Bool) -> Eq[
    number(either([True, *xs], [True, *ys]), minus_x or minus_y),
    word(number(either(xs, ys), minus_x or minus_y)),
]:
    return tagged(either(xs, ys), minus_x or minus_y)


def xor_word(xs: list[Bool], ys: list[Bool], minus_x: Bool, minus_y: Bool) -> Eq[
    number(differ([True, *xs], [False, *ys]), not minus_y if minus_x else minus_y),
    word(number(differ(xs, ys), not minus_y if minus_x else minus_y)),
]:
    return tagged(differ(xs, ys), not minus_y if minus_x else minus_y)


# -- the remainder for a power of two ----------------------------------------------

def times(n: Nat, x: Int) -> Int:
    """x * 2**n."""
    match n:
        case 0:
            return x
        case _:
            return twice(times(n - 1, x))


def low_bits(low: list[Bool], high: list[Bool], sign: Bool) -> Eq[
    number(append(low, high), sign), number(low, False) + times(length(low), number(high, sign)),
]:
    match low:
        case []:
            return linear()
        case [_, *rest]:
            return linear(low_bits(rest, high, sign))


def below(low: list[Bool]) -> Eq[nonneg(0) <= number(low, False) and number(low, False) < times(length(low), nonneg(1)), True]:
    match low:
        case []:
            return Refl()
        case [bit, *rest]:
            match bit:
                case True:
                    return linear(below(rest))
                case False:
                    return linear(below(rest))


def ones(bits: list[Bool]) -> list[Bool]:
    match bits:
        case []:
            return []
        case [_, *rest]:
            return [True, *ones(rest)]


def zeros(bits: list[Bool]) -> list[Bool]:
    match bits:
        case []:
            return []
        case [_, *rest]:
            return [False, *zeros(rest)]


def cleared(high: list[Bool]) -> Eq[both(high, zeros(high)), zeros(high)]:
    match high:
        case []:
            return Refl()
        case [bit, *rest]:
            match bit:
                case True:
                    return cong(lambda more: [False, *more], cleared(rest))
                case False:
                    return cong(lambda more: [False, *more], cleared(rest))


def kept(low: list[Bool], high: list[Bool]) -> Eq[both(append(low, high), append(ones(low), zeros(high))), append(low, zeros(high))]:
    match low:
        case []:
            return cleared(high)
        case [bit, *rest]:
            match bit:
                case True:
                    return cong(lambda more: [True, *more], kept(rest, high))
                case False:
                    return cong(lambda more: [False, *more], kept(rest, high))


def nothing(bits: list[Bool]) -> Eq[number(zeros(bits), False), nonneg(0)]:
    match bits:
        case []:
            return Refl()
        case [_, *rest]:
            return linear(nothing(rest))


def none_times(n: Nat) -> Eq[times(n, nonneg(0)), nonneg(0)]:
    match n:
        case 0:
            return Refl()
        case _:
            return linear(none_times(n - 1))


def no_sign(sign: Bool) -> Eq[sign and False, False]:
    match sign:
        case True:
            return Refl()
        case False:
            return Refl()


def masked_word(low: list[Bool], high: list[Bool], sign: Bool) -> Eq[
    number(both([True, *append(low, high)], [True, *append(ones(low), zeros(high))]), sign and False),
    word(number(low, False)),
]:
    """The word of ``low + 2**k * high`` and the mask of k+1 ones."""
    rest: Eq[times(length(low), number(zeros(high), False)), nonneg(0)] = trans(
        cong(lambda x: times(length(low), x), nothing(high)), none_times(length(low)))
    alone: Eq[number(append(low, zeros(high)), False), number(low, False)] = linear(low_bits(low, zeros(high), False), rest)
    return rewrite(no_sign(sign), rewrite(kept(low, high), linear(alone)))


# -- shifts and quotients ----------------------------------------------------------

def powered(n: Nat, x: Int) -> Eq[times(n, x), x * times(n, nonneg(1))]:
    match n:
        case 0:
            return linear()
        case _:
            power: Int = times(n - 1, nonneg(1))
            return trans(
                cong(lambda y: twice(y), trans(powered(n - 1, x), int_mul_comm(x, power))),
                trans(sym(multiplies(power, x)), int_mul_comm(twice(power), x)))


def shift_or_not(x: Int, n: Nat, half: Nat) -> Eq[checked(twice(x) * times(n, nonneg(1)), 1, half), packed(times(n, x), half)]:
    return rewrite(powered(n, x), product_or_not(x, times(n, nonneg(1)), half))


def above(tag: Bool, low: list[Bool]) -> Bool:
    """The highest of the bits ``low`` and the tag below them."""
    match low:
        case []:
            return tag
        case [bit, *rest]:
            return above(bit, rest)


def dropped_word(tag: Bool, low: list[Bool], high: list[Bool]) -> Eq[dropped([tag, *append(low, high)], length(low)), [above(tag, low), *high]]:
    match low:
        case []:
            return Refl()
        case [bit, *rest]:
            return dropped_word(bit, rest, high)


def unchanged(high: list[Bool]) -> Eq[either(high, zeros(high)), high]:
    match high:
        case []:
            return Refl()
        case [bit, *rest]:
            match bit:
                case True:
                    return cong(lambda more: [True, *more], unchanged(rest))
                case False:
                    return cong(lambda more: [False, *more], unchanged(rest))


def with_tag(bit: Bool, high: list[Bool]) -> Eq[either([bit, *high], [True, *zeros(high)]), [True, *high]]:
    match bit:
        case True:
            return cong(lambda more: [True, *more], unchanged(high))
        case False:
            return cong(lambda more: [True, *more], unchanged(high))


def shifted_word(low: list[Bool], high: list[Bool], sign: Bool) -> Eq[
    number(either(dropped([True, *append(low, high)], length(low)), [True, *zeros(high)]), sign),
    word(number(high, sign)),
]:
    """The word of ``low + 2**k * high``, shifted by k places, with its tag."""
    bits: Eq[either(dropped([True, *append(low, high)], length(low)), [True, *zeros(high)]), [True, *high]] = trans(
        cong(lambda left: either(left, [True, *zeros(high)]), dropped_word(True, low, high)), with_tag(above(True, low), high))
    return trans(cong(lambda found: number(found, sign), bits), tagged(high, sign))


def small_quotient(n: Nat, divisor: Nat, half: Nat, some: Eq[0 < divisor, True], small: Eq[n < half, True]) -> Eq[n * 1 // divisor < half, True]:
    return linear(at_most_all(n, 1, divisor, linear(some), some), small)
