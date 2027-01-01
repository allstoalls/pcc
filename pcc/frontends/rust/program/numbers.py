"""Floating-point numbers as bits, computed exactly and rounded once (IEEE 754)."""
from __future__ import annotations

from fractions import Fraction
from math import isqrt

_FORMATS = {16: (5, 10), 32: (8, 23), 64: (11, 52), 128: (15, 112)}
NAN, INFINITE = "nan", "inf"


def parts(bits, width):
    """The sign and the magnitude: a fraction, INFINITE or NAN."""
    exponent_bits, fraction_bits = _FORMATS[width]
    sign = bits >> width - 1
    exponent = bits >> fraction_bits & (1 << exponent_bits) - 1
    fraction = bits & (1 << fraction_bits) - 1
    if exponent == (1 << exponent_bits) - 1:
        return sign, NAN if fraction else INFINITE
    bias = (1 << exponent_bits - 1) - 1
    if exponent:
        fraction |= 1 << fraction_bits
    else:
        exponent = 1
    scale = exponent - bias - fraction_bits
    return sign, Fraction(fraction << scale) if scale >= 0 else Fraction(fraction, 1 << -scale)


def _round(number):
    """To the nearest integer, and to the even one of two."""
    whole = number.numerator // number.denominator
    rest = number - whole
    if rest > Fraction(1, 2) or rest == Fraction(1, 2) and whole & 1:
        whole += 1
    return whole


def bits_of(sign, magnitude, width):
    """The nearest number of the format."""
    exponent_bits, fraction_bits = _FORMATS[width]
    top = (1 << exponent_bits) - 1
    if magnitude == NAN:
        return (top << 1 | 1) << fraction_bits - 1
    sign = sign << width - 1
    if magnitude == INFINITE:
        return sign | top << fraction_bits
    if not magnitude:
        return sign
    bias = (1 << exponent_bits - 1) - 1
    exponent = magnitude.numerator.bit_length() - magnitude.denominator.bit_length()
    if magnitude < Fraction(2) ** exponent:
        exponent -= 1
    exponent = max(exponent, 1 - bias)
    fraction = _round(magnitude * Fraction(2) ** (fraction_bits - exponent))
    if fraction >> fraction_bits + 1:
        fraction >>= 1
        exponent += 1
    if exponent > bias:
        return sign | top << fraction_bits
    if not fraction >> fraction_bits:
        return sign | fraction
    return sign | exponent + bias << fraction_bits | fraction & (1 << fraction_bits) - 1


def float_bits(number, width):
    """The bits of a literal."""
    text = str(number).replace("_", "")
    sign = text.startswith("-")
    return bits_of(int(sign), Fraction(text.lstrip("-")), width)


def _signed(sign, magnitude):
    return -magnitude if sign else magnitude


def _back(number, width, zero=0):
    return bits_of(int(number < 0) if number else zero, abs(number), width)


def compute(operator, a, b, width):
    """`a operator b` for + - * / and %."""
    (s, x), (t, y) = parts(a, width), parts(b, width)
    if NAN in (x, y):
        return bits_of(0, NAN, width)
    if operator == "-":
        operator, t = "+", 1 - t
    if operator == "+":
        if x == INFINITE or y == INFINITE:
            if x == y and s != t:
                return bits_of(0, NAN, width)
            return bits_of(s if x == INFINITE else t, INFINITE, width)
        return _back(_signed(s, x) + _signed(t, y), width, s & t)
    sign = s ^ t
    if operator == "*":
        if INFINITE in (x, y):
            return bits_of(sign, NAN if not x or not y else INFINITE, width)
        return bits_of(sign, x * y, width)
    if operator == "/":
        if x == INFINITE or not y:
            return bits_of(sign, NAN if y == INFINITE or x != INFINITE and not x else INFINITE, width)
        return bits_of(sign, Fraction(0) if y == INFINITE else x / y, width)
    if x == INFINITE or y != INFINITE and not y:
        return bits_of(0, NAN, width)
    if y == INFINITE:
        return a
    return bits_of(s, x - y * (x // y), width)


def compare(a, b, width):
    """-1, 0 or 1, and None if one is not a number."""
    (s, x), (t, y) = parts(a, width), parts(b, width)
    if NAN in (x, y):
        return None
    big = Fraction(2) ** 20000
    x, y = (_signed(sign, big if m == INFINITE else m) for sign, m in ((s, x), (t, y)))
    return (x > y) - (x < y)


def converted(bits, width, target):
    sign, magnitude = parts(bits, width)
    return bits_of(sign, magnitude, target)


def from_integer(number, width):
    return bits_of(int(number < 0), Fraction(abs(number)), width)


def to_integer(bits, width, low, high):
    """`as` to an integer: without the fraction, and the nearest valid number."""
    sign, magnitude = parts(bits, width)
    if magnitude == NAN:
        return 0
    if magnitude == INFINITE:
        return low if sign else high
    return max(low, min(high, _signed(sign, magnitude.numerator // magnitude.denominator)))


def rounded(bits, width, how):
    """`floor`, `ceil`, `trunc`, `round` (half away from zero) and `round_ties_even`."""
    sign, magnitude = parts(bits, width)
    if magnitude in (NAN, INFINITE):
        return bits
    whole, half = magnitude.numerator // magnitude.denominator, Fraction(1, 2)
    rest = magnitude - whole
    if how == "floor":
        whole += bool(rest) and sign
    elif how == "ceil":
        whole += bool(rest) and not sign
    elif how == "round":
        whole += rest >= half
    elif how == "round_ties_even":
        whole = _round(magnitude)
    return bits_of(sign, Fraction(whole), width)


def square_root(bits, width):
    sign, magnitude = parts(bits, width)
    if magnitude == NAN or magnitude == INFINITE and not sign or magnitude != INFINITE and not magnitude:
        return bits
    if sign:
        return bits_of(0, NAN, width)
    shift = 2 * (_FORMATS[width][1] + 4)
    while magnitude * (1 << shift) < 1 << 2 * (_FORMATS[width][1] + 4):
        shift += 2 * width
    scaled = magnitude * (1 << shift)
    whole = scaled.numerator // scaled.denominator
    root = isqrt(whole)
    exact = root * root == scaled
    return bits_of(0, Fraction(2 * root + (not exact), 1 << shift // 2 + 1), width)


def multiply_add(a, b, c, width):
    (s, x), (t, y), (u, z) = (parts(n, width) for n in (a, b, c))
    if NAN in (x, y, z) or INFINITE in (x, y, z):
        return compute("+", compute("*", a, b, width), c, width)
    sign = s ^ t
    return _back(_signed(sign, x * y) + _signed(u, z), width, sign & u)
