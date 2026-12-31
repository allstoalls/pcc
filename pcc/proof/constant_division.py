"""A division by a constant is a multiplication by its reciprocal, rounded up.

``power`` is 2 ** 64 times 2 ** shift, and ``factor`` times the divisor is a
little more than it: ``excess`` more. ``by_product``: the product of a dividend
and the factor, without its lowest bits, is the quotient as long as dividend
times excess is less than the power. That is the question that ``multiplier``
of pcc/backend/x86_64_constant_division.py asks for the largest dividend, and
``serves`` and ``wide_enough`` say that it finds an answer, one that fits.

The machine gives the high word of a product, and a shift drops the rest
(``high_then_shift``). A factor of 65 bits is a word and 2 ** 64: ``wide_factor``.
A negative dividend is the number -n - 1 for a natural n, whose shift is
-(n // power) - 1; one more is the quotient rounded towards zero
(``negative_product``).

``floors``: Python's quotient of -n - 1 is -(n // c) - 1, and what it leaves is
in the range of the divisor, so the codegen divides one of a and ~a.
"""
from __future__ import annotations

from pcc.proof.arithmetic import add_mul, mul_add, mul_assoc, mul_comm, mul_mono, monus_back
from pcc.proof.collector_refinement import look
from pcc.proof.division import division, mod_less
from pcc.proof.integer import int_ext, mul_balance
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Eq, Inl, Inr, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Nat, linear, negsuc, nonneg


def less_of_products(c: Nat, x: Nat, y: Nat, less: Eq[c * x < c * y, True]) -> Eq[x < y, True]:
    match look(x < y):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(linear(less, mul_mono(c, c, y, x, linear(), linear(no))))


def spread(n: Nat, c: Nat, factor: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True], reciprocal: Eq[c * factor, power + excess]) -> Eq[
    n * factor, power * (n // c) + (n // c * excess + n % c * factor)
]:
    """The product is the quotient times the power and a part that is left."""
    q = n // c
    r = n % c
    parts: Eq[n * factor, (c * q + r) * factor] = cong(lambda k: k * factor, division(n, c, positive))
    whole: Eq[c * q * factor, q * (c * factor)] = trans(cong(lambda k: k * factor, mul_comm(c, q)), mul_assoc(q, c, factor))
    turned: Eq[q * (c * factor), q * (power + excess)] = cong(lambda k: q * k, reciprocal)
    return linear(parts, add_mul(c * q, r, factor), whole, turned, mul_add(q, power, excess), mul_comm(q, power))


def left_over(n: Nat, c: Nat, factor: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True], reciprocal: Eq[c * factor, power + excess],
              near: Eq[n * excess < power, True]) -> Eq[n // c * excess + n % c * factor < power, True]:
    """That part is no whole power."""
    q = n // c
    r = n % c
    times: Eq[c * (q * excess + r * factor), c * (q * excess) + c * (r * factor)] = mul_add(c, q * excess, r * factor)
    first: Eq[c * (q * excess), c * q * excess] = sym(mul_assoc(c, q, excess))
    second: Eq[c * (r * factor), r * (c * factor)] = trans(sym(mul_assoc(c, r, factor)), trans(
        cong(lambda k: k * factor, mul_comm(c, r)), mul_assoc(r, c, factor)))
    turned: Eq[r * (c * factor), r * (power + excess)] = cong(lambda k: r * k, reciprocal)
    again: Eq[n * excess, (c * q + r) * excess] = cong(lambda k: k * excess, division(n, c, positive))
    room: Eq[(r + 1) * power <= c * power, True] = mul_mono(r + 1, c, power, power, linear(mod_less(n, c, positive)), linear())
    return less_of_products(c, q * excess + r * factor, power, linear(
        times, first, second, turned, mul_add(r, power, excess), again, add_mul(c * q, r, excess), near, room, add_mul(r, 1, power)))


def by_product(n: Nat, c: Nat, factor: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True], reciprocal: Eq[c * factor, power + excess],
               near: Eq[n * excess < power, True]) -> Eq[n * factor // power, n // c]:
    return division_unique(
        n * factor, power, n // c, n // c * excess + n % c * factor, spread(n, c, factor, power, excess, positive, reciprocal),
        left_over(n, c, factor, power, excess, positive, reciprocal, near), linear(near)).left


# -- the high word, and what is behind it ----------------------------------------------

def high_then_shift(x: Nat, word: Nat, step: Nat, power: Nat, some: Eq[0 < word, True], more: Eq[0 < step, True], both: Eq[word * step, power],
                    all: Eq[0 < power, True]) -> Eq[x // word // step, x // power]:
    q = x // word // step
    r = x // word % step
    rest = x % word
    outer: Eq[word * (x // word), word * (step * q + r)] = cong(lambda k: word * k, division(x // word, step, more))
    whole: Eq[x, power * q + (word * r + rest)] = linear(
        division(x, word, some), outer, mul_add(word, step * q, r), mul_assoc(word, step, q), cong(lambda k: k * q, both))
    room: Eq[word * (r + 1) <= word * step, True] = mul_mono(word, word, r + 1, step, linear(), linear(mod_less(x // word, step, more)))
    small: Eq[word * r + rest < power, True] = linear(room, mul_add(word, r, 1), mod_less(x, word, some), both)
    return sym(division_unique(x, power, q, word * r + rest, whole, small, all).left)


def unsigned(n: Nat, c: Nat, factor: Nat, word: Nat, step: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True], some: Eq[0 < word, True],
             more: Eq[0 < step, True], both: Eq[word * step, power], reciprocal: Eq[c * factor, power + excess], near: Eq[n * excess < power, True]) -> Eq[
    n * factor // word // step, n // c
]:
    return trans(high_then_shift(n * factor, word, step, power, some, more, both, linear(near)),
                 by_product(n, c, factor, power, excess, positive, reciprocal, near))


def at_most_all(n: Nat, low: Nat, word: Nat, small: Eq[low <= word, True], some: Eq[0 < word, True]) -> Eq[n * low // word <= n, True]:
    """The high word of a product with a word is not more than the other operand."""
    high = n * low // word
    room: Eq[n * low <= n * word, True] = mul_mono(n, n, low, word, linear(), small)
    match look(high <= n):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(linear(
                room, division(n * low, word, some), mul_mono(word, word, n + 1, high, linear(), linear(no)), mul_add(word, n, 1), mul_comm(n, word), some))


def halves(n: Nat, high: Nat, less: Eq[high <= n, True]) -> Eq[(n + high) // 2, monus(n, high) // 2 + high]:
    """The half of a sum that a register may not hold."""
    gap = monus(n, high)
    return division_unique(n + high, 2, gap // 2 + high, gap % 2, linear(monus_back(n, high, less), division(gap, 2, linear())),
                           mod_less(gap, 2, linear()), linear()).left


def wide_factor(n: Nat, c: Nat, low: Nat, word: Nat, step: Nat, twice: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True],
                some: Eq[0 < word, True], more: Eq[0 < step, True], double: Eq[2 * step, twice], small: Eq[low <= word, True],
                both: Eq[word * twice, power], reciprocal: Eq[c * (word + low), power + excess], near: Eq[n * excess < power, True]) -> Eq[(monus(n, n * low // word) // 2 + n * low // word) // step, n // c]:
    """The factor has one more bit than a register, which holds ``low`` of it."""
    high = n * low // word
    above: Eq[n * (word + low) // word, n + high] = division_unique(
        n * (word + low), word, n + high, n * low % word,
        linear(mul_add(n, word, low), mul_comm(n, word), division(n * low, word, some), mul_add(word, n, high)),
        mod_less(n * low, word, some), some).left
    half: Eq[(n + high) // 2 // step, (monus(n, high) // 2 + high) // step] = cong(
        lambda k: k // step, halves(n, high, at_most_all(n, low, word, small, some)))
    many: Eq[0 < twice, True] = linear(more, double)
    once: Eq[(n + high) // 2 // step, (n + high) // twice] = high_then_shift(n + high, 2, step, twice, linear(), more, double, many)
    whole: Eq[n * (word + low) // word // twice, n // c] = unsigned(
        n, c, word + low, word, twice, power, excess, positive, some, many, both, reciprocal, near)
    first: Eq[n * (word + low) // word // twice, (n + high) // twice] = cong(lambda k: k // twice, above)
    return trans(sym(half), trans(once, trans(sym(first), whole)))


# -- a negative dividend -----------------------------------------------------------------

def some_left(n: Nat, c: Nat, factor: Nat, excess: Nat, positive: Eq[0 < c, True], real: Eq[0 < excess, True], some: Eq[0 < factor, True],
              below: Eq[0 < n, True]) -> Eq[1 <= n // c * excess + n % c * factor, True]:
    q = n // c
    r = n % c
    match look(1 <= q):
        case Inl(yes):
            return linear(mul_mono(1, q, 1, excess, yes, linear(real)))
        case Inr(no):
            none: Eq[q, 0] = linear(no)
            zero: Eq[c * q, c * 0] = cong(lambda k: c * k, none)
            return linear(mul_mono(1, r, 1, factor, linear(division(n, c, positive), zero, below), linear(some)))


def negative_product(n: Nat, c: Nat, factor: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True], reciprocal: Eq[c * factor, power + excess],
                     near: Eq[n * excess < power, True], real: Eq[0 < excess, True], some: Eq[0 < factor, True], below: Eq[0 < n, True]) -> Eq[
    monus(n * factor, 1) // power, n // c
]:
    """The complement of -n times the factor, shifted, is one less than the size of the quotient's."""
    q = n // c
    r = n % c
    left = q * excess + r * factor
    ones: Eq[1 <= left, True] = some_left(n, c, factor, excess, positive, real, some, below)
    back: Eq[left, monus(left, 1) + 1] = monus_back(left, 1, ones)
    whole: Eq[n * factor, power * q + left] = spread(n, c, factor, power, excess, positive, reciprocal)
    product: Eq[n * factor, monus(n * factor, 1) + 1] = monus_back(n * factor, 1, linear(whole, ones))
    return division_unique(
        monus(n * factor, 1), power, q, monus(left, 1), linear(whole, back, product),
        linear(back, left_over(n, c, factor, power, excess, positive, reciprocal, near)), linear(near)).left


# -- the search for the factor ------------------------------------------------------------

def serves(c: Nat, half: Nat, step: Nat, excess: Nat, less: Eq[c < 2 * step, True], near: Eq[excess <= c, True], some: Eq[0 < half, True]) -> Eq[
    half * excess < half * (2 * step), True
]:
    """With a step above half the divisor each dividend up to ``half`` words' half is served."""
    return linear(mul_mono(half, half, excess, c, linear(), near), mul_mono(half, half, c + 1, 2 * step, linear(), linear(less)), mul_add(half, c, 1), some)


def rounded_up(c: Nat, power: Nat, positive: Eq[0 < c, True]) -> Eq[c * (power // c + 1), power + monus(c, power % c)]:
    """How far the factor is off: at least 1 and at most the divisor."""
    return linear(mul_add(c, power // c, 1), division(power, c, positive), monus_back(c, power % c, linear(mod_less(power, c, positive))))


def wide_enough(c: Nat, word: Nat, step: Nat, positive: Eq[0 < c, True], less: Eq[step < c, True], small: Eq[c < word, True]) -> Eq[
    word * step // c + 1 < word, True
]:
    """The factor for a step below the divisor is a word."""
    q = word * step // c
    match look(q + 1 < word):
        case Inl(yes):
            return yes
        case Inr(no):
            room: Eq[c * word <= c * (q + 1), True] = mul_mono(c, c, word, q + 1, linear(), linear(no))
            above: Eq[word * (step + 1) <= word * c, True] = mul_mono(word, word, step + 1, c, linear(), linear(less))
            return absurd(linear(room, above, mul_add(word, step, 1), mul_add(c, q, 1), division(word * step, c, positive), mul_comm(c, word), small))


# -- Python's quotient of a negative number -------------------------------------------------

def floors(k: Nat, c: Nat, positive: Eq[0 < c, True]) -> Eq[negsuc(k), nonneg(c) * negsuc(k // c) + nonneg(monus(c, k % c + 1))]:
    """The complement of the quotient of the complement is the quotient rounded down."""
    q = k // c
    left = nonneg(c) * negsuc(q)
    rest = nonneg(monus(c, k % c + 1))
    return int_ext(negsuc(k), left + rest, linear(
        mul_balance(nonneg(c), negsuc(q)), division(k, c, positive), monus_back(c, k % c + 1, linear(mod_less(k, c, positive))),
        mul_add(c, q, 1)))


def in_range(k: Nat, c: Nat, positive: Eq[0 < c, True]) -> Eq[monus(c, k % c + 1) < c, True]:
    return linear(monus_back(c, k % c + 1, linear(mod_less(k, c, positive))))
