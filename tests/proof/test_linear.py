"""``linear(...)``: proofs by linear arithmetic, searched outside the kernel."""

from __future__ import annotations

import importlib.util
import itertools
import random
from fractions import Fraction

import pytest

from pcc.proof import recheck
from pcc.proof.certificate import certificate_lines
from pcc.proof.linear_search import solve
from pcc.proof.session import CheckError, Session
from tests.proof.support import HEADER, check, rejects, write_module

IMPORT = "from pcc.proof.runtime import linear\n\n"


def accepted(tmp_path, *functions):
    check(tmp_path, IMPORT + "\n".join(functions))


@pytest.mark.parametrize(
    ("header", "arguments"),
    [
        ("a: Nat, b: Nat) -> Eq[a + b, b + a]", ""),
        ("a: Nat, b: Nat, c: Nat) -> Eq[a + (b + c) + 3, suc(c) + a + (2 + b)]", ""),
        ("a: Nat, b: Nat) -> Eq[2 * (a + b), a + 2 * b + a]", ""),
        ("a: Nat, b: Nat) -> Eq[a <= a + b, True]", ""),
        ("a: Nat) -> Eq[a < a, False]", ""),
        ("a: Nat, b: Nat) -> Eq[a + b < a, False]", ""),
        ("a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True], q: Eq[b < c, True]) -> Eq[a < c, True]", "p, q"),
        ("a: Nat, b: Nat, p: Eq[a <= b, False]) -> Eq[b < a, True]", "p"),
        ("a: Nat, b: Nat, p: Eq[a < b, False]) -> Eq[b <= a, True]", "p"),
        ("a: Nat, b: Nat, p: Eq[a <= b, True], q: Eq[b <= a, True]) -> Eq[a, b]", "p, q"),
        ("a: Nat, b: Nat, p: Eq[2 * a <= 2 * b + 1, True]) -> Eq[a <= b, True]", "p"),
        ("a: Nat, b: Nat, p: Eq[a == b, True]) -> Eq[b + 1, a + 1]", "p"),
        ("a: Nat, b: Nat, p: Eq[a, b]) -> Eq[a == b, True]", "p"),
        ("a: Nat, b: Nat, p: Eq[a <= 3 and b <= 4, True]) -> Eq[a + b <= 7, True]", "p"),
        ("a: Nat, b: Nat, p: Eq[True, a <= b]) -> Eq[True, a <= b + 1]", "p"),
        ("a: Nat, b: Nat, p: Eq[not (a <= b), True]) -> Eq[not (b < a), False]", "p"),
        ("a: Nat, p: And[Eq[a <= 3, True], Eq[5 <= a, True]]) -> Empty", "p"),
        ("a: Nat, p: Eq[a < 0, True]) -> Eq[a, 17]", "p"),
        ("a: Nat, p: Eq[a, 3]) -> Eq[a <= 5 and 2 <= a, True]", "p"),
        ("f: Fn[Nat, Nat], a: Nat, p: Eq[f(a) <= 3, True]) -> Eq[f(a) + a <= a + 3, True]", "p"),
        (
            "n: Nat, h: Nat, acc: Nat, top: Nat, p: Eq[acc + 7 * (n + 1) <= top, True], "
            "q: Eq[h <= 7, True]) -> Eq[acc + h + 7 * n <= top, True]",
            "p, q",
        ),
        (
            "a: Nat, b: Nat, p: Eq[a <= 4611686018427387903, True], "
            "q: Eq[b <= 4611686018427387903, True]) -> Eq[a + b <= 9223372036854775807, True]",
            "p, q",
        ),
    ],
)
def test_linear_goals_are_proved(tmp_path, header, arguments):
    accepted(tmp_path, f"def claim({header}:\n    return linear({arguments})\n")


@pytest.mark.parametrize(
    ("header", "arguments", "message"),
    [
        ("a: Nat, b: Nat) -> Eq[a <= b, True]", "", "the facts allow a = 1, b = 0"),
        ("a: Nat, b: Nat, p: Eq[a <= b, True]) -> Eq[a < b, True]", "p", "the facts allow"),
        ("a: Nat) -> Eq[a, a + 1]", "", "does not prove"),
        ("a: Nat, p: Eq[a <= 3, True]) -> Empty", "p", "the facts allow a = 0"),
        ("a: Nat, b: Nat, p: Eq[2 * a, 2 * b + 1]) -> Empty", "p", "needs whole numbers"),
        ("a: Nat, b: Nat, p: Eq[a == b, False]) -> Eq[a < b, True]", "p", "not used: Eq"),
        ("a: Nat, b: Nat) -> Eq[a * b, b * a]", "", "does not prove"),
        ("a: Bool) -> Eq[a, True]", "", "not a comparison of numbers"),
        ("a: Nat) -> Nat", "", "not a statement of linear arithmetic"),
        ("a: Nat, b: Nat, p: Eq[a <= b, True]) -> Eq[a <= b, True]", "", "the facts allow"),
        (") -> Eq[3 <= 2, True]", "", "false as it stands"),
    ],
)
def test_other_goals_are_not(tmp_path, header, arguments, message):
    rejects(tmp_path, IMPORT + f"def claim({header}:\n    return linear({arguments})\n", message)


def test_the_type_must_be_known(tmp_path):
    rejects(tmp_path, IMPORT + "def f(n: Nat) -> Nat:\n    p = linear()\n    return n\n", "not known here")


def test_a_wrong_certificate_does_not_pass_the_kernel(tmp_path, monkeypatch):
    """The search is not trusted: multipliers it makes up are refused."""
    import pcc.proof.linear_search as search

    path = write_module(
        tmp_path, IMPORT + "def claim(a: Nat, b: Nat) -> Eq[a <= b, True]:\n    return linear()\n"
    )
    monkeypatch.setattr(search.LinearProof, "multipliers", lambda self, facts: [1] * len(facts))
    with pytest.raises(CheckError, match="has type|is required"):
        Session().check_file(str(path))


def test_the_checker_itself_cannot_be_fooled_by_hand(tmp_path):
    rejects(
        tmp_path,
        """
from pcc.proof.linear import Atom, Fact, Le, Number, refute

def boom(a: Nat) -> Empty:
    return refute(Cons(Le(1, Atom(0), Number(3)), Nil()), Cons(a, Nil()), Refl(), Both(Refl(), Tt()))
""",
        "is required",
    )


def test_the_proof_runs_as_an_ordinary_value(tmp_path):
    accepted(tmp_path, "def swap(a: Nat, b: Nat) -> Eq[a + b, b + a]:\n    return linear()\n")
    spec = importlib.util.spec_from_file_location("linear_sample", tmp_path / "sample.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.swap(2, 3) == module.Refl()


def test_the_search_answers_with_evidence_either_way():
    """A solution satisfies every row; multipliers show there is none."""
    choose = random.Random(11)
    found = {True: 0, False: 0}
    for _ in range(400):
        width, height = choose.randint(1, 4), choose.randint(1, 5)
        rows = [[choose.randint(-4, 4) for _ in range(width)] for _ in range(height)]
        bounds = [choose.randint(-6, 6) for _ in range(height)]
        solution, multipliers = solve(rows, bounds, width)
        found[multipliers is None] += 1
        if multipliers is None:
            assert all(value >= 0 for value in solution)
            for row, bound in zip(rows, bounds):
                assert sum(a * x for a, x in zip(row, solution)) <= bound
        else:
            assert all(value >= 0 for value in multipliers)
            for column in range(width):
                assert sum(y * row[column] for y, row in zip(multipliers, rows)) >= 0
            assert sum((y * b for y, b in zip(multipliers, bounds)), Fraction(0)) < 0
    assert min(found.values()) > 50


def test_agrees_with_trying_small_numbers():
    """Whatever is proved holds for every small choice, and most truths are proved."""
    choose = random.Random(5)
    source = [HEADER + IMPORT]
    claims = []
    for index in range(40):
        def side():
            return choose.randint(0, 3), choose.randint(0, 3), choose.randint(0, 4)

        def text(form):
            return f"{form[0]} * a + ({form[1]} * b + {form[2]})"

        fact, goal = (side(), side()), (side(), side())

        def holds(pair, a, b):
            left, right = (form[0] * a + form[1] * b + form[2] for form in pair)
            return left <= right

        true = all(
            holds(goal, a, b) for a, b in itertools.product(range(12), repeat=2) if holds(fact, a, b)
        )
        claims.append((index, true))
        source.append(
            f"def claim{index}(a: Nat, b: Nat, p: Eq[{text(fact[0])} <= {text(fact[1])}, True])"
            f" -> Eq[{text(goal[0])} <= {text(goal[1])}, True]:\n    return linear(p)\n"
        )
    session = Session()
    proved = 0
    for index, true in claims:
        try:
            session.check_source(f"claim{index}", source[0] + source[index + 1])
        except CheckError as error:
            assert "linear arithmetic does not prove" in error.message, error
            continue
        assert true, source[index + 1]
        proved += 1
    assert proved >= sum(true for _, true in claims) * 3 // 4


def test_the_step_of_a_bounded_loop_is_one_line(tmp_path):
    """``bounded_loop.next_budget`` needs five lemmas for the same statement."""
    accepted(
        tmp_path,
        """
def next_budget(
    fuel: Nat, acc: Nat, step: Nat, h: Nat, top: Nat,
    bounded: Eq[step <= h, True], budget: Eq[acc + h * suc(fuel) <= top, True],
) -> Eq[acc + step + h * fuel <= top, True]:
    return linear(bounded, budget)

def counter_fits(
    i: Nat, n: Nat, limit: Nat, top: Nat,
    go: Eq[i < n, True], called: Eq[n <= limit, True], fits: Eq[limit <= top, True],
) -> Eq[i + 1 <= top, True]:
    return linear(go, called, fits)

def release_keeps_the_count(
    count: Nat, owned: Nat, internal: Nat,
    exact: Eq[count, owned + internal], held: Eq[1 <= owned, True],
) -> Eq[internal < count, True]:
    return linear(exact, held)
""",
    )


def test_facts_that_are_not_needed_stay_out_of_the_proof(tmp_path):
    names = [f"x{index}" for index in range(12)]
    facts = [f"h{index}: Eq[{name} <= {index}, True]" for index, name in enumerate(names)]
    arguments = ", ".join(f"h{index}" for index in range(12))
    path = write_module(
        tmp_path,
        IMPORT
        + f"def claim({', '.join(name + ': Nat' for name in names)}, {', '.join(facts)})"
        + f" -> Eq[x3 + x4 <= 7, True]:\n    return linear({arguments})\n",
    )
    session = Session()
    session.check_file(str(path))
    body = session.kernel.sig.functions["sample.claim"].tree.body
    # Two facts, each in the list the check reads and in shorter tails of it.
    everything = repr(body).count("pcc.proof.linear.Le'")
    assert everything == 3


LARGE_NUMBERS = """
def capped(n: Nat) -> Nat:
    return 0 if 2147483647 < n else n

def above(n: Nat, few: Eq[n <= 2147483647, True]) -> Eq[2147483647 < n, False]:
    return linear(few)

def other[A: Type, c: Bool, yes: A, no: A, end: A](e: Eq[c, False], rest: Eq[no, end]) -> Eq[yes if c else no, end]:
    match e:
        case Refl():
            return rest

def kept(n: Nat, few: Eq[n <= 2147483647, True]) -> Eq[capped(n), n]:
    return other(above(n, few), Refl())

def next_kept(n: Nat, few: Eq[suc(n) <= 2147483647, True]) -> Eq[capped(suc(n)), suc(n)]:
    return other(above(suc(n), few), Refl())

def far(p: Nat, few: Eq[suc(p) <= 100000, True], e: Eq[p, 2147483647]) -> Eq[True, False]:
    return linear(few, e)

def last(few: Eq[2147483646 <= 2147483647, True]) -> Eq[2147483647 < 2147483646, False]:
    return above(2147483646, few)
"""


def test_proofs_about_large_numbers_are_not_run(tmp_path):
    # Their proofs go through a number one unit at a time. Checking them must
    # not, neither here nor in the second checker.
    path = write_module(tmp_path, IMPORT + LARGE_NUMBERS)
    session = Session()
    session.check_file(str(path))
    reader = recheck.recheck(certificate_lines(session.kernel))
    assert "sample.next_kept" in reader.checker.functions


def test_a_wrong_claim_about_a_large_number_is_rejected(tmp_path):
    rejects(
        tmp_path,
        IMPORT
        + "def above(n: Nat, few: Eq[n <= 2147483648, True]) -> Eq[2147483647 < n, False]:\n"
        + "    return linear(few)\n",
        "linear arithmetic does not prove",
    )
