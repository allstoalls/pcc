"""Consume the signs and digits of integer text, independently of its length."""


def binary(count: int) -> int:
    total = 0
    for i in range(count):
        text = bin(i * 257 - 4096)
        total += ord(text[0]) + ord(text[-1])
    return total


def octal(count: int) -> int:
    total = 0
    for i in range(count):
        text = oct(i * 257 - 4096)
        total += ord(text[0]) + ord(text[-1])
    return total


def hexadecimal(count: int) -> int:
    total = 0
    for i in range(count):
        text = hex(i * 257 - 4096)
        total += ord(text[0]) + ord(text[-1])
    return total


def round_trip(count: int) -> int:
    total = 0
    for i in range(count):
        value = i * 257 - 4096
        total += int(bin(value), 0) + int(oct(value), 0) + int(hex(value), 0)
    return total


def decimal(count: int) -> int:
    texts = ("123", "-7", "+1001", "42")
    total = 0
    for i in range(count):
        total += int(texts[i & 3])
    return total


def infer_base(count: int) -> int:
    texts = ("0xff", "-0O77", "+0B101", "1234")
    total = 0
    for i in range(count):
        total += int(texts[i & 3], 0)
    return total


def base36(count: int) -> int:
    texts = ("Z", "10", "-a", "+zz")
    total = 0
    for i in range(count):
        total += int(texts[i & 3], 36)
    return total


def separators(count: int) -> int:
    texts = ("12_345", "  +9  ", "1_0", "-1_1")
    total = 0
    for i in range(count):
        total += int(texts[i & 3])
    return total


def unicode_digits(count: int) -> int:
    texts = ("１２３", "٧", "५", "-４")
    total = 0
    for i in range(count):
        total += int(texts[i & 3])
    return total


def large(count: int) -> int:
    texts = ("340282366920938463463374607431768211457", "-18446744073709551617")
    total = 0
    for i in range(count):
        total += int(texts[i & 1]) & 255
    return total


CASES = {
    "core.number.binary-text": (binary, 6128),
    "core.number.octal-text": (octal, 6320),
    "core.number.hexadecimal-text": (hexadecimal, 7512),
    "core.number.radix-round-trip": (round_trip, 767904),
    "core.number.parse-decimal": (decimal, 18544),
    "core.number.parse-prefix": (infer_base, 22896),
    "core.number.parse-base36": (base36, 21696),
    "core.number.parse-separators": (separators, 197648),
    "core.number.parse-unicode": (unicode_digits, 2096),
    "core.number.parse-big": (large, 8192),
}
