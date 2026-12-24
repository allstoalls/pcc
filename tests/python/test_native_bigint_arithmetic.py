"""Compiled int arithmetic beyond 64 bits answers as CPython does.

test_bigint_kernels_model.py covers the kernels limb by limb. This program
drives the operators, the conversions and the errors above them, with the
operand kinds an operator admits: tagged and heap ints, bools and instances
of an int subclass, whose limbs are now read in place.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]

PROGRAM = r'''
import math


class Number(int):
    pass


def attempt(action):
    try:
        return action()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def samples():
    out = [0, 1, -1, 2, -3, 10**9, 2**31 - 1, 2**32, -(2**32)]
    for power in (61, 62, 63, 64, 65, 96, 127, 128):
        for delta in (-1, 0, 1):
            out.append(2**power + delta)
            out.append(-(2**power) + delta)
    seed = 12345
    for index in range(24):
        value = 0
        for _ in range(index % 9 + 1):
            seed = (seed * 6364136223846793005 + 1442695040888963407) % 2**64
            value = value << 64 | seed
        out.append(value if index % 3 else -value)
    out.append(3**1300)
    out.append(-(7**400))
    return out


def binary(values):
    total = 0
    count = 0
    for x in values:
        for y in values:
            for result in (x + y, x - y, x * y, x & y, x | y, x ^ y):
                total = (total * 1000003 + result) % (2**521 - 1)
            if y:
                q, r = divmod(x, y)
                assert q * y + r == x and q == x // y and r == x % y
                assert 0 <= r < y or y < r <= 0
                total = (total * 1000003 + q * 7 + r) % (2**521 - 1)
            count += (x < y) + (x == y) * 2 + (x >= y) * 4
    return total, count


def shifts(values):
    total = 0
    for x in values:
        for bits in (0, 1, 31, 32, 33, 62, 63, 64, 100, 5000):
            total = (total * 31 + (x << bits) * 3 + (x >> bits)) % (2**607 - 1)
    return total


def powers():
    out = []
    for base in (0, 1, -1, 2, -2, 3, -7, 2**31, -(2**31), 2**32, 10**19, True):
        for exponent in (0, 1, 2, 5, 33, 64, True):
            out.append(base**exponent % 1000000007)
    out.append((2**5000).bit_length())
    out.append(pow(-2, 4097) == -(2**4097))
    return out


def modular():
    out = []
    primes = (2, 3, 65537, 2**31 - 1, 2**32 + 15, 2**61 - 1, 2**89 - 1, 2**521 - 1, 10**40)
    for modulus in primes:
        for base in (0, 1, 2, -5, 10**15 + 37, 3**200, True):
            for exponent in (0, 1, 2, 77, 2**70 + 9, modulus - 1):
                out.append(pow(base, exponent, modulus))
                out.append(pow(base, exponent, -modulus))
    out.append(pow(3, -1, 2**89 - 1))
    out.append(pow(12345678901234567890, -3, 2**521 - 1))
    out.append(attempt(lambda: pow(6, -1, 9)))
    out.append(attempt(lambda: pow(6, 2, 0)))
    out.append(pow(6, 2, 1))
    return out


def text(values):
    total = 0
    for x in values:
        assert int(str(x)) == x
        for base, spell in ((2, bin), (8, oct), (16, hex)):
            assert int(spell(x), base) == x == int(spell(x), 0)
        for part in (str(x), hex(x), oct(x), bin(x), f"{x:,}", f"{x:x}"):
            for ch in part:
                total = (total * 131 + ord(ch)) % (2**61 - 1)
    many = "123456789" * 40
    results = [int(many, base) % (2**127 - 1) for base in (10, 11, 16, 32, 36)]
    results.append(int(" -0000" + many + "_7 "))
    results.append(int("0" * 80))
    results.append(int("-9223372036854775808"))
    results.append(int("-9223372036854775809"))
    # INT64_MIN's own digits and more: the machine-word scan stopped there.
    results.append(int("-92233720368547758080"))
    results.append(int("-1" + "0" * 64, 2))
    results.append(int(b"-80000000000000001", 16))
    results.append(attempt(lambda: int("-9223372036854775808x")))
    results.append(int(b"  +" + many.encode() + b"\n") % 97)
    results.append(attempt(lambda: int(many + "x")))
    results.append(attempt(lambda: int(many + " 1")))
    results.append(attempt(lambda: int(many, 9)))
    return total, results


def kinds():
    big = 2**100 + 7
    held = Number(2**90 + 1)
    small = Number(12)
    out = [big + True, big - False, big * True, True + big, big // True, big % True, big & True]
    out += [held + big, big - held, held * held, big // held, big % held, small + big, big % small]
    out += [divmod(big, True), divmod(-big, held), divmod(held, small), big << True, big >> small]
    out += [held == 2**90 + 1, held < big, big > small, -held, abs(-big), -big, +held]
    out += [big / 2**90, big ** small % 1000003, math.isqrt(big), math.gcd(big * 6, big * 10)]
    for action in (
        lambda: big // 0, lambda: big % 0, lambda: divmod(big, 0), lambda: big % False,
        lambda: big + "x", lambda: big << -1, lambda: big & 1.5,
    ):
        out.append(attempt(action))
    return out


def growth():
    # Every step's operands die at once; the published result must own its limbs.
    values = [1]
    for index in range(300):
        values.append(values[-1] * 3 - index)
        if index % 7 == 0:
            values.append(values[-1] // 2 ^ values[-2])
    fib = [0, 1]
    for _ in range(600):
        fib.append(fib[-1] + fib[-2])
    kept = fib[-1]
    del fib
    return sum(values) % (2**127 - 1), kept


def main():
    values = samples()
    for part in (binary(values), shifts(values), powers(), modular(), text(values), kinds(), growth()):
        print(part)


main()
'''


@pytest.mark.integration
def test_a_compiled_program_agrees_with_cpython(tmp_path):
    source = tmp_path / "bigints.py"
    source.write_text(PROGRAM)
    program = tmp_path / "bigints"
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    built = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", str(source), "-o", str(program)],
        cwd=ROOT, capture_output=True, text=True, timeout=300,
    )
    assert built.returncode == 0, built.stderr
    actual = subprocess.run([str(program)], capture_output=True, text=True, timeout=60)
    assert (actual.returncode, actual.stderr) == (0, "")
    for theirs, ours in zip(expected.stdout.splitlines(), actual.stdout.splitlines(), strict=True):
        assert ours == theirs


@pytest.mark.integration
def test_native_bigint_true_division(tmp_path, pcc_runtime_archive):
    """Compare exact binary64 results and floor/modulo for heap and tagged ints."""
    import os
    from pcc.frontends.python.pipeline import compile_python
    from scripts.owned_image_linkage import inspect_owned_image

    source = tmp_path / "true_division.py"
    source.write_text(r"""
import struct

def divide(left, right):
    print(struct.pack(">d", left / right).hex(), left // right, left % right)

for a, b in ((2**100, 2**50), (2**50, 2**100),
             (2**53 - 1, 1), (2**53 + 1, 1), (2**54 - 1, 1),
             (2**100 + 7, 2**90 + 1), (2**200 + 1, 3),
             (2**1023, 1), (1, 2**1074), (1, 2**1075), (3, 2**1075),
             (0, 2**100)):
    for sa, sb in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        divide(a * sa, b * sb)

for a, b in ((2**1024, 1), (-2**1024, 1), (2**100, 0)):
    try:
        print(a / b)
    except (OverflowError, ZeroDivisionError) as error:
        print(type(error).__name__, str(error))
""".lstrip(), encoding="utf-8")
    binary = tmp_path / "true_division.out"
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    assert inspect_owned_image(binary.read_bytes())["libpython"] == "off"
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ, PATH="/nonexistent"))
    assert (actual.returncode, actual.stdout, actual.stderr) == (
        expected.returncode, expected.stdout, expected.stderr,
    ), (actual.stdout, actual.stderr)
