"""Assignment expressions in lambdas and generator expressions, compared with CPython.

A lambda owns the names that ``:=`` binds in it, as a ``def`` does. A generator
expression runs as a function of its own, and ``:=`` in it binds in the scope
that contains the expression (PEP 572).
"""

from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

PROGRAMS = {
    "lambda_locals": r'''
pick = lambda x: (y := x + 1) * y
print(pick(2))


class A:
    f = lambda self, v: (w := v * 2) + w
    g = [lambda k: (z := k) + z for _ in range(1)]


print(A().f(3), A.g[0](4), hasattr(A, "w"))


def outer():
    h = lambda: (q := 5) + q
    return h()


print(outer())
''',
    "lambda_operands": r'''
y = "module"
xs = [3, 1, 2]
calls = []


def note(v):
    calls.append(v)
    return v


print(list(map(lambda x: (y := x) + 1, xs)), y)
print(list(filter(lambda x: (y := x) > 1 and y < 3, xs)), y)
print(sorted(xs, key=lambda x: -(y := x) * y), y)
print((lambda x: (x := x + 1) * x)(3))
print((lambda x: x + (x := 5) + x)(1))
print((lambda a, b=2, *r, k=4, **kw: (t := (a, b, r, k, kw)) and t)(1, 3, 5, k=6, z=7))
print((lambda vs: [last := v for v in vs] + [last])(xs))
print((lambda vs: any((hit := v) == 1 for v in vs) and hit)(xs))
print((lambda vs: {(k := str(v)): k * 2 for v in vs})(xs))
print((lambda: (a := (b := note(4)) + 1) + a * b)(), calls)
print(sorted((lambda p: (q := p * 2) and locals())(2).items()))


def early():
    try:
        return (lambda c: c and (z := 1) or z)(0)
    except UnboundLocalError as e:
        return str(e)


print(early())


def shadow():
    try:
        return (lambda: [y, (y := 2)])()
    except UnboundLocalError as e:
        return str(e)


print(shadow(), y)


class Loud:
    def __init__(self, n):
        self.n = n

    def __del__(self):
        print("del", self.n)


f = lambda n: ((a := Loud(n)), (a := Loud(n + 1)), a.n)[2]
print(f(1))
print("end")
''',
    "lambda_scopes": r'''
def outer(n):
    y = 1

    def bump():
        nonlocal y
        y += 1

    h = lambda: (y := 10) + y
    k = [lambda v: (y := v) + n + y][0]
    bump()
    return h(), k(3), y


print(outer(2))


def gen(vs):
    for v in vs:
        yield (lambda: (w := v * 2) + w)()


print(list(gen([1, 2])))


class A:
    y = 5
    f = lambda self, v: (w := v * 2) + w + self.y
    g = [lambda k: (z := k) + z for _ in range(1)]
    p = property(lambda self: (__t := self.y) + __t)

    def m(self, v):
        return (lambda: (u := v) and (self.y, u, u))()


a = A()
print(a.f(3), A.g[0](4), a.p, a.m(7), hasattr(A, "w"), hasattr(A, "z"))


def fail(v):
    return (lambda: (t := [v]) and t[1])()


try:
    fail(3)
except IndexError as e:
    print("IndexError", e)

table = {"a": lambda s: (m := s.strip()) and m.upper(), "b": lambda s: len(m := s) and m[0]}
print(table["a"]("  hi "), table["b"]("xyz"))
print((lambda a: (lambda b: (c := b + 1) * c)(a) + (c := 100) + c)(2))
print(max([3, 9, 4], key=lambda v: (d := v % 5) or d))
''',
    "nested_lambdas": r'''
f = lambda x: ((y := x), (lambda: y)(), (y := 3), (lambda: y)())
print(f(1), f.__name__, f.__qualname__)


def outer(k):
    h = [lambda vs: (total := k) and [total := total + v for v in vs] and (lambda: total)()]
    k = 10
    return h[0]([1, 2]), h[0].__qualname__


print(outer(3))
print([n for n in globals() if "pcc" in n])
''',
    "generators": r'''
xs = [3, 1, 2]
seen = []


def note(v):
    seen.append(v)
    return v


def f(vs):
    if any((hit := v) == 1 for v in vs):
        return hit
    return None


print(f(xs), f([5]))
print(any((m := v) == 1 for v in xs), m)
print(all((k := v) > 1 for v in xs), k)


def g(vs):
    r = (last := note(v) for v in vs)
    first = next(r)
    return first, last, list(seen)


print(g(xs))


def h(vs):
    total = 0
    parts = [total := total + v for v in vs]
    return parts, total, next((w := v) * 2 for v in vs), w


print(h(xs))
seen.clear()
f2 = lambda vs: any(note(v) == 1 for v in vs)
print(f2([4, 1, 9]), seen)
seen.clear()
print((lambda vs: next(note(v) for v in vs))(xs), seen)
print((lambda vs: "-".join(str(v) for v in vs))(xs))
''',
}

MODULE = r'''

lines = ["a", "#one", "b", "#two"]
if any((comment := line).startswith("#") for line in lines):
    print("comment", comment)

total = 7


def f():
    global total
    r = [x for x in range(3) if any((total := y) == x for y in range(5))]
    return r


def g(rows):
    any((total := y) == 2 for y in range(5))
    return total


def outer(vs):
    best = None

    def inner():
        nonlocal best
        return any((best := v) > 2 for v in vs)

    return inner(), best


def nested(rows):
    ok = any(any((cell := c) == "x" for c in row) for row in rows)
    return ok, cell


def par(v, vs):
    all((v := w) < 3 for w in vs)
    return v


def unbound(vs):
    any((z := v) for v in vs)
    return z


def in_while(vs):
    out = []
    it = iter(vs)
    while any((cur := v) > 1 for v in it):
        out.append(cur)
    return out


def matches(ls):
    if any((m := l.startswith("#") and l[1:]) for l in ls):
        return m


class A:
    def m(self, vs):
        """doc"""
        if any((__p := v) == 2 for v in vs):
            return __p


print(f(), total, g(None), outer([1, 2, 3, 4]), nested([["a"], ["b", "x", "c"], ["d"]]), par(0, [1, 2, 3, 4]))
print(in_while([0, 5, 1, 7, 0]), matches(lines), A().m([1, 2, 3]), A.m.__doc__)
A.k = 1
try:
    unbound([])
except UnboundLocalError as e:
    print(e)
print(pick([1, 5, 9]), first_big([1, 5, 9]), pick.__name__, pick.__qualname__)


def lam():
    k = 3
    h = [lambda vs: any((hit := v) > k for v in vs) and hit]
    k = 6
    return h[0]([1, 5, 9]), h[0].__qualname__


print(lam())
print((lambda a: ((b := a), (lambda: b)(), (b := 3), (lambda: b)()))(1))
print([n for n in globals() if "pcc" in n])
import lib
print([n for n in dir(lib) if "pcc" in n], [n for n in vars(lib) if "pcc" in n], lazy is lib.lazy, list(lazy))
'''

# The other module: a lambda and defaults that hold generator expressions.
HELPER = r'''
pick = lambda vs: any((hit := v) > 4 for v in vs) and hit


def first_big(vs, test=lambda v: v > 4):
    return next((got := v) for v in vs if test(v)), got


lazy = (x * 2 for x in range(3))
'''


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_assignment_expressions_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])


@pytest.mark.integration
def test_assignment_expressions_of_another_module_match_cpython(tmp_path, threaded_pcc_runtime_archive):
    program = "from lib import first_big, lazy, pick\n" + MODULE
    run_both(tmp_path, threaded_pcc_runtime_archive, program, lib=HELPER)
