"""Exact constants (https://go.dev/ref/spec#Constants): bool, bytes for strings, int, Fraction and `Complex`."""
from __future__ import annotations

import math
import struct
from fractions import Fraction

from . import types as t


class Complex:
    __slots__ = ("real", "imaginary")

    def __init__(self, real, imaginary):
        self.real, self.imaginary = real, imaginary

    def __eq__(self, other):
        return isinstance(other, Complex) and (self.real, self.imaginary) == (other.real, other.imaginary)

    def __hash__(self):
        return hash((self.real, self.imaginary))

    def __repr__(self):
        return "(%s + %si)" % (self.real, self.imaginary)


class ConstantError(ValueError):
    pass


def number(text):
    """The value and the untyped type of a literal."""
    text = text.replace("_", "")
    if text[-1] == "i" and not text.lower().startswith("0x") or text[-1] == "i":
        body = text[:-1]
        value = int(body, 10) if body.isdigit() else number(body)[0]  # `010i` is decimal.
        return Complex(0, value), t.UNTYPED_COMPLEX
    low = text.lower()
    if low.startswith("0x"):
        if "p" in low or "." in low:
            mantissa, _, exponent = low[2:].partition("p")
            whole, _, part = mantissa.partition(".")
            value = Fraction(int((whole + part) or "0", 16), 16 ** len(part))
            return plain(value * Fraction(2) ** int(exponent or "0")), t.UNTYPED_FLOAT
        return int(low, 16), t.UNTYPED_INT
    if low.startswith("0b"):
        return int(low, 2), t.UNTYPED_INT
    if low.startswith("0o"):
        return int(low, 8), t.UNTYPED_INT
    if "." in low or "e" in low:
        mantissa, _, exponent = low.partition("e")
        whole, _, part = mantissa.partition(".")
        value = Fraction(int((whole + part) or "0"), 10 ** len(part))
        return plain(value * Fraction(10) ** int(exponent or "0")), t.UNTYPED_FLOAT
    if len(low) > 1 and low[0] == "0":
        return int(low, 8), t.UNTYPED_INT
    return int(low), t.UNTYPED_INT


def plain(value):
    """An integer for a fraction that is one."""
    return value.numerator if isinstance(value, Fraction) and value.denominator == 1 else value


def real(value):
    if isinstance(value, Complex):
        if value.imaginary:
            raise ConstantError("constant %r is not real" % (value,))
        return value.real
    return value


def rounded(value, size):
    """The nearest floating-point number of a size, or None if it is too large."""
    try:
        found = value / 1 if isinstance(value, int) else value.numerator / value.denominator
    except OverflowError:
        return None
    if size == 4:
        found = _single(value)
        if found is None:
            return None
    return None if math.isinf(found) else found


def _single(value):
    """Rounded once, from the exact value, to 24 bits."""
    value = Fraction(value)
    if not value:
        return 0.0
    sign, value = (-1, -value) if value < 0 else (1, value)
    exponent = value.numerator.bit_length() - value.denominator.bit_length()
    if Fraction(2) ** exponent > value:
        exponent -= 1
    unit = max(exponent, -126) - 23
    scaled = value / Fraction(2) ** unit
    whole = round(scaled)  # To even.
    found = math.ldexp(whole, unit)
    return None if found > 3.4028234663852886e38 else sign * found


def represent(value, type):
    """The constant as a value of a basic type (https://go.dev/ref/spec#Representability)."""
    under = type.underlying
    group = under.group
    if group == "bool" and isinstance(value, bool) or group == "string" and isinstance(value, bytes):
        return value
    if isinstance(value, (bool, bytes)) or group in ("bool", "string", "nil"):
        raise ConstantError("cannot use constant %s as %s value" % (show(value), t.describe(type)))
    if group in ("int", "uint", "pointer"):
        value = plain(real(value))
        if not isinstance(value, int):
            raise ConstantError("constant %s truncated to integer" % show(value))
        if not under.untyped:
            bits = under.size * 8
            low, high = (-(1 << bits - 1), 1 << bits - 1) if group == "int" else (0, 1 << bits)
            if not low <= value < high:
                raise ConstantError("constant %s overflows %s" % (show(value), t.describe(type)))
        return value
    if group == "float":
        value = real(value)
        if under.untyped:
            return value
        found = rounded(value, under.size)
        if found is None:
            raise ConstantError("constant %s overflows %s" % (show(value), t.describe(type)))
        return plain(Fraction(found))
    value = value if isinstance(value, Complex) else Complex(value, 0)
    if under.untyped:
        return value
    part = t.FLOAT32 if under.size == 8 else t.FLOAT64
    return Complex(represent(value.real, part), represent(value.imaginary, part))


def show(value):
    if isinstance(value, bytes):
        return t.quote(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Fraction):
        return repr(value.numerator / value.denominator) if abs(value) < 10 ** 300 else str(value)
    return str(value)


def _divide(a, b, integers):
    if not b:
        raise ConstantError("division by zero")
    if integers:
        found = abs(a) // abs(b)
        return found if (a < 0) == (b < 0) else -found
    return plain(Fraction(a) / b)


def binary(operator, a, b, integers):
    """`integers` says that `/` drops the remainder."""
    if isinstance(a, Complex) or isinstance(b, Complex):
        a, b = (v if isinstance(v, Complex) else Complex(v, 0) for v in (a, b))
        if operator in ("==", "!="):
            return (a == b) == (operator == "==")
        if operator in "+-":
            sign = 1 if operator == "+" else -1
            return Complex(a.real + sign * b.real, a.imaginary + sign * b.imaginary)
        if operator == "/":
            length = b.real * b.real + b.imaginary * b.imaginary
            if not length:
                raise ConstantError("division by zero")
            return Complex(plain(Fraction(a.real * b.real + a.imaginary * b.imaginary) / length),
                           plain(Fraction(a.imaginary * b.real - a.real * b.imaginary) / length))
        return Complex(a.real * b.real - a.imaginary * b.imaginary, a.real * b.imaginary + a.imaginary * b.real)
    if operator == "+":
        return a + b if isinstance(a, bytes) else plain(a + b)
    if operator == "-":
        return plain(a - b)
    if operator == "*":
        return plain(a * b)
    if operator == "/":
        return _divide(a, b, integers)
    if operator == "%":
        return a - b * _divide(a, b, True)
    if operator == "&":
        return a & b
    if operator == "|":
        return a | b
    if operator == "^":
        return a ^ b
    if operator == "&^":
        return a & ~b
    if operator == "&&":
        return a and b
    if operator == "||":
        return a or b
    return {"==": a == b, "!=": a != b}[operator] if operator in ("==", "!=") else {
        "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[operator]


def single_bits(value):
    return struct.unpack("<I", struct.pack("<f", rounded(value, 4)))[0]


def double_bits(value):
    return struct.unpack("<Q", struct.pack("<d", rounded(value, 8)))[0]
