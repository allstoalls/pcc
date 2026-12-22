"""Integers: one source, read by Python and by the kernel, with negative numbers."""

from __future__ import annotations

import importlib.util
import itertools
import random
import re

import pytest

from pcc.proof.kernel import Context
from pcc.proof.session import CheckError, Session
from pcc.proof.terms import App, Const, NatLit, apps
from tests.proof.support import HEADER, check, normal_form, rejects

IMPORT = "from pcc.proof.runtime import Int, linear, negsuc, nonneg\n\n"
MAX = 2**63 - 1
MIN = -(2**63)


@pytest.fixture(scope="module")
def session():
    """The integer library, checked once; each claim is a module of its own."""
    shared = Session()
    shared.load("pcc.proof.integer")
    return shared


def claim(session, header, arguments):
    name = f"claim{len(session.modules)}"
    source = f"def {name}({header}:\n    return linear({arguments})\n"
    session.check_source(name, HEADER + IMPORT + source)


def python_module(tmp_path, name="sample"):
    spec = importlib.util.spec_from_file_location(f"integer_{name}", tmp_path / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# -- meaning -----------------------------------------------------------------------

def constant(value):
    if value >= 0:
        return App(Const("nonneg"), NatLit(value))
    return App(Const("negsuc"), NatLit(-value - 1))


def number(value):
    """The Python value of a closed integer or Boolean."""
    if value.name in ("true", "false"):
        return value.name == "true"
    machine = number.machine
    count = machine.literal(value.args[0])
    return count if value.name == "nonneg" else -count - 1


OPERATIONS = {
    "int_add": lambda a, b: a + b,
    "int_sub": lambda a, b: a - b,
    "int_mul": lambda a, b: a * b,
    "int_le": lambda a, b: a <= b,
    "int_lt": lambda a, b: a < b,
    "int_eq": lambda a, b: a == b,
}


def test_the_kernel_computes_what_python_computes(session):
    import pcc.proof.integer as library

    number.machine = machine = session.kernel.machine(Context())
    values = [*range(-5, 6), MIN - 1, MIN, MAX, MAX + 1]
    for name, operation in OPERATIONS.items():
        for a, b in itertools.product(values, repeat=2):
            term = apps(Const(f"pcc.proof.integer.{name}"), [constant(a), constant(b)])
            expected = operation(a, b)
            assert number(machine.force(machine.evaluate(term, ()))) == expected, (name, a, b)
            if max(abs(a), abs(b)) < 10:
                assert getattr(library, name)(a, b) == expected, (name, a, b)
    for a in values:
        term = App(Const("pcc.proof.integer.int_neg"), constant(a))
        assert number(machine.force(machine.evaluate(term, ()))) == -a


def test_operators_and_literals(tmp_path):
    source = IMPORT + """
big: Int = -9223372036854775808 - 1
mixed: Int = -7 * 3 + 20
flipped: Int = -(-4)
nothing: Int = -0
less: Bool = -2 < 1
more: Bool = -2 >= 1
other: Bool = -2 != 2
"""
    session = check(tmp_path, source)
    module = python_module(tmp_path)
    for name in ("big", "mixed", "flipped", "nothing"):
        assert normal_form(session, "sample", name) == str(getattr(module, name))
    for name in ("less", "more", "other"):
        assert normal_form(session, "sample", name) == str(getattr(module, name)).lower()


def test_matching_on_the_sign_runs_the_same_way(tmp_path):
    source = IMPORT + """
def magnitude(i: Int) -> Nat:
    match i:
        case nonneg(n):
            return n
        case _:
            return suc(~i)

def sign(i: Int) -> Int:
    match i:
        case nonneg(0):
            return 0
        case nonneg(_):
            return 1
        case negsuc(_):
            return -1

def distance(i: Int, n: Nat) -> Nat:
    return magnitude(i - n)

""" + "\n".join(
        f"m{k}: Nat = magnitude({v})\ns{k}: Int = sign({v})\nd{k}: Nat = distance({v}, 3)"
        for k, v in enumerate((-4, -1, 0, 1, 5))
    )
    session = check(tmp_path, source)
    module = python_module(tmp_path)
    for k, v in enumerate((-4, -1, 0, 1, 5)):
        expected = (abs(v), (v > 0) - (v < 0), abs(v - 3))
        for name, value in zip("msd", expected):
            assert getattr(module, f"{name}{k}") == value
            assert normal_form(session, "sample", f"{name}{k}") == str(value)


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("def f(i: Int) -> Nat:\n    return ~i\n", "known to be negative"),
        (
            "def f(i: Int) -> Nat:\n    match i:\n        case nonneg(n):\n            return ~i\n"
            "        case _:\n            return 0\n",
            "known to be negative",
        ),
        (
            "def f(i: Int) -> Nat:\n    match i:\n        case nonneg(n):\n            return n\n"
            "        case negsuc(n):\n            return n\n",
            "use ~i for -i - 1",
        ),
        ("def f(i: Int) -> Nat:\n    match i:\n        case nonneg(n):\n            return n\n", "case"),
        ("def f(i: Int) -> Nat:\n    return i\n", "has type Int but Nat is required"),
        ("def f(n: Nat) -> Int:\n    return n\n", "has type Nat but Int is required"),
        ("def f(n: Nat) -> Nat:\n    return -1\n", "has type Int but Nat is required"),
        ("def f(n: Nat, m: Nat) -> Nat:\n    return n - m\n", "use monus"),
        ("def f(b: Bool, i: Int) -> Int:\n    return i + b\n", "has type Bool but Nat"),
    ],
)
def test_misuse_is_rejected(tmp_path, source, message):
    rejects(tmp_path, IMPORT + source, message)


# -- linear arithmetic ---------------------------------------------------------------

@pytest.mark.parametrize(
    ("header", "arguments"),
    [
        ("i: Int, j: Int) -> Eq[i + j, j + i]", ""),
        ("i: Int, j: Int, k: Int) -> Eq[(i + j) + k, i + (j + k)]", ""),
        ("i: Int) -> Eq[i - i, 0]", ""),
        ("i: Int) -> Eq[-(-i), i]", ""),
        ("i: Int, j: Int) -> Eq[i - j, -(j - i)]", ""),
        ("i: Int, j: Int) -> Eq[3 * (i - j) + 2 * j, 3 * i - j]", ""),
        ("i: Int) -> Eq[i * -1, -i]", ""),
        ("i: Int) -> Eq[i * 1000, 1000 * i]", ""),
        ("i: Int) -> Eq[i - 1 < i, True]", ""),
        ("n: Nat) -> Eq[-1 < nonneg(n), True]", ""),
        ("i: Int, j: Int, p: Eq[i <= j, False]) -> Eq[j < i, True]", "p"),
        ("i: Int, j: Int, p: Eq[i < j, True]) -> Eq[i + 1 <= j, True]", "p"),
        ("i: Int, j: Int, p: Eq[i == j, True]) -> Eq[j, i]", "p"),
        ("i: Int, j: Int, p: Eq[i, j + 1]) -> Eq[i - 1 == j, True]", "p"),
        ("i: Int, j: Int, p: Eq[i <= j, True], q: Eq[j <= i, True]) -> Eq[i, j]", "p, q"),
        ("i: Int, p: Eq[i < -3, True], q: Eq[-3 < i, True]) -> Empty", "p, q"),
        ("i: Int, n: Nat, p: Eq[0 <= i and i < n, True]) -> Eq[-1 <= i - 1 and i - 1 < n, True]", "p"),
        (
            f"i: Int, j: Int, p: Eq[{MIN // 2} <= i and i <= {MAX // 2}, True], "
            f"q: Eq[{MIN // 2} <= j and j <= {MAX // 2}, True]) -> "
            f"Eq[{MIN} <= i + j and i + j <= {MAX}, True]",
            "p, q",
        ),
        (f"i: Int, p: Eq[i < {MAX}, True]) -> Eq[i + 1 <= {MAX}, True]", "p"),
        (f"i: Int, p: Eq[i <= 5, True]) -> Eq[i + {MAX} <= {MAX + 5}, True]", "p"),
        (f"i: Int, p: Eq[i <= 5, True]) -> Eq[{MIN} + i <= {MIN + 5}, True]", "p"),
        (f"n: Nat, p: Eq[n <= 5, True]) -> Eq[n + {MAX} <= {MAX + 5}, True]", "p"),
        ("n: Nat, p: Eq[n <= 5, True]) -> Eq[n * 1000 <= 5000, True]", "p"),
    ],
)
def test_linear_goals_are_proved(session, header, arguments):
    claim(session, header, arguments)


@pytest.mark.parametrize(
    ("header", "arguments", "message"),
    [
        ("i: Int) -> Eq[0 <= i, True]", "", "the facts allow i = -1$"),
        ("i: Int, j: Int) -> Eq[i - j <= i, True]", "", "the facts allow .*j = -1"),
        ("i: Int, j: Int, p: Eq[i <= j, True]) -> Eq[i < j, True]", "p", "the facts allow"),
        ("i: Int) -> Eq[i, -i]", "", "the facts allow i = "),
        (f"i: Int, p: Eq[i <= {MAX}, True]) -> Eq[i + 1 <= {MAX}, True]", "p", f"i = {MAX}$"),
        ("i: Int, j: Int, p: Eq[2 * i, 2 * j + 1]) -> Empty", "p", "needs whole numbers"),
        ("i: Int) -> Eq[0 <= i * i, True]", "", "does not prove"),
    ],
)
def test_other_goals_are_not(session, header, arguments, message):
    with pytest.raises(CheckError) as raised:
        claim(session, header, arguments)
    assert re.search(message, raised.value.message)
    assert session.kernel.idle


def test_agrees_with_trying_small_integers(session):
    """Whatever is proved holds for every small choice, and most truths are proved."""
    choose = random.Random(3)
    small = list(itertools.product(range(-9, 10), repeat=2))
    proved = truths = 0
    for index in range(40):
        def side():
            return choose.randint(-2, 2), choose.randint(-2, 2), choose.randint(-4, 4)

        def text(form):
            return f"{form[0]} * i + ({form[1]} * j - {form[2]})".replace("- -", "+ ")

        def holds(pair, i, j):
            left, right = (form[0] * i + form[1] * j - form[2] for form in pair)
            return left <= right

        fact, goal = (side(), side()), (side(), side())
        true = all(holds(goal, i, j) for i, j in small if holds(fact, i, j))
        if index % 2:  # a consequence by construction, so that some goals are true
            extra = choose.randint(0, 3)
            goal = (fact[0], (*fact[1][:2], fact[1][2] - extra))
            true = True
        source = (
            f"def claim(i: Int, j: Int, p: Eq[{text(fact[0])} <= {text(fact[1])}, True])"
            f" -> Eq[{text(goal[0])} <= {text(goal[1])}, True]:\n    return linear(p)\n"
        )
        truths += true
        try:
            session.check_source(f"random{index}", HEADER + IMPORT + source)
        except CheckError as error:
            assert "linear arithmetic does not prove" in error.message, error
            continue
        assert true, source
        proved += 1
    assert proved >= 20 and proved >= truths * 3 // 4


# -- the machine leaves large literals alone ---------------------------------------------

def test_a_large_literal_on_the_right_is_not_unfolded(tmp_path):
    check(
        tmp_path,
        f"""
def same(n: Nat) -> Eq[n + {MAX}, n + {MAX}]:
    return Refl()

def used(n: Nat, p: Eq[n, 2]) -> Eq[n + {MAX}, {MAX + 2}]:
    match p:
        case Refl():
            return Refl()
""",
    )
    rejects(tmp_path, f"def no(n: Nat) -> Eq[n + {MAX}, n + {MAX - 1}]:\n    return Refl()\n", "required", name="no")
