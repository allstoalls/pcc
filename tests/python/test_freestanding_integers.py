"""Integers of any size against those of CPython."""
import ctypes
import itertools
import math
import operator
import random

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE


def bytes_of(value):
    """The fewest bytes that hold the value with its sign."""
    bits = value.bit_length() if value >= 0 else (-value - 1).bit_length()
    return value.to_bytes(0 if value == 0 else bits // 8 + 1, "little", signed=True)


def values(chance):
    edges = {sign * (1 << bits) + more for bits in (0, 7, 8, 15, 31, 32, 33, 63, 64, 95, 96, 128, 256)
             for sign in (1, -1) for more in (-1, 0, 1)}
    return sorted(edges) + [chance.choice((1, -1)) * chance.getrandbits(chance.randrange(1, 900)) for _ in range(40)]


def test_integers(tmp_path):
    loaded, chance = library("freestanding_integers", tmp_path), random.Random(11)

    def call(name, room, *arguments):
        function, out = word(loaded, "pcc_integer_" + name), ctypes.create_string_buffer(b"\xaa" * (room + 8), room + 8)
        size = function(out, room, *arguments)
        assert out.raw[room:] == b"\xaa" * 8, (name, arguments, "writes behind its room")
        return size if size < 0 else out.raw[:size]

    def span(value):
        data = bytes_of(value)
        return data, len(data)
    some = values(chance)
    compare = word(loaded, "pcc_integer_compare")
    for a, b in itertools.product(some, some):
        x, y = span(a), span(b)
        longer = max(x[1], y[1]) + 4
        assert call("add", longer, *x, *y) == bytes_of(a + b), (a, b)
        assert call("subtract", longer, *x, *y) == bytes_of(a - b), (a, b)
        for kind, function in enumerate((operator.and_, operator.or_, operator.xor)):
            assert call("bitwise", longer, *x, *y, kind) == bytes_of(function(a, b)), (a, b, kind)
        assert call("multiply", x[1] + y[1] + 8, *x, *y) == bytes_of(a * b), (a, b)
        assert compare(*x, *y) == (a > b) - (a < b), (a, b)
        room = 2 * x[1] + y[1] + 32
        if b == 0:
            assert call("divide", room, *x, *y, 0) == -1
            continue
        quotient = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
        assert call("divide", room, *x, *y, 0) == bytes_of(quotient), (a, b)
        assert call("divide", room, *x, *y, 1) == bytes_of(a - quotient * b), (a, b)
    for a in some:
        x = span(a)
        for count in (0, 1, 7, 8, 31, 32, 33, 64, 100, 901):
            assert call("shift", x[1] + count // 8 + 8, *x, count) == bytes_of(a << count), (a, count)
            assert call("shift", x[1] + 8, *x, -count) == bytes_of(a >> count), (a, count)
            low = a & (1 << count) - 1
            assert call("wrap", max(x[1], count // 8 + 1), *x, count, 0) == bytes_of(low), (a, count)
            if count:
                low -= (low >> count - 1) << count
            assert call("wrap", max(x[1], count // 8 + 1), *x, count, 1) == bytes_of(low), (a, count)
        for radix in (2, 3, 8, 10, 16, 36):
            text = digits_of(a, radix)
            assert call("to_text", (4 if radix >= 10 else 9) * x[1] + 48, *x, radix).decode() == text, (a, radix)
            plain = text.removeprefix("-").encode()
            assert call("from_text", len(plain) + 8, plain.upper(), len(plain), radix) == bytes_of(abs(a)), (a, radix)
    for text, radix in ((b"12", 2), (b"1-", 10), (b" 1", 10), (b"g", 16), (b"\xff", 36)):
        assert call("from_text", 16, text, len(text), radix) == -1
    assert call("wrap", 4, *span(-1), 64, 0) == -1


def test_hard_divisions(tmp_path):
    """Divisions where the first guess of a digit is too large, also by two."""
    divide = word(library("freestanding_integers", tmp_path), "pcc_integer_divide")
    limbs = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFFE, 0xFFFFFFFF)

    def number(parts):
        return sum(part << 32 * place for place, part in enumerate(parts))
    for top in itertools.product(limbs, repeat=4):
        a = number(top)
        x = bytes_of(a)
        for low in itertools.product(limbs, repeat=2):
            b = number(low)
            if b == 0:
                continue
            y = bytes_of(b)
            for kind, expected in enumerate(divmod(a, b)):
                out = ctypes.create_string_buffer(2 * len(x) + len(y) + 32)
                size = divide(out, len(out), x, len(x), y, len(y), kind)
                assert out.raw[:size] == bytes_of(expected), (hex(a), hex(b), kind)


def test_integers_and_floats(tmp_path):
    loaded, chance = library("freestanding_integers", tmp_path), random.Random(5)
    to_float = loaded.pcc_integer_to_float
    to_float.restype, to_float.argtypes = ctypes.c_double, (ctypes.c_char_p, ctypes.c_int64)
    from_float = loaded.pcc_integer_from_float
    from_float.restype, from_float.argtypes = ctypes.c_int64, (ctypes.c_char_p, ctypes.c_int64, ctypes.c_double)

    def back(value):
        out = ctypes.create_string_buffer(136)
        size = from_float(out, 136, value)
        return size if size < 0 else out.raw[:size]
    some = [(1 << bits) + more for bits in (52, 53, 54, 55, 62, 63, 64, 65, 72, 117, 1000, 1023) for more in range(-3, 4)]
    some += [value << shift | low for value in range((1 << 53) - 2, (1 << 53) + 3) for shift in (1, 2, 3, 9, 10, 11, 12, 64)
             for low in (0, 1, (1 << shift - 1) - 1, 1 << shift - 1, (1 << shift - 1) + 1)]
    some += [chance.getrandbits(chance.randrange(1, 1020)) for _ in range(500)] + values(chance)
    for value in itertools.chain(some, [-value for value in some]):
        assert to_float(bytes_of(value), len(bytes_of(value))) == float(value), value
        assert back(float(value)) == bytes_of(int(float(value))), value
    for value in (1 << 1024, (1 << 1024) - 1, 1 << 5000):
        assert to_float(bytes_of(value), len(bytes_of(value))) == math.inf
        assert to_float(bytes_of(-value), len(bytes_of(-value))) == -math.inf
    for value in (0.5, -1.5, 4503599627370495.5, 5e-324, math.nan, math.inf, -math.inf):
        assert back(value) == -1, value
    assert back(-0.0) == b""


def digits_of(value, radix):
    found, rest = "", abs(value)
    while rest:
        rest, digit = divmod(rest, radix)
        found = "0123456789abcdefghijklmnopqrstuvwxyz"[digit] + found
    return ("-" if value < 0 else "") + (found or "0")
