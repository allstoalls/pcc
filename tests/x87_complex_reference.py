"""Exactly rounded complex hyperbolic functions in the x87 format.

Everything is an integer or a Fraction. The transcendental parts carry 400
bits more than the cancellation in them can take away.
"""
from fractions import Fraction

_BITS = 400


def _arctan_inverse(n, one):
    total = term = one // n
    odd, sign = 3, -1
    while term:
        term //= n * n
        total += sign * (term // odd)
        odd, sign = odd + 2, -sign
    return total


def pi_fixed(bits):
    """pi * 2**bits, rounded down, by Machin's formula."""
    one = 1 << (bits + 64)
    return 4 * (4 * _arctan_inverse(5, one) - _arctan_inverse(239, one)) >> 64


def _ln2_fixed(bits):
    total, odd, term = 0, 1, (1 << (bits + 64)) // 3
    while term:
        total += term // odd
        term //= 9
        odd += 2
    return 2 * total >> 64


def _taylor(x, bits, sign):
    """(even, odd) terms of exp(x), or of cos(x) and sin(x) for sign -1."""
    even = odd = 0
    term, n = 1 << bits, 0
    while term not in (0, -1):
        part = -term if sign < 0 and n % 4 > 1 else term
        if n % 2:
            odd += part
        else:
            even += part
        n += 1
        term = (term * x >> bits) // n
    return even, odd


def _magnitude(x):
    return abs(x.numerator).bit_length() - x.denominator.bit_length()


_PI = {}


def _sincos(x):
    if _magnitude(x) < -100:
        return x * (1 - x * x / 6), 1 - x * x / 2
    bits = _BITS + 220 + abs(_magnitude(x))
    bits += -bits % 1024
    pi = _PI.setdefault(bits, None) or pi_fixed(bits)
    _PI[bits] = pi
    fixed = (x.numerator << bits) // x.denominator
    quadrant = (4 * fixed + pi) // (2 * pi)
    narrow = _BITS + 200
    cosine, sine = _taylor(fixed - quadrant * pi // 2 >> (bits - narrow), narrow, -1)
    sine, cosine = Fraction(sine, 1 << narrow), Fraction(cosine, 1 << narrow)
    return ((sine, cosine), (cosine, -sine), (-sine, -cosine), (-cosine, sine))[quadrant % 4]


def _sinhcosh(x):
    if _magnitude(x) < -100:
        return x * (1 + x * x / 6), 1 + x * x / 2
    size = min(abs(x), Fraction(70000))  # past every x87 result
    bits = _BITS + 200
    ln2 = _ln2_fixed(bits)
    fixed = (size.numerator << bits) // size.denominator
    n = fixed // ln2
    even, odd = _taylor(fixed - n * ln2, bits, 1)
    power = Fraction(even + odd, 1 << bits) * 2 ** n
    sinh = (power - 1 / power) / 2
    return (sinh if x > 0 else -sinh), (power + 1 / power) / 2


def _hyperbolic(x, y, function):
    (sinh, cosh), (sine, cosine) = _sinhcosh(x), _sincos(y)
    if function == "sinh":
        return sinh * cosine, cosh * sine
    if function == "cosh":
        return cosh * cosine, sinh * sine
    size = sinh * sinh + cosine * cosine
    return sinh * cosh / size, sine * cosine / size


def complex_function(name, x, y):
    """name(x + iy) as two Fractions."""
    if name in ("csinhl", "ccoshl", "ctanhl"):
        return _hyperbolic(x, y, name[1:-1])
    if name == "ccosl":
        return _hyperbolic(-y, x, "cosh")
    imaginary, real = _hyperbolic(y, x, {"csinl": "sinh", "ctanl": "tanh"}[name])
    return real, imaginary


def value(significand, tag):
    size = Fraction(significand) * Fraction(2) ** (max(tag & 32767, 1) - 16446)
    return -size if tag & 32768 else size


def rounded(exact):
    """The significand and the sign and exponent of the nearest x87 value."""
    sign, exact = (32768 if exact < 0 else 0), abs(exact)
    exponent = _magnitude(exact)
    exponent -= Fraction(2) ** exponent > exact
    exponent = max(exponent, -16382)
    units = exact / Fraction(2) ** (exponent - 63)
    significand = round(units)  # half to even
    if significand == 1 << 64:
        significand, exponent = 1 << 63, exponent + 1
    if exponent > 16383:
        return 1 << 63, 32767 | sign
    return significand, (exponent + 16383 if significand >> 63 else 0) | sign
