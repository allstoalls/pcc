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


CASES = {
    "core.number.binary-text": (binary, 6128),
    "core.number.octal-text": (octal, 6320),
    "core.number.hexadecimal-text": (hexadecimal, 7512),
    "core.number.radix-round-trip": (round_trip, 767904),
}
