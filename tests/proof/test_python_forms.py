"""Ordinary Python forms in checked functions: keywords, defaults, assert, // and %."""

import pytest

from pcc.proof.session import CheckError

from .support import check, normal_form

HEAD = """
from dataclasses import dataclass
from pcc.proof.division import division, mod_less
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Data, Int, Nat, given, linear
"""

ACCEPTED = {
    "keywords": """
def scaled(value: Nat, by: Nat = 2, plus: Nat = 0) -> Nat:
    return value * by + plus

def same(n: Nat) -> Eq[scaled(plus=1, value=n), scaled(n, 2, 1)]:
    return Refl()

r: Nat = scaled(5) + scaled(5, plus=3) + scaled(1, by=7)
q: Nat = scaled(by=3, value=2)
""",
    "fields": """
class Point(Data):
    pass

@dataclass(frozen=True)
class At(Point):
    x: Nat
    y: Nat

def flipped(p: Point) -> Point:
    return At(y=p.x, x=p.y)

r: Nat = flipped(At(3, 4)).x
q: Nat = flipped(At(3, 4)).y
""",
    "assert": """
def half(n: Nat, k: Nat, even: Eq[k + k, n]) -> Nat:
    assert k <= n
    assert k <= n and True, "k is at most n"
    return k

def checked(n: Nat) -> Nat:
    m = n + 1
    assert m > 0
    total = 0
    for i in range(n):
        assert m != 0
        total += i
        assert total >= i, "never less"
    assert n < m
    return total

r: Nat = checked(4)
q: Nat = half(6, 3, Refl())
""",
    "known": """
def pick(b: Bool, yes: Eq[b, True]) -> Nat:
    assert b
    return 1

r: Nat = pick(True, Refl())
q: Nat = r
""",
    "known in an expression": """
def first(xs: list[Nat], other: Nat) -> Nat:
    return xs[0] if len(xs) > 0 else other

def less(a: Nat, b: Nat) -> Nat:
    d = a - b if b <= a else b - a
    return d

def has_at(xs: list[Nat], i: Nat, x: Nat) -> Bool:
    return i < len(xs) and xs[i] == x

def missing(xs: list[Nat], i: Nat) -> Bool:
    return i >= len(xs) or xs[i] == 0

def at(xs: list[Nat], i: Nat) -> Nat:
    if i < len(xs) and xs[i] > 3:
        return xs[i] + (100 // xs[i] if xs[i] != 0 else 0)
    return 0

r: Nat = first([7, 8], 1) + first([], 1) + less(3, 9) + less(9, 3)
q: Nat = at([1, 5], 1) + at([1, 5], 0) + (1 if has_at([4], 0, 4) and not has_at([4], 1, 4) and missing([4], 1) else 0)
""",
    "divide": """
def share(n: Nat, m: Nat, some: Eq[0 < m, True]) -> Nat:
    return n // m + n % m

def average(total: Nat, count: Nat) -> Nat:
    if count == 0:
        return 0
    return total // count

def whole(n: Nat, m: Nat, some: Eq[0 < m, True]) -> Eq[n, m * (n // m) + n % m]:
    return division(n, m, some)

def digits(n: Nat) -> Nat:
    count = 0
    while n > 0:
        decreases(n, division(n, 10, Refl()))
        n //= 10
        count += 1
    return count

def small(n: Nat) -> Eq[n % 7 < 7, True]:
    return mod_less(n, 7, Refl())

r: Nat = share(17, 5, Refl()) * 100 + average(9, 2) * 10 + digits(1234)
q: Nat = 100 % 7
""",
}

REFUSED = {
    "an index known in the other case only": (
        "def f(xs: list[Nat]) -> Nat:\n    return 0 if len(xs) > 0 else xs[0]\n",
        "below the length",
    ),
    "an index read before its test": (
        "def f(xs: list[Nat], i: Nat) -> Bool:\n    return xs[i] == 0 and i < len(xs)\n",
        "below the length",
    ),
    "an index after a test that failed": (
        "def f(xs: list[Nat], i: Nat) -> Bool:\n    return i < len(xs) or xs[i] == 0\n",
        "below the length",
    ),
    "twice": ("def g(a: Nat) -> Nat:\n    return a\n\nr: Nat = g(1, a=2)\n", "gets a twice"),
    "again": ("def g(a: Nat, b: Nat) -> Nat:\n    return a\n\nr: Nat = g(1, a=2)\n", "gets a twice"),
    "unknown": ("def g(a: Nat) -> Nat:\n    return a\n\nr: Nat = g(b=2)\n", "no parameter b"),
    "missing": ("def g(a: Nat, b: Nat) -> Nat:\n    return a\n\nr: Nat = g(b=2)\n", "needs a"),
    "too few": ("def g(a: Nat, b: Nat = 1) -> Nat:\n    return a\n\nr: Nat = g()\n", "takes 2 arguments"),
    "default type": ("def g(a: Nat = True) -> Nat:\n    return a\n", "has type Bool"),
    "default value": ("def g(a: Nat = 1 + 1) -> Nat:\n    return a\n", "a default value is"),
    "special": ("def g(a: Eq[1, 1]) -> Eq[1, 1]:\n    return linear(fact=a)\n", "outside the checked"),
    "false assert": ("def g(a: Nat) -> Nat:\n    assert a > 0\n    return a\n", "not shown to hold"),
    "assert in loop": (
        "def g(a: Nat) -> Nat:\n    for i in range(a):\n        assert i > 0\n    return a\n",
        "not shown to hold",
    ),
    "assert late": ("def g(a: Nat) -> Nat:\n    return a\n    assert a == a\n", "can never run"),
    "zero": ("def g(a: Nat) -> Nat:\n    return a // 0\n", "must be shown not to be 0"),
    "maybe zero": ("def g(a: Nat, b: Nat) -> Nat:\n    return a % b\n", "must be shown not to be 0"),
    "wrong branch": (
        "def g(a: Nat, b: Nat) -> Nat:\n    if b == 0:\n        return a // b\n    return 0\n",
        "must be shown not to be 0",
    ),
    "integers": ("def g(a: Int, b: Int) -> Int:\n    return a // b\n", "only on natural numbers"),
}


@pytest.mark.parametrize("name", ACCEPTED)
def test_accepts_and_computes(tmp_path, name):
    source = HEAD.replace("given", "decreases, given") + ACCEPTED[name]
    session = check(tmp_path, source, header=False)
    space = {}
    exec(compile(source, "<case>", "exec"), space)
    for value in ("r", "q"):
        assert normal_form(session, "sample", value) == str(space[value])


@pytest.mark.parametrize("name", REFUSED)
def test_refuses(tmp_path, name):
    source, message = REFUSED[name]
    with pytest.raises(CheckError, match=message):
        check(tmp_path, HEAD + "\n" + source, header=False)
