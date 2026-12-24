"""Scheme number syntax: radix and exactness prefixes, rationals, decimals, complex.

`parse_number(text)` returns None when the text is not a number (it is then a
symbol), or a Number. The value of a Number is

    an int              an exact integer
    ("/", n, d)         an exact ratio in lowest terms, d > 1
    a float             an inexact real
    ("rectangular", re, im), ("polar", magnitude, angle)   with the values above

Extensions beyond R6RS (`#` digits, `#7r` radix prefixes, radix points outside
radix 10, exponents on ratios) are accepted and reported as `extended`.
"""
from dataclasses import dataclass
from math import gcd, inf, nan

RADIX = {"b": 2, "o": 8, "d": 10, "x": 16}
EXPONENTS = "esfdl"
EXACT_BITS = 1 << 20  # A larger exact number is refused instead of built.


class NotRepresentable(ValueError):
    """Number syntax without a value, such as 1/0 or #e+inf.0."""


@dataclass(frozen=True)
class Number:
    value: object
    extended: bool = False


def ratio(numerator, denominator):
    if denominator < 0:
        numerator, denominator = -numerator, -denominator
    divisor = gcd(numerator, denominator)
    numerator, denominator = numerator // divisor, denominator // divisor
    return numerator if denominator == 1 else ("/", numerator, denominator)


def rounded(numerator, denominator, bits, exact):
    """A nonnegative ratio rounded to `bits` significant bits, ties to even.

    `bits` comes from the source text, so it is bounded by what can still
    change the result: a binary64 keeps 53 bits, and a ratio over a power of
    two has no more bits than its numerator.
    """
    if numerator == 0 or bits == 0:
        return 0, 1
    divisor = gcd(numerator, denominator)
    numerator, denominator = numerator // divisor, denominator // divisor
    if not exact:
        bits = min(bits, numerator.bit_length() + denominator.bit_length() + 55)
    elif denominator & denominator - 1 == 0:
        bits = min(bits, numerator.bit_length())
    elif bits > EXACT_BITS:
        return 0, 0  # Refused by the caller.
    shift = bits - (numerator.bit_length() - denominator.bit_length())
    while True:
        top = numerator << shift if shift > 0 else numerator
        bottom = denominator if shift > 0 else denominator << -shift
        quotient, rest = divmod(top, bottom)
        if quotient.bit_length() <= bits:
            break
        shift -= 1
    if 2 * rest > bottom or 2 * rest == bottom and quotient & 1:
        quotient += 1
    return (quotient, 1 << shift) if shift > 0 else (quotient << -shift, 1)


def inexact(negative, numerator, denominator, radix, exponent, bits):
    """The nearest binary64, for exponents of any size."""
    if numerator == 0:
        return -0.0 if negative else 0.0
    magnitude = exponent * radix.bit_length() + numerator.bit_length() - denominator.bit_length()
    if exponent and not -4000 < magnitude < 8000:
        value = 0.0 if exponent < 0 else inf
    else:
        if exponent >= 0:
            numerator *= radix ** exponent
        else:
            denominator *= radix ** -exponent
        if bits is not None:
            numerator, denominator = rounded(numerator, denominator, bits, False)
        try:
            value = numerator / denominator
        except OverflowError:
            value = inf
    return -value if negative else value


def as_float(value):
    if type(value) is float:
        return value
    numerator, denominator = value[1:] if type(value) is tuple else (value, 1)
    return inexact(numerator < 0, abs(numerator), denominator, 10, 0, None)


class _NumberParser:
    def __init__(self, text, radix):
        self.text, self.at = text.lower(), 0
        self.radix, self.exactness, self.extended = radix, None, False
        self.unrepresentable = False

    def peek(self):
        return self.text[self.at] if self.at < len(self.text) else ""

    def accept(self, choices):
        character = self.peek()
        if character and character in choices:
            self.at += 1
            return character
        return ""

    def prefixes(self):
        """`#e`, `#i`, `#b`, `#o`, `#d`, `#x` and `#<n>r`, at most one of each sort."""
        seen_radix = False
        while self.accept("#"):
            letter = self.peek()
            if letter and letter in "ei" and self.exactness is None:
                self.exactness = letter
                self.at += 1
            elif letter in RADIX and not seen_radix:
                self.radix, seen_radix = RADIX[letter], True
                self.at += 1
            elif "0" <= letter <= "9" and not seen_radix:
                start = self.at
                while "0" <= self.peek() <= "9":
                    self.at += 1
                radix = int(self.text[start:self.at])
                if not self.accept("r") or not 1 < radix < 37:
                    return False
                self.radix, seen_radix, self.extended = radix, True, True
            else:
                return False
        return True

    def digits(self):
        """(value, count, hashes) of digits followed by `#` place holders."""
        value, count = self.plain_digits()
        hashes = 0
        while count and self.accept("#"):
            value, hashes, self.extended = value * self.radix, hashes + 1, True
        return value, count, hashes

    def plain_digits(self):
        value = count = 0
        while True:
            character = self.peek()
            if "0" <= character <= "9":
                digit = ord(character) - 48
            elif "a" <= character <= "z":
                digit = ord(character) - 87
            else:
                break
            if digit >= self.radix:
                break
            value, count = value * self.radix + digit, count + 1
            self.at += 1
        return value, count

    def special(self, negative):
        """`inf.0` and `nan.0` after a sign."""
        name = self.text[self.at:self.at + 5]
        if name not in ("inf.0", "nan.0"):
            return None
        self.at += 5
        if self.exactness == "e":
            return self.no_value()
        return nan if name == "nan.0" else -inf if negative else inf

    def real(self):
        """(signed, value) with value None after a bare sign, or None."""
        sign = self.accept("+-")
        negative = sign == "-"
        if sign:
            value = self.special(negative)
            if value is not None:
                return True, value
            if self.peek() == "i":
                return True, None
        numerator, count, hashes = self.digits()
        # `forced` makes the result inexact without a prefix. 1#/0 has no
        # value, but 1/0# and 1/0e1 divide inexact numbers.
        denominator, forced, divides = 1, hashes > 0, self.exactness == "i"
        width_follows = not hashes
        if count and self.accept("/"):
            denominator, below, marks = self.digits()
            if not below:
                return None
            forced, divides, width_follows = forced or marks > 0, divides or marks > 0, False
            if self.at_exponent():
                self.extended = divides = True
        elif self.accept("."):
            if hashes or count and self.peek() == "#":
                fraction = places = 0
                width_follows = False
                while self.accept("#"):
                    places, self.extended = places + 1, True
            else:
                fraction, digits, marks = self.digits()
                places, width_follows = digits + marks, not marks
                if not count and not places:
                    return None
            numerator = numerator * self.radix ** places + fraction
            denominator, forced, count = self.radix ** places, True, 1
            self.extended = self.extended or self.radix != 10
        if not count:
            return None
        exponent, bits = 0, None
        if self.at_exponent():
            self.at += 1
            minus = self.accept("+-") == "-"
            exponent, length = self.plain_digits()  # In the radix of the number.
            if not length:
                return None
            exponent, forced, width_follows = -exponent if minus else exponent, True, True
            self.extended = self.extended or self.radix != 10
        if width_follows and self.accept("|"):
            start = self.at
            while "0" <= self.peek() <= "9":
                self.at += 1
            if start == self.at:
                return None
            forced, bits = True, int(self.text[start:self.at])
        if denominator == 0 and not divides:
            return bool(sign), self.no_value()
        return bool(sign), self.finish(negative, numerator, denominator, exponent, forced, bits)

    def at_exponent(self):
        return self.peek() != "" and self.peek() in EXPONENTS

    def no_value(self):
        """The syntax is a number's; the whole text decides whether that matters."""
        self.unrepresentable = True
        return 0

    def finish(self, negative, numerator, denominator, exponent, forced, bits):
        exact = self.exactness == "e" or self.exactness is None and not forced
        if denominator == 0:
            if exact:
                return self.no_value()
            return nan if numerator == 0 else -inf if negative else inf
        if not exact:
            return inexact(negative, numerator, denominator, self.radix, exponent, bits)
        if not -EXACT_BITS < exponent < EXACT_BITS:
            return self.no_value()
        if exponent >= 0:
            numerator *= self.radix ** exponent
        else:
            denominator *= self.radix ** -exponent
        if bits is not None:
            numerator, denominator = rounded(numerator, denominator, bits, True)
            if denominator == 0:
                return self.no_value()
        return ratio(-numerator if negative else numerator, denominator)

    def end(self):
        return self.at == len(self.text)

    def number(self):
        if not self.prefixes():
            return None
        first = self.real()
        if first is None:
            return None
        signed, value = first
        if self.accept("i"):
            return self.rectangular(0, value) if signed and self.end() else None
        if value is None:
            return None
        if self.end():
            return value
        if self.accept("@"):
            second = self.real()
            if second is None or second[1] is None or not self.end():
                return None
            return self.polar(value, second[1])
        if self.peek() in "+-":
            second = self.real()
            if second is None or not self.accept("i") or not self.end():
                return None
            return self.rectangular(value, second[1])
        return None

    def rectangular(self, real, imaginary):
        if imaginary is None:  # A bare sign before `i` means one.
            imaginary = -1 if "-" == self.text[len(self.text) - 2] else 1
            if self.exactness == "i":
                imaginary = float(imaginary)
        if type(imaginary) is int and imaginary == 0:
            return real
        if type(real) is float or type(imaginary) is float:  # One inexact part makes both inexact.
            real, imaginary = as_float(real), as_float(imaginary)
        return "rectangular", real, imaginary

    def polar(self, magnitude, angle):
        if type(magnitude) is int and magnitude == 0:
            return 0
        if type(angle) is int and angle == 0:
            return magnitude
        if self.exactness == "e":
            return self.no_value()
        return "polar", as_float(magnitude), as_float(angle)


def parse_number(text, radix=10):
    """The Number that `text` denotes, or None; `radix` holds without a prefix."""
    parser = _NumberParser(text, radix)
    value = parser.number()
    if value is not None and parser.unrepresentable:
        raise NotRepresentable
    return None if value is None else Number(value, parser.extended)
