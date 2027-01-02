"""Shifts and quotients of small ints, as CPython has them."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

OPERATIONS = r'''
import operator
H = 1 << 62
NUMBERS = [0, 1, -1, 2, -2, 5, -5, 7, 63, 64, 1 << 31, -(1 << 31), H - 1, H, -H, -H - 1, H // 2, 1 << 64, -(1 << 70), True]
PLACES = [0, 1, 2, 30, 31, 32, 60, 61, 62, 63, 64, 65, 100, True, 1 << 3]

def shown(f, *args):
    try:
        found = f(*args)
    except Exception as error:
        return type(error).__name__, str(error)
    return type(found).__name__, found

def left(x, n): return x << n
def right(x, n): return x >> n
def quotient(x, n): return x // n
def typed_left(x: int, n: int) -> int: return x << n
def typed_right(x: int, n: int) -> int: return x >> n
def one(n): return 1 << n
def literals(x): return x << 0, x << 1, x << 5, x << 62, x << 63, x >> 0, x >> 1, x >> 7, x >> 62, x >> 63, x >> 64
def quotients(x): return x // 1, x // 2, x // 3, x // 7, x // 64, x // 1000, x // (1 << 61), x // -3, x // H
def typed_quotients(x: int): return x // 1, x // 2, x // 3, x // 1000, x // -2
def by_zero(x): return x // 0
def negative(x): return x << -1
def negative_right(x): return x >> -1

def in_place(x, n):
    a = b = c = x
    a <<= n
    b >>= n
    c //= n
    return a, b, c

def in_place_literals(x):
    a = b = c = d = x
    a <<= 3
    b >>= 3
    c //= 10
    d //= 1
    return a, b, c, d

for x in NUMBERS:
    for n in PLACES:
        print(x, n, shown(left, x, n), shown(right, x, n), shown(quotient, x, n), shown(in_place, x, n))
        print(shown(typed_left, x, n), shown(typed_right, x, n))
    print(shown(literals, x), shown(quotients, x), shown(typed_quotients, x), shown(in_place_literals, x))
    print(shown(by_zero, x), shown(negative, x), shown(negative_right, x), shown(left, x, -2), shown(right, x, -(1 << 70)))
print([shown(one, n) for n in (0, 1, 61, 62, 63, 64, 200, -1, 1.5, None, "a")])

class Shifty(int):
    def __lshift__(self, other): return "left", int(self), other
    def __rrshift__(self, other): return "right", int(self), other
    def __floordiv__(self, other): return "quotient", int(self), other
    def __ilshift__(self, other): return "in place", int(self), other
class Plain(int): pass
class Other:
    def __rlshift__(self, other): return "rleft", other
    def __rfloordiv__(self, other): return "rquotient", other
for x in (Shifty(3), Plain(3), Other(), 2.5, None, "text", [1], 10 ** 30):
    for f in (left, right, quotient, in_place):
        print(type(x).__name__, f.__name__, shown(f, x, 2), shown(f, 2, x))
    for f in (literals, quotients, in_place_literals, by_zero, negative):
        print(type(x).__name__, f.__name__, shown(f, x))

def mixed(words):
    mask = 0
    for word in words:
        mask |= 1 << word
        mask ^= (mask >> 3) & 255
    return mask, sum((mask >> place) & 1 for place in range(70))
print(mixed([1, 5, 9, 61]), mixed([1, 70, 62, 3]))
'''

def test_shifts_and_quotients(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, OPERATIONS)
