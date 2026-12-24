"""Division, floor division and powers of Python numbers, compiled.

``int / int`` rounds the exact quotient once, a float floor division starts
from the exact remainder, and an int beyond the float range, an infinite
power or zero to a negative power raises CPython's exception.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROGRAMS = {
    "quotients": r'''
from fractions import Fraction
a = Fraction(1 / 40); b = Fraction(1 / 60); t = a + b
print(t, float(t)); q = 2 / t; print(q); print(float(q)); print(q.numerator / q.denominator)
print((1 << 200) / ((1 << 150) - 1), (10 ** 40 + 1) / 3 ** 50, 12345678901234567890123 / 98765432109876543210)
''',
    "random_quotients": r'''
import random
random.seed(5)
for _ in range(12):
    a = random.getrandbits(200); b = random.getrandbits(150) | 1
    print(a / b, -a / b, b / a)
''',
    "extremes": r'''
print((2 ** 53 + 1) / 1, (2 ** 54 + 2) / 2, (2 ** 63 - 1) / 3, 9007199254740993 / 2, (2 ** 1100) / (2 ** 1099), 1 / 2 ** 1074, 3 / 2 ** 1075)
try: 2 ** 2000 / 3
except OverflowError as e: print(e)
''',
    "floats_and_ints": r'''
def f(a: int, b: int): return a / b
print(f(2 ** 62 + 1, 3), f(2 ** 61 + 12345, 7), f(1, 2 ** 200), f(5, 0 or 3), f(-7, 2), f(0, -5), 0 / -5, True / 2)
print(1.0 // 0.1, -1.0 // 0.1, 1.0 % 0.1, 5.5 // 1.5, -5.5 // 1.5, 1e300 // 1e-10, float("inf") // 1 , 3 // 0.1, divmod(1.0, 0.1), -0.0 // 1, 0.0 // -2)
for t in ("2 ** 2000 / 1.5", "1.5 * 2 ** 2000", "1.5 + 2 ** 2000", "1.5 / 2 ** 2000", "2 ** 2000 // 1.5", "2 ** 2000 % 1.5", "1.5 - 2 ** 2000"):
    pass
x = 2 ** 2000; y = 1.5
for g in (lambda: x / y, lambda: y * x, lambda: y + x, lambda: y / x, lambda: x // y, lambda: x % y, lambda: y - x, lambda: x ** y, lambda: y < x, lambda: y == x, lambda: float(x), lambda: x / 3, lambda: 3 / x, lambda: x / x):
    try: print(g())
    except Exception as e: print(type(e).__name__, e)
''',
    "divmod": r'''
import time
a = 7 ** 5000; b = 3 ** 4000
q, r = divmod(a, b); print(q * b + r == a, 0 <= r < b, q % 1000003, r % 1000003, a // -b == -(q + 1), -a % b == b - r)
for i in range(1, 400, 7):
    x = 2 ** (i * 3) - 1; y = 2 ** (i * 2) + 2 ** i - 1; q, r = divmod(x, y)
    if q * y + r != x or not 0 <= r < y: print("bad", i)
x = (1 << 128) - 1; y = (1 << 64) - 1; print(divmod(x, y), divmod((1 << 96) - 1, (1 << 64) + 1), divmod((0xffffffff << 64), (0xffffffff << 32) + 1), divmod(0x7fffffff800000010000000000000000, 0x800000008000000200000005), divmod(0x80000000fffffffe00000000, 0x80000000ffffffff))
t = time.perf_counter()
for _ in range(20): a // b
print(time.perf_counter() - t < 2)
s = 0
for k in range(1, 60): s += (10 ** 60) // k ** 3
print(s)
''',
    "powers": r'''
def p(x: float, y: float, n: int):
    for g in (lambda: 0,):
        pass
    out = []
    for k in range(6):
        try:
            if k == 0: out.append(x ** 400)
            elif k == 1: out.append(0.0 ** y)
            elif k == 3: out.append(x // y)
            elif k == 4: out.append(x * n)
            else: out.append(x + n * n)
        except Exception as e: out.append(type(e).__name__ + str(e))
    return out
print(p(10.0, -0.1, 3)); print(p(10.0, -3.0, 2 ** 2000))
def q(n: int, m: int, x: float):
    try: return n / m, x // n
    except Exception as e: return str(e)
print(q(2 ** 2000, 2 ** 1999, 1.0), q(5, 0, 1.0), q(2 ** 70, 3, 1e30), q(3, 2 ** 70, -1.0), q(-(2 ** 62), 3, 7.5))
print(1.5 * 10 ** 30, 0.1 + 2 ** 60, float(2 ** 64), int(1e25), sum([1.5, 2 ** 70]), max(1.0, 2 ** 70), 2.0 ** 1000, round(2.5), 7.5 // 2, -7.5 // 2, 7.5 // -2, 0.0 // 3, -0.0 // 3)
''',
    "bool_bits": r'''
def f(xs):
    has = False
    n = 0
    for x in xs:
        if x:
            has |= x.a is not None or x.b is not None
            n += 1
    if has: return 1
    return has
class P:
    def __init__(self, a, b): self.a = a; self.b = b
print(f([P(None, 1)]), f([]), f([P(None, None)]))
def g(xs):
    seen = False; both = True; odd = False
    for x in xs:
        seen |= x > 1; both &= x > 1; odd ^= x > 1
    return seen, both, odd, seen | 1, seen & both, type(seen).__name__
print(g([1, 2, 3]), g([]))
def h(xs):
    s = False
    for x in xs: s |= x
    return s
print(h([1, 2]), h([True]), h([]))
''',
    "imported_constants": r'''
from math import pi, tau, inf, sqrt, e as euler
def f(x): return x * pi, tau > pi
print(pi, f(2), inf, sqrt(4.0), euler)
class C:
    r = pi / 2
    def area(self): return pi * self.r ** 2
print(C().area())
def g():
    from math import nan, pi as q
    return nan != nan, q
print(g())
from time import CLOCK_MONOTONIC, monotonic
print(CLOCK_MONOTONIC, monotonic() > 0)
pi = "changed"
print(pi, f("a") if False else tau)
from string import ascii_letters, digits
print(ascii_letters[:3], digits)
''',
}


@pytest.mark.parametrize("name", list(_PROGRAMS))
def test_numbers_match_cpython(name, tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / (name + ".py")
    source.write_text(_PROGRAMS[name], encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / name
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)


def test_complex_power_of_a_static_float_is_refused(tmp_path, pcc_runtime_archive, python_program_compiler):
    """A value of static type float cannot hold CPython's complex result, so
    the program stops instead of going on with NaN."""
    source = tmp_path / "power.py"
    source.write_text(
        "def f(x: float, y: float): return x ** y\n"
        "print(f(4.0, 0.5), f(-2.0, 3.0))\n"
        "try: print(f(-4.0, 0.5))\n"
        "except NotImplementedError as e: print('complex' in str(e))\n", encoding="utf-8")
    binary = tmp_path / "power"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout) == (0, "2.0 -8.0\nTrue\n"), ran.stderr
