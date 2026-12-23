"""Loops and assignments in checked functions."""

from __future__ import annotations

import random

import pytest

from tests.proof.support import check, normal_form, rejects

HEAD = """
from pcc.proof.arithmetic import suc_mul
from pcc.proof.prelude import (
    Eq, Exists, Inl, Inr, Just, Maybe, Nothing, Or, Pair, Refl, absurd,
)
from pcc.proof.runtime import (
    Bool, Fn, Int, Nat, Pi, decreases, follows, given, linear, rewrite, suc,
)
"""

ACCEPTED = {
    "a sum by induction from outside": """
def total(n: Nat) -> Nat:
    s = 0
    for i in range(n):
        s += i
    return s

def total_is(n: Nat) -> Eq[2 * total(n) + n, n * n]:
    match n:
        case 0:
            return Refl()
        case _:
            return linear(total_is(n - 1), suc_mul(n - 1, n - 1))
""",
    "a sum with an invariant": """
def total(n: Nat) -> Exists[Nat, lambda s: Eq[2 * s + n, n * n]]:
    s = 0
    k = 0
    ok: Eq[2 * s + k, k * k] = Refl()
    same: Eq[k <= n, True] = linear()
    while k < n:
        decreases(n - k, same)
        old = k
        s += k
        k += 1
        ok = linear(ok, suc_mul(old, old))
        same = linear(same)
    done: Eq[n, k] = linear(same)
    return Pair(s, follows(ok, done))
""",
    "a loop ends where its condition fails": """
def up(n: Nat) -> Nat:
    k = 0
    while k < n:
        decreases(n - k)
        k += 1
    return k

def up_ge(n: Nat) -> Exists[Nat, lambda k: Eq[k < n, False]]:
    k = 0
    while k < n:
        decreases(n - k)
        k += 1
    return Pair(k, given())
""",
    "return inside a loop": """
def find(f: Fn[Nat, Bool], n: Nat) -> Maybe[Nat]:
    for i in range(n):
        if f(i):
            return Just(i)
    return Nothing()

r: Eq[find(lambda x: 3 < x, 9), Just(4)] = Refl()
""",
    "break": """
def first(f: Fn[Nat, Bool], n: Nat) -> Nat:
    k = 0
    while k < n:
        decreases(n - k)
        if f(k):
            break
        k += 1
    return k
r: Eq[first(lambda x: 3 < x, 9), 4] = Refl()
r2: Eq[first(lambda x: 13 < x, 9), 9] = Refl()
""",
    "break, continue and return": """
def odd(f: Fn[Nat, Bool], n: Nat) -> Nat:
    k = 0
    while k < n:
        decreases(n - k)
        if f(k):
            break
        if k == 7:
            return 100
        k += 1
        if k == 3:
            continue
        k += 1
    return k
r: Eq[odd(lambda x: 4 < x, 9), 5] = Refl()
r2: Eq[odd(lambda x: 13 < x, 9), 100] = Refl()
""",
    "loops in loops": """
def prod(a: Nat, b: Nat) -> Nat:
    s = 0
    for i in range(a):
        for j in range(b):
            s += 1
        if s == 3:
            s = s + 0
    return s
r: Eq[prod(3, 4), 12] = Refl()
def search(a: Nat, b: Nat) -> Nat:
    for i in range(a):
        for j in range(1, b):
            if i * j == 6:
                return i
        k = i
    return 99
r2: Eq[search(9, 4), 2] = Refl()
r3: Eq[search(2, 4), 99] = Refl()
""",
    "a loop in a while loop": """
def f(a: Nat, b: Nat) -> Nat:
    s = 0
    i = 0
    while i < a:
        decreases(a - i)
        for j in range(b):
            s += j
        i = i + 1
        if s == 5:
            s = 6
    return s
r: Eq[f(2, 3), 6] = Refl()
""",
    "two names at once": """
def fib(n: Nat) -> Nat:
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a
r: Eq[fib(10), 55] = Refl()
def step(n: Nat) -> Eq[fib(n + 2), fib(n) + fib(n + 1)]:
    return linear()
""",
    "code after an if": """
def clamp(x: Nat, lo: Nat, hi: Nat) -> Nat:
    if x < lo:
        x = lo
    if hi < x:
        x = hi
    return x
def below(x: Nat, lo: Nat, hi: Nat) -> Eq[clamp(x, lo, hi) <= hi, True]:
    if x < lo:
        if hi < lo:
            return linear()
        return linear()
    if hi < x:
        return linear()
    return linear()
""",
    "integers": """
def down(n: Nat) -> Int:
    s: Int = 0
    for i in range(n):
        s = s - 2
    return s
r: Eq[down(3), -6] = Refl()
""",
    "a loop that calls its own function": """
def tree(n: Nat) -> Nat:
    match n:
        case 0:
            return 1
        case _:
            s = 0
            for _ in range(2):
                s += tree(n - 1)
            return s
r: Eq[tree(4), 16] = Refl()
""",
    "a search that proves its answer": """
type Clear[f: Fn[Nat, Bool], k: Nat] = Pi[Nat, lambda j: Fn[Eq[j < k, True], Eq[f(j), False]]]

def one(f: Fn[Nat, Bool], k: Nat, clear: Clear[f, k], e: Eq[f(k), False], j: Nat, less: Eq[j < k + 1, True]) -> Eq[f(j), False]:
    if j < k:
        return clear(j)(given())
    same: Eq[j, k] = linear(less)
    return rewrite(same, e)

def one_more(f: Fn[Nat, Bool], k: Nat, clear: Clear[f, k], e: Eq[f(k), False]) -> Clear[f, k + 1]:
    return lambda j: lambda less: one(f, k, clear, e, j, less)

def find(f: Fn[Nat, Bool], n: Nat) -> Or[Exists[Nat, lambda k: Eq[f(k), True]], Clear[f, n]]:
    k = 0
    clear: Clear[f, k] = lambda j: lambda e: absurd(linear(e))
    top: Eq[k <= n, True] = linear()
    while k < n:
        decreases(n - k)
        if f(k):
            return Inl(Pair(k, given()))
        old = k
        miss: Eq[f(old), False] = given()
        before: Clear[f, old] = clear
        k += 1
        clear = one_more(f, old, before, miss)
        top = linear()
    return Inr(lambda j: lambda e: clear(j)(linear(e, top)))
""",
}


@pytest.mark.parametrize("name", ACCEPTED)
def test_accepts(tmp_path, name):
    check(tmp_path, HEAD + ACCEPTED[name], header=False)


def refused(tmp_path, source, message):
    return rejects(tmp_path, HEAD + source, message, header=False)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("k = 0\nwhile k < n:\n    decreases(n - k)\n    k += 0\nreturn k", "not shown to shrink"),
        ("k = 0\nwhile k < n:\n    decreases(k)\n    k += 1\nreturn k", "not shown to shrink"),
        ("k = 0\nwhile k < n:\n    decreases(n - k)\n    if k == 3:\n        continue\n    k += 1\nreturn k",
         "not shown to shrink"),
        ("k = 0\nwhile k < n:\n    k += 1\nreturn k", "starts with decreases"),
        ("while True:\n    decreases(n)\n    n += 1\nreturn n", "not shown to shrink"),
        ("for i in range(n):\n    n += i\nreturn i", "is bound elsewhere in this function"),
        ("for i in range(n):\n    k = i\nreturn k", "is bound elsewhere in this function"),
        ("for n in range(3):\n    pass\nreturn n", "has another value here"),
        ("for i in range(n):\n    n += 1", "does not return a value"),
        ("for i in range(n):\n    return i\n    n += 1\nreturn n", "can never run"),
        ("return n\nn += 1", "can never run"),
        ("break\nreturn n", "can never run"),
        ("if n == 3:\n    break\nreturn n", "break stands outside a loop"),
        ("for i in range(n):\n    n = True\nreturn n", "is required"),
        ("k: Int = 0\nfor i in range(n):\n    k -= 1\nreturn k", "is required"),
        ("s = 0\nfor i in range(n):\n    if i == 2:\n        return True\n    s += i\nreturn s", "is required"),
        ("f: Fn[Nat, Nat] = lambda x: x\nfor i in range(n):\n    f = lambda x: i\nreturn f(0)",
         "refers to i, and Python would show it the value of a later round"),
        ("f: Fn[Nat, Nat] = lambda x: n\nfor i in range(3):\n    n += 1\nreturn f(0)",
         "a lambda above refers to n"),
        ("for i in range(n):\n    n += 1\nelse:\n    n = 3\nreturn n", "else after a loop"),
        ("for i in range(0, n, 2):\n    n += 1\nreturn n", "range"),
        ("k = 0\nwhile k < n:\n    decreases(n - k)\n    k += 1\n    n = f(k)\nreturn n",
         "cannot call the function that it stands in"),
        ("return linear()", "linear arithmetic does not prove"),
    ],
)
def test_refuses(tmp_path, body, message):
    text = "".join(f"    {line}\n" for line in body.split("\n"))
    refused(tmp_path, f"\ndef f(n: Nat) -> Nat:\n{text}", message)


def test_a_loop_that_calls_its_function_on_a_larger_number(tmp_path):
    refused(tmp_path, """
def f(n: Nat) -> Nat:
    s = 0
    for i in range(2):
        s += f(n + i)
    return s
""", "not structurally decreasing")


def test_a_wrong_invariant_is_refused_in_the_names_of_the_program(tmp_path):
    error = refused(tmp_path, """
def total(n: Nat) -> Exists[Nat, lambda s: Eq[2 * s + n, n * n]]:
    s = 0
    k = 0
    ok: Eq[2 * s, k * k] = Refl()
    while k < n:
        decreases(n - k)
        s += k
        k += 1
        ok = linear(ok)
    return Pair(s, follows(ok))
""", "linear arithmetic does not prove")
    assert "old k" in str(error) and "%" not in str(error)


def test_an_invariant_that_does_not_give_the_result(tmp_path):
    """The invariant holds, and is a long proof, but says nothing of ``n``."""
    refused(tmp_path, """
def total(n: Nat) -> Exists[Nat, lambda s: Eq[2 * s + n, n * n]]:
    s = 0
    k = 0
    ok: Eq[2 * s + k, k * k] = Refl()
    while k < n:
        decreases(n - k)
        s += k
        k += 1
        ok = linear(ok)
    return Pair(s, follows(ok))
""", "these equations do not prove")


def test_a_wrong_claim_about_a_loop(tmp_path):
    refused(tmp_path, """
def count(n: Nat) -> Nat:
    s = 0
    for i in range(n):
        s += 1
    return s

wrong: Eq[count(4), 5] = Refl()
""", "is required")


def test_given_needs_a_condition(tmp_path):
    refused(tmp_path, """
def f(n: Nat) -> Eq[n < 3, True]:
    if n < 4:
        return given()
    return given()
""", "no condition says")


def test_an_early_end_says_nothing_about_the_condition(tmp_path):
    refused(tmp_path, """
def f(n: Nat) -> Exists[Nat, lambda k: Eq[k < n, False]]:
    k = 0
    while k < n:
        decreases(n - k)
        if k == 2:
            break
        k += 1
    return Pair(k, given())
""", "no condition says")


def test_many_conditions_in_a_row(tmp_path):
    lines = "".join(f"    if n == {index}:\n        n += 1\n" for index in range(20))
    session = check(
        tmp_path, f"{HEAD}\ndef f(n: Nat) -> Nat:\n{lines}    return n\n\nr: Nat = f(3)\n", header=False
    )
    assert normal_form(session, "sample", "r") == "20"


def test_too_many_paths(tmp_path):
    lines = "".join(
        f"    if n == {index}:\n        x{index} = 1\n    else:\n        x{index} = 2\n" for index in range(10)
    )
    total = " + ".join(f"x{index}" for index in range(10))
    refused(tmp_path, f"\ndef f(n: Nat) -> Nat:\n{lines}    return {total}\n", "more than 500 paths")


# -- against Python ------------------------------------------------------------

class Program:
    """A random function of natural numbers with loops."""

    def __init__(self, seed):
        self.random = random.Random(seed)
        self.fresh = 0

    def number(self, names):
        pick = self.random.randrange
        kind = pick(6)
        if kind == 0 or not names:
            return str(pick(4))
        name = names[pick(len(names))]
        if kind < 3:
            return name
        if kind == 5:
            return f"({name} {self.random.choice(('//', '%'))} {pick(1, 4)})"
        return f"{name} {'+*'[pick(2)]} {self.number([])}" if kind == 3 else f"({name} + {names[pick(len(names))]})"

    def test(self, names):
        operator = self.random.choice(("<", "<=", "==", "!=", ">", ">="))
        return f"{self.number(names)} {operator} {self.number(names)}"

    def block(self, names, depth, loop):
        lines = []
        for _ in range(self.random.randrange(1, 4)):
            lines += self.statement(names, depth, loop)
        end = self.random.randrange(8)
        if loop and end < 3:
            lines += [("continue", "break", f"return {self.number(names)}")[end]]
        return lines

    def statement(self, names, depth, loop):
        kind = self.random.randrange(7) if depth else 0
        target = self.random.choice("abc")
        inside = lambda lines: ["    " + line for line in lines]
        if kind < 3:
            return [self.random.choice((
                f"{target} = {self.number(names)}",
                f"{target} += {self.number(names)}",
                f"a, {target} = {self.number(names)}, {self.number(names)}" if target != "a" else "b, a = a, b",
            ))]
        if kind < 5:
            lines = [f"if {self.test(names)}:", *inside(self.block(names, depth - 1, loop))]
            if self.random.randrange(2):
                lines += ["else:", *inside(self.block(names, depth - 1, False))]
            return lines
        self.fresh += 1
        name = f"i{self.fresh}"
        if kind == 5:
            bounds = f"{self.random.randrange(3)}, {self.number(names)}" if self.random.randrange(2) else self.number(names)
            return [f"for {name} in range({bounds} ):"] + inside(self.block([*names, name], depth - 1, True))
        limit = f"m{self.fresh}"
        return [
            f"{name}, {limit} = 0, {self.number(names)}",
            f"while {name} < {limit}:",
            *inside([f"decreases({limit} - {name})", f"{name} += 1", *self.block([*names, name], depth - 1, True)]),
        ]

    def text(self, name):
        lines = [line for _ in range(3) for line in self.statement(["a", "b", "c"], 2, False)]
        return f"def {name}(a: Nat, b: Nat, c: Nat) -> Nat:\n" + "".join(
            f"    {line}\n" for line in [*lines, "return a * 100 + b * 10 + c"]
        )


class TooLong(Exception):
    pass


def python_results(source, calls):
    """What Python computes, for the calls that end after few rounds with small numbers."""
    space, rounds = {}, [0]
    exec(compile(source, "<random>", "exec"), space)

    def count(*_):
        rounds[0] += 1
        if rounds[0] > 60:
            raise TooLong

    def counted(*bounds):
        for value in range(*bounds):
            count()
            yield value

    space.update(decreases=count, range=counted)
    results = {}
    for name, call in calls.items():
        rounds[0] = 0
        try:
            value = eval(call, space)
        except TooLong:
            continue
        if value < 100_000:
            results[name] = value
    return results


@pytest.mark.parametrize("seed", range(12))
def test_computes_what_python_computes(tmp_path, seed):
    source = HEAD + "".join("\n" + Program(100 * seed + index).text(f"f{index}") for index in range(3))
    calls = {
        f"r{index}_{a}{b}": f"f{index}({a}, {b}, 1)" for index in range(3) for a, b in ((0, 2), (3, 1), (2, 0))
    }
    expected = python_results(source, calls)
    assert len(expected) >= 3
    session = check(
        tmp_path, source + "".join(f"\n{name}: Nat = {calls[name]}\n" for name in expected), header=False
    )
    for name, value in expected.items():
        assert normal_form(session, "sample", name) == str(value), name
