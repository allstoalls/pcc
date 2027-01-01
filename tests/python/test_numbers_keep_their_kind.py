"""The kind of a number is that of the value, not that of a name or an operator.

https://docs.python.org/3.15/reference/expressions.html#the-power-operator
https://docs.python.org/3.15/reference/simple_stmts.html#augmented-assignment-statements
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

POWERS = '''\
class V:
    def __init__(self, n): self.n = n
    def __pow__(self, o): return V(self.n ** o)
    def __sub__(self, o): return V(self.n - o.n)
def f(x, order):
    return (x ** order) ** (1.0 / order)
def g(x):
    return 100 * (2 - x ** 2) ** 2
def h(x: int, y: int):
    return (x ** y) ** y
def k(a, n):
    a = a ** n
    return (a - 1) ** 2 ** n
print(f(3, 2), f(2.5, 3), g(3), g(1.5), h(2, 3), h(2, -1), k(2, 3), k(2, -1), (V(3) ** 2).n)
n = 5
print((n ** 2) ** -1, (n ** -1) ** 2, 2 ** n ** 2, (2 ** -n) ** 2, (10 ** -n) ** n)


def integer(x: int): return (x ** 2) ** 2
def exponent(x: int, n: int): return (x ** n) ** 2


print(integer(3), exponent(2, 3), exponent(2, -1))
try: (0 ** 2) ** -1
except ZeroDivisionError as e: print(type(e).__name__)
'''

TRUTHS = '''\
from bom import t, o
class K:
    done = False
    def __init__(self): self.seen = False
    def add(self, v):
        self.seen |= t(v); self.seen ^= t(1)
        type(self).done |= t(v)
        return self.seen
def u(s):
    e = False
    e |= t(s); a = e
    e ^= t(s); b = e
    e = True
    e &= t(s); c = e
    d = t(s) | t(0); f = t(s) ^ t(s); g = t(s) & t(s)
    if t(s) | t(s + 1): print("yes")
    while e ^ t(s + 5): print("loop"); break
    return a, b, c, d, f, g, o(s) | t(s)
print(u(4), u(0), K().add(1), K().add(3), K.done)


def one(s) -> bool:
    return len(s) > 1
def odd(s) -> bool:
    return s
def plain(s):
    a = one(s) | one(s + s)
    b = one(s) ^ one(s + s)
    if one(s) & one(s): print("both")
    return a, b, one(s) | False, True & one(s), odd({1}) | odd({2}), odd(6) & odd(3), odd(4) | True
print(plain("a"), plain("ab"))
def upd(s, flag: bool):
    flag |= one(s); x = flag
    flag &= one(s + s); y = flag
    flag ^= True; z = flag
    flag ^= one(s)
    for i in range(3):
        flag |= i > 1
        flag ^= one(s)
    c = one(s); c |= True; c &= one("b"); c += 1
    d = odd({1}); d |= odd({2})
    e = False; e |= odd(4); e |= 1
    return x, y, z, flag, c, d, e
print(upd("a", False), upd("ab", True), upd("ab", False))
'''

TRUTH_RESULTS = '''\
def t(s) -> bool:
    return s > 1
def o(s) -> bool:
    return s
'''

READERS = '''\
import io
from bo1m import skip
def skip2(s) -> bool:
    c = 0
    while s.read(1) == b" ":
        c += 1
    return c > 1
def head(s):
    extra = False
    skip2(s)
    extra |= skip(s)
    extra |= skip2(s)
    extra &= True
    extra ^= skip(s)
    return extra
print(head(io.BytesIO(b" a    b   c  d")), head(io.BytesIO(b"abcd")))
'''

SKIPPING = '''\
def skip(s) -> bool:
    c = 0
    while s.read(1) == b" ":
        c += 1
    return c > 1
'''

# Each parameter gets floats only: an int given to one annotated float becomes a float.
PARAMETERS = '''\
def either(c, y: float):
    if c: y = 3
    return y
print(either(0, 1.5), either(1, 1.5))

def s(v): return v
class K:
    def m(self, y: float, n: int = 2):
        for i in range(n):
            if i: y = i
            else: y += 1
            s(y)
        return y, y * 2, y / 2, -y, y > 1, [y], f"{y:.2f} {y}"
    def g(self, y: float):
        yield y
        y = 4
        yield y
        yield s(y) + 1
    async def a(self, y: float = 1.5):
        y = 7
        return y
def loop(x: float, total: float = 0.0):
    while x > 0:
        total = total + x
        x = x - 1 if x > 1 else 0
    return total, x
def two(x: float, y: float):
    x, y = y, 3
    x = 2
    return x, y, x + y
def only(x: float): return x
def boxed(x: float):
    def inner(): return x
    a = inner()
    x = 5
    return a, inner()
def rec(x: float, k: int):
    if k: x = k
    return x if not k else rec(float(x), k - 1) + k
def flag(x: float):
    if x: x = True
    return x
print(K().m(1.5), K().m(3.0, 1), list(K().g(2.0)), loop(2.5), two(1.0, 2.5), only(3.0), boxed(1.5), rec(1.5, 2), flag(1.0), flag(0.0))
try: K().a().send(None)
except StopIteration as e: print(e.value)
'''


PROGRAMS = {
    "powers": {"main.py": POWERS},
    "truths": {"main.py": TRUTHS, "bom.py": TRUTH_RESULTS},
    "readers": {"main.py": READERS, "bo1m.py": SKIPPING},
    "float-parameters": {"main.py": PARAMETERS},
}


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
@pytest.mark.parametrize("files", PROGRAMS.values(), ids=PROGRAMS)
def test_numbers_are_those_of_cpython(tmp_path, python_program_compiler, pcc_runtime_archive, files):
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)
