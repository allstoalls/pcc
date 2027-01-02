"""``total = 1.5; total += x`` where nothing tells what ``x`` is."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

VALUES = r'''
class R:
    def __radd__(self, o): return "radd"
    def __rsub__(self, o): return [o]
    def __gt__(self, o): return "gt"
def name(x):
    total = 1.5
    total += x
    return total
def sub(x):
    total = 1.5
    total -= x
    return total
def flag(x):
    f = True
    f |= x
    return f
def flag2(x):
    f = True
    f &= x
    return f
def text(x):
    s = "a"
    s *= x
    return s
def num(x):
    n = 3
    n *= x
    return n
def num2(x):
    n = 3
    n /= x
    return n
def branch(x, c):
    total = 1.5
    if c: total += x
    return total
def twice(x):
    total = 1.5
    total += x
    total += 1.0
    return total
def loop(x):
    total = 1.5
    for i in x: total += i
    return total
for f, a in ((name, 2j), (name, R()), (name, 2), (name, True), (sub, R()), (flag, 6), (flag, True), (flag, 2.5), (flag2, 6), (text, 2), (text, 2.0), (num, 2.5), (num, "ab"), (num, [1]), (num2, 2),
             (name, "x"), (name, None), (twice, 2j), (twice, R()), (loop, [1, 2j]), (loop, [R(), 1])):
    try: print(f.__name__, repr(f(a)))
    except Exception as e: print(f.__name__, type(e).__name__, e)
for x in (2j, 3): print(branch(x, True), branch(x, False))
'''

MEMORY = r'''
import resource
def four(values):
    total = 1.5
    total += values["k"]
    return total
def loop(values, n):
    total = 1.5
    for i in range(n):
        total += values["k"]
    return total
def sub(x):
    total = 1.5
    total -= x[0]
    return total
def expr(x):
    total = 1.5
    total = total * x[0]
    return total
def mix(x):
    total = 0.0
    total = x[0] - total * 2.0
    return total
def name(x):
    total = 1.5
    total += x
    return total
def call(x):
    total = 1.5
    total += max(x)
    return total
def typed(x: list[float]) -> float:
    total = 1.5
    total += x[0]
    return total
def cmp(x):
    total = 1.5
    if total < x[0]: return 1
    return 2
class K:
    def __init__(self): self.y = 2.25
def attr(k):
    total = 1.5
    total *= k.y
    return total
d = {"k": 2.5}
k = K()
def mem(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
def run(f, *a):
    m = mem()
    for i in range(200000): f(*a)
    print(f.__name__, mem() - m > 8)
run(four, d); run(loop, d, 3); run(sub, [2.5]); run(expr, [2.5]); run(mix, [2.5]); run(name, 2.5); run(call, [2.5, 1.5]); run(typed, [2.5]); run(cmp, [2.5]); run(attr, k)
'''


def test_the_result_has_the_type_that_the_value_gives(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, VALUES)


def test_the_operands_are_given_back(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, MEMORY)
