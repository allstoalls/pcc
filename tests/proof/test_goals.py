"""``...`` marks a value still to be written, and the checker says what it needs."""

from __future__ import annotations

import json

import pytest

from pcc.proof.__main__ import main
from pcc.proof.session import CheckError, Session
from tests.proof.support import HEADER_LINES, rejects, write_module


def goals_of(tmp_path, source):
    return rejects(tmp_path, source, "still to be written").goals


def test_every_place_of_a_function_is_reported(tmp_path):
    goals = goals_of(tmp_path, """
def joined(a: Bool, b: Nat, e: Eq[b, 0]) -> Eq[suc(b), 1]:
    match a:
        case True:
            return ...
        case False:
            return cong(lambda x: suc(x), ...)
""")
    first, second = goals
    assert [goal.line - HEADER_LINES for goal in goals] == [4, 6]
    assert first.type == "Eq(Nat, suc(b), 1)"
    assert first.names[0] == ("a", "Bool", "true")
    assert second.type == "Eq(Nat, b, 0)"
    assert second.fits == ("e",)


def test_names_that_fit(tmp_path):
    (goal,) = goals_of(tmp_path, """
def pick(a: Nat, b: Nat, e: Eq[a, b], f: Eq[b, a]) -> Eq[a, b]:
    return ...
""")
    assert goal.fits == ("e",)


def test_a_value_the_rest_decides(tmp_path):
    (goal,) = goals_of(tmp_path, """
def same(a: Nat, b: Nat) -> Exists[Nat, lambda n: Eq[n, suc(a)]]:
    return Pair(..., Refl())
""")
    assert goal.type == "Nat"
    assert goal.forced == "suc(a)"


def test_a_step_left_open_does_not_hide_the_next(tmp_path):
    first, second = goals_of(tmp_path, """
def chain(a: Nat, b: Nat, e: Eq[a, b]) -> Eq[suc(a), suc(b)]:
    step: Eq[b, a] = ...
    return ...
""")
    assert first.type == "Eq(Nat, b, a)"
    assert ("step", "Eq(Nat, b, a)", None) in second.names


def test_a_goal_in_a_call_whose_result_is_matched(tmp_path):
    (goal,) = goals_of(tmp_path, """
def flip(b: Bool, e: Eq[b, True]) -> Bool:
    return b

def use(b: Bool) -> Nat:
    match flip(b, ...):
        case True:
            return 1
        case False:
            return 0
""")
    assert goal.type == "Eq(Bool, b, true)"


@pytest.mark.parametrize("source, message", [
    ("def f(n: ...) -> Nat:\n    return n\n", "what belongs here is not known"),
    ("def f(n: Nat) -> Nat:\n    x = ...\n    return x\n", "what belongs here is not known"),
    ("def f(e: Eq[Nat, ...]) -> Nat:\n    return 0\n", "1 place is still to be written"),
    ("def f(n: Nat) -> Eq[n, 0]:\n    match n:\n        case 0:\n            return ...\n"
     "        case _:\n            return Refl()\n", "is required"),
])
def test_other_mistakes_are_still_reported(tmp_path, source, message):
    rejects(tmp_path, source, message)


def test_a_forced_place_is_not_accepted(tmp_path):
    """Knowing the only answer does not make the declaration checked."""
    path = write_module(tmp_path, "def one() -> Exists[Nat, lambda n: Eq[n, 1]]:\n    return Pair(..., Refl())\n")
    session = Session(roots=[str(tmp_path)])
    with pytest.raises(CheckError):
        session.check_file(str(path))
    assert "sample.one" not in session.kernel.sig.functions


def test_json(tmp_path, capsys):
    path = write_module(tmp_path, "def f(n: Nat) -> Eq[n, n]:\n    return ...\n")
    assert main(["check", "--json", str(path)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["path"] == str(path) and report["line"] == HEADER_LINES + 2
    assert report["goals"][0]["type"] == "Eq(Nat, n, n)"
    assert report["goals"][0]["names"] == [{"name": "n", "type": "Nat", "value": None}]
