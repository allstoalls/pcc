"""``linear`` multiplies out products of unknowns."""

import random

import pytest

from pcc.proof.session import CheckError

from .support import check

HEAD = """
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Fn, Nat, linear
"""


ACCEPTED = {
    "square": """
def square(a: Nat, b: Nat) -> Eq[(a + b) * (a + b), a * a + 2 * (a * b) + b * b]:
    return linear()
""",
    "order": """
def order(a: Nat, b: Nat, c: Nat, d: Nat) -> Eq[(a * b) * (c * d), d * (c * (b * a))]:
    return linear()
""",
    "facts": """
def facts(a: Nat, b: Nat, c: Nat, n: Nat, e: Eq[a * c + b * c, n], f: Eq[c * (b + a) <= 7, True]) -> Eq[n <= 7, True]:
    return linear(e, f)
""",
    "successors": """
def successors(a: Nat, b: Nat) -> Eq[(a + 1) * (b + 2), a * b + 2 * a + b + 2]:
    return linear()
""",
    "function": """
def calls(f: Fn[Nat, Nat], x: Nat, y: Nat) -> Eq[f(x) * (f(y) + 1) <= f(y) * f(x) + f(x) + 3, True]:
    return linear()
""",
    "sum of odd numbers": """
def odds(n: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            return odds(n - 1) + (2 * (n - 1) + 1)

def odds_square(n: Nat) -> Eq[odds(n), n * n]:
    match n:
        case 0:
            return linear()
        case _:
            return linear(odds_square(n - 1))
""",
    "division": """
def halves(n: Nat) -> Eq[n // 2 + n // 2 <= n, True]:
    return linear()

def odd_or_even(n: Nat, r: Eq[n % 2, 0]) -> Eq[2 * (n // 2), n]:
    return linear(r)

def in_range(n: Nat) -> Eq[n % 10 <= 9, True]:
    return linear()

def middle(low: Nat, high: Nat, p: Eq[low < high, True]) -> Eq[(low + high) // 2 < high, True]:
    return linear(p)
""",
    "lengths": """
def longer(xs: list[Nat], ys: list[Nat]) -> Eq[len(xs) <= len(xs + [1] + ys), True]:
    return linear()

def parts(xs: list[Nat], n: Nat) -> Eq[len(xs[:n]) + len(xs[n:]), len(xs)]:
    return linear()

def fewer(xs: list[Nat]) -> Eq[len([x * 2 for x in xs if x > 1]) <= len(xs), True]:
    return linear()

def text(s: str, t: str) -> Eq[len(s + t + "ab"), len(t) + len(s) + 2]:
    return linear()

def last(xs: list[Nat]) -> Nat:
    n = len(xs)
    if n > 0:
        return xs[n - 1]
    return 0
""",
    "loop": """
def cubes(n: Nat) -> Nat:
    k, s = 0, 0
    ok: Eq[2 * s, k * (k + 1)] = linear()
    while k < n:
        decreases(n - k)
        k += 1
        s += k
        ok = linear(ok)
    return s
""",
}

REFUSED = {
    "wrong sign": "def f(a: Nat, b: Nat) -> Eq[(a + b) * (a + b), a * a + a * b + b * b]:\n    return linear()\n",
    "not a product rule": (
        "def f(a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True]) -> Eq[a * c <= b * c, True]:\n    return linear(p)\n"
    ),
}


@pytest.mark.parametrize("name", ACCEPTED)
def test_accepts(tmp_path, name):
    check(tmp_path, HEAD.replace("Nat, linear", "Nat, decreases, linear") + ACCEPTED[name], header=False)


@pytest.mark.parametrize("name", REFUSED)
def test_refuses(tmp_path, name):
    with pytest.raises(CheckError, match="does not prove"):
        check(tmp_path, HEAD + REFUSED[name], header=False)


def expression(pick, depth):
    if depth == 0 or pick(4) == 0:
        return "abc1023"[pick(7)]
    return f"({expression(pick, depth - 1)} {'+*'[pick(2)]} {expression(pick, depth - 1)})"


def test_agrees_with_trying_numbers(tmp_path):
    """Two random expressions are proved equal exactly if they are."""
    chance = random.Random(3)
    equal = different = 0
    source, wrong = HEAD, []
    for index in range(30):
        one = expression(chance.randrange, 3)
        # The same expression with the sides of some operators exchanged, or another one.
        other = "".join(reversed(one)).translate(str.maketrans("()", ")("))
        if index % 3 == 0:
            other = expression(chance.randrange, 2)
        same = all(
            eval(one, {"a": a, "b": b, "c": c}) == eval(other, {"a": a, "b": b, "c": c})
            for a in range(6) for b in range(6) for c in range(6)
        )
        claim = f"\ndef e{index}(a: Nat, b: Nat, c: Nat) -> Eq[{one}, {other}]:\n    return linear()\n"
        if same:
            equal += 1
            source += claim
        else:
            different += 1
            wrong.append(claim)
    assert equal > 9 and different > 5
    check(tmp_path, source, header=False)
    for claim in wrong[:3]:
        with pytest.raises(CheckError, match="does not prove"):
            check(tmp_path, HEAD + claim, header=False)
