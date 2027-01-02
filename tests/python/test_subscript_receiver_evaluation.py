"""``f()[i]`` evaluates ``f()`` once, whatever type the index has."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

ONCE = r'''
def p(v): print("p", v); return v
def a(x): return [p(1)][x]
def b(x): return [1, p(2)][x] * 2
def c(x): return [len([p(1)])][x]
def d(): return [1, 2, 3][0]
class R(list):
    pass
def e(x: list[int], i): return (p(x))[i]
def f(x: list[int], i): return (x + [p(1)])[i]
def g(i): return list(range(p(3)))[i]
def h(i): return sorted([3, p(1)])[i]
print(a(0), b(0), c(0), d(), e([1], 0), f([1], 0), g(0), h(0))
def s(x): return ["a", "b"][x]
def t(x): return [1, 2][x]
def u(x): return (1, 2)[x]
import sys
for q in (a, c, t, u, g, h):
    try: q("z")
    except TypeError as error: print(q.__name__, error)
class C:
    def __init__(self, v): self.v = v
    def __getitem__(self, i) -> int: return self.v + i
def k(): return bytes([p(1)])[0]
def l(i): return bytes([p(1), 7])[i]
def m(): return C(p(1))[0]
def n(i): return C(p(1))[i] + 1
def o(i): return bytearray([p(1), 7])[i]
def q(i): return {0: p(5)}[i]
def r(i): return "abc"[i] + str(p(1))
def v(i): return tuple([p(1), 2])[i]
def w(i): return (p(1), 2)[i]
def y(i): return ([p(1)] * 3)[i]
def z(i): return [p(1)][i] < 2
def aa(i): return [[p(1)], [2]][i][0]
def ab(i): return [ord("a"), ord(chr(p(66)))][i]
print(k(), l(1), m(), n(1), o(1), q(0), r(1), v(1), w(0), y(1), z(0), aa(0), ab(1))
class I:
    def __index__(self): p("index"); return 0
print(a(I()), v(I()), l(I()), y(True))
for f in (k, l, m, n, o, q, r, v, w, y, z, aa, ab):
    if f in (k, m): continue
    try: f("z")
    except (TypeError, KeyError) as error: print(f.__name__, type(error).__name__, error)
    try: f(99)
    except (IndexError, KeyError) as error: print(f.__name__, type(error).__name__, error)
'''

PLAIN = r'''
def p(v): print("p", v); return v
def a(x): return [p(1), 2][x]
def b(x): return (p(1), 2)[x]
def c(x): return {0: p(1)}[x]
def d(x): return [p(1), 2][x] + 1
def e(x):
    return [p(1)][0]
def f(x):
    y = [p(1), 2][x]
    return y
def g(x: int): return [p(1), 2][x]
def h(x): return [p("a"), "b"][x]
def i(x): return [1.5, p(2.5)][x]
def j(x): return [1, 2][p(x)]
for q in (a, b, c, d, e, f, g, h, i, j): print(q.__name__, q(0))
'''


def test_an_index_of_unknown_type(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, ONCE)


def test_receivers_of_several_kinds(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, PLAIN)
