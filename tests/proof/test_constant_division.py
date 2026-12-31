"""Division by a constant: the theorems, and the emitted instructions on the numbers of a machine word."""

from __future__ import annotations

import random

import pytest

from pcc.backend.x86_64_constant_division import multiplier, quotient_lines, remainder_lines
from pcc.proof.session import Session

CLAIMS = '''
from pcc.proof.constant_division import (
    by_product, floors, in_range, negative_product, rounded_up, serves, unsigned, wide_enough, wide_factor)
from pcc.proof.prelude import Eq, monus
from pcc.proof.runtime import Nat, negsuc, nonneg


def a_product_is_the_quotient(
    n: Nat, c: Nat, factor: Nat, word: Nat, step: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True], some: Eq[0 < word, True],
    more: Eq[0 < step, True], both: Eq[word * step, power], reciprocal: Eq[c * factor, power + excess], near: Eq[n * excess < power, True],
) -> Eq[n * factor // word // step, n // c]:
    return unsigned(n, c, factor, word, step, power, excess, positive, some, more, both, reciprocal, near)


def a_factor_of_one_more_bit(
    n: Nat, c: Nat, low: Nat, word: Nat, step: Nat, twice: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True], some: Eq[0 < word, True],
    more: Eq[0 < step, True], double: Eq[2 * step, twice], small: Eq[low <= word, True], both: Eq[word * twice, power],
    reciprocal: Eq[c * (word + low), power + excess], near: Eq[n * excess < power, True],
) -> Eq[(monus(n, n * low // word) // 2 + n * low // word) // step, n // c]:
    return wide_factor(n, c, low, word, step, twice, power, excess, positive, some, more, double, small, both, reciprocal, near)


def a_negative_dividend(
    n: Nat, c: Nat, factor: Nat, power: Nat, excess: Nat, positive: Eq[0 < c, True], reciprocal: Eq[c * factor, power + excess],
    near: Eq[n * excess < power, True], real: Eq[0 < excess, True], some: Eq[0 < factor, True], below: Eq[0 < n, True],
) -> Eq[monus(n * factor, 1) // power, n // c]:
    return negative_product(n, c, factor, power, excess, positive, reciprocal, near, real, some, below)


def there_is_a_factor(c: Nat, half: Nat, step: Nat, excess: Nat, less: Eq[c < 2 * step, True], near: Eq[excess <= c, True],
                      some: Eq[0 < half, True]) -> Eq[half * excess < half * (2 * step), True]:
    return serves(c, half, step, excess, less, near, some)


def its_excess(c: Nat, power: Nat, positive: Eq[0 < c, True]) -> Eq[c * (power // c + 1), power + monus(c, power % c)]:
    return rounded_up(c, power, positive)


def it_fits(c: Nat, word: Nat, step: Nat, positive: Eq[0 < c, True], less: Eq[step < c, True], small: Eq[c < word, True]) -> Eq[
    word * step // c + 1 < word, True
]:
    return wide_enough(c, word, step, positive, less, small)


def python_rounds_down(k: Nat, c: Nat, positive: Eq[0 < c, True]) -> Eq[
    negsuc(k), nonneg(c) * negsuc(k // c) + nonneg(monus(c, k % c + 1))
]:
    return floors(k, c, positive)


def and_leaves_less(k: Nat, c: Nat, positive: Eq[0 < c, True]) -> Eq[monus(c, k % c + 1) < c, True]:
    return in_range(k, c, positive)
'''
WORD = 1 << 64


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def _signed(number):
    number %= WORD
    return number - WORD if number >> 63 else number


def _run(lines, dividend):
    """The registers that the instructions leave."""
    registers = {"rax": 12345, "rdx": 67890, "r11": dividend % WORD}

    def read(operand):
        return registers[operand] if operand in registers else int(operand) % WORD

    for line in lines:
        name, _, rest = line.strip().partition(" ")
        operands = rest.split(", ")
        first = registers[operands[0]]
        if len(operands) == 1 and name in ("mul", "imul"):
            kind = _signed if name == "imul" else int
            product = kind(registers["rax"]) * kind(first)
            registers["rax"], registers["rdx"] = product % WORD, (product >> 64) % WORD
            continue
        value = read(operands[1]) if len(operands) > 1 else 0
        if name == "imul" and len(operands) == 3:
            first, value = value, int(operands[2])
            assert -(1 << 31) <= value < 1 << 31
        elif name in ("sar", "shr"):
            assert 0 < value < 64
        elif name != "mov" and len(operands) > 1:
            assert operands[1] in registers
        registers[operands[0]] = {
            "mov": lambda: value, "add": lambda: first + value, "sub": lambda: first - value, "neg": lambda: -first,
            "imul": lambda: first * value, "sar": lambda: _signed(first) >> value, "shr": lambda: first >> value,
        }[name]() % WORD
    return registers


def _divisors():
    some = random.Random(7)
    yield from range(1, 260)
    yield from (10 ** power for power in range(3, 20))
    yield from ((1 << power) + more for power in range(8, 64) for more in (-1, 0, 1))
    yield from (some.getrandbits(some.randint(2, 64)) | 1 for _ in range(300))
    yield WORD - 1


def _dividends(divisor):
    some = random.Random(divisor)
    yield from (0, 1, 2, WORD - 2, WORD - 1, (1 << 63) - 1, 1 << 63, (1 << 63) + 1)
    for times in (1, 7, (1 << 62) // divisor, WORD // divisor):
        yield from (times * divisor + more for more in (-1, 0, 1))
    yield from (some.getrandbits(64) for _ in range(6))


@pytest.mark.parametrize("signed", [False, True], ids=["unsigned", "signed"])
def test_the_instructions(signed):
    for size in _divisors():
        if signed and size >= 1 << 63:
            continue
        for divisor in ((size, -size) if signed else (size,)):
            quotient, remainder = quotient_lines(divisor, signed), remainder_lines(divisor)
            for dividend in _dividends(size):
                number = _signed(dividend) if signed else dividend % WORD
                expected = abs(number) // size * (-1 if (number < 0) != (divisor < 0) else 1)
                registers = _run(quotient, number)
                assert registers["r11"] == number % WORD
                assert registers["rdx"] == expected % WORD, (number, divisor)
                assert _run(quotient + remainder, number)["r11"] == (number - expected * divisor) % WORD, (number, divisor)


@pytest.mark.parametrize(("divisor", "quotient"), [(-1, 1 << 63), (-(1 << 63), 1), (1, 1 << 63)])
def test_the_least_dividend_of_all(divisor, quotient):
    """Its quotient by -1 has no word: the dividend stands for it, and nothing is left."""
    lines = quotient_lines(divisor, True)
    assert _run(lines, 1 << 63)["rdx"] == quotient
    assert _run(lines + remainder_lines(divisor), 1 << 63)["r11"] == 0


def test_a_factor_has_what_the_theorems_ask_for():
    for divisor in _divisors():
        if divisor & (divisor - 1):
            for bits, width in ((63, 64), (64, 65)):
                if divisor < 1 << bits:
                    factor, shift = multiplier(divisor, bits)
                    power = 1 << (64 + shift)
                    excess = divisor * factor - power
                    assert 0 < excess and (excess << bits) < power and factor < 1 << width
                    # A factor of 65 bits is used in two shifts.
                    assert factor < WORD or shift
