"""Settling the index equations of a match, and the proof that it is right."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from pcc.proof import unify as rules
from pcc.proof.kernel import CLASH, OK, STUCK, Context, Kernel
from pcc.proof.machine import VCon, VNeutral, var
from pcc.proof.session import CheckError, Session
from pcc.proof.terms import Const, Pi, Sort, Var
from tests.proof.support import check, rejects

#: What the answers mean, written without the definitions of the proof.
CLAIMS = """
from pcc.proof.prelude import And, Both, Empty, Eq, Exists, Pair
from pcc.proof.runtime import Fn, Nat, Pi, Type
from pcc.proof.unify import (
    Clash, Defs, Env, Equation, Meets, NoEquations, Pattern, Solved, What, fill, fill_meets, fill_same, unify, value,
)
from pcc.proof.unify import Answer


def told(p: Pattern, q: Pattern, a: Answer[Equation(p, q, NoEquations())]) -> Type:
    match a:
        case Clash(_):
            return Pi[What, lambda what: Pi[Env, lambda env: Fn[Eq[value(what, env, p), value(what, env, q)], Empty]]]
        case Solved(defs, _, _, _, _):
            return Pi[What, lambda what: Pi[Env, lambda env: And[
                Eq[value(what, lambda y: fill(what, defs, env, y), p), value(what, lambda y: fill(what, defs, env, y), q)],
                Fn[Eq[value(what, env, p), value(what, env, q)], Pi[Nat, lambda y: Eq[fill(what, defs, env, y), env(y)]]],
            ]]]
        case _:
            return Eq[0, 0]


def first_of[A: Type, B: Type](both: And[A, B]) -> A:
    match both:
        case Both(a, _):
            return a


def holds(p: Pattern, q: Pattern, a: Answer[Equation(p, q, NoEquations())]) -> told(p, q, a):
    match a:
        case Clash(never):
            return lambda what: lambda env: lambda e: never(what)(env)(Both(e, Tt()))
        case Solved(defs, gives, enough, _, ordered):
            return lambda what: lambda env: Both(
                first_of(enough(what)(lambda y: fill(what, defs, env, y))(fill_meets(what, defs, ordered, env))),
                lambda e: lambda y: fill_same(what, defs, env, gives(what)(env)(Both(e, Tt())), y),
            )
        case _:
            return Refl()


def unify_is_right(fuel: Nat, p: Pattern, q: Pattern) -> told(p, q, unify(fuel, Equation(p, q, NoEquations()))):
    return holds(p, q, unify(fuel, Equation(p, q, NoEquations())))
""".replace("Exists, Pair", "Refl, Tt")


def test_the_claim_holds():
    Session()._check_source("<claims>", "claims", CLAIMS)


MUTANTS = {
    "a hidden occurrence is a cycle": ("                case Rigid(_):\n                    return Hidden()\n", "                case Rigid(i):\n                    return Rigid(i)\n"),
    "an occurrence is overlooked": ("                case (_, Rigid(i)):\n                    return Rigid(Inr(i))\n", "                case (Absent(a), Rigid(_)):\n                    return Absent(Both(a, Tt()))\n"),
    "different lengths agree": ("        case (NoParts(), Part(q, qs1)):\n            return Uneven(lambda what: lambda env: lambda e: uneven_left(what, env, q, qs1, e))", "        case (NoParts(), Part(q, qs1)):\n            return pair_up(NoParts(), qs1, rest)"),
    "the rest keeps the variable": ("unify(fuel - 1, put_all(x, Hole(y), rest))", "unify(fuel - 1, rest)"),
    "computed parts must agree": ("                case Just(e):\n                    return equal_computed(k, j, ps, qs, rest, e, unify(fuel - 1, rest))\n                case Nothing():\n                    return Stuck()", "                case Just(e):\n                    return equal_computed(k, j, ps, qs, rest, e, unify(fuel - 1, rest))\n                case Nothing():\n                    return Clash(lambda what: lambda env: lambda s: rest_solves(what, env, Other(k, ps), Other(j, qs), rest, s))"),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_step_is_refused(name):
    old, new = MUTANTS[name]
    text = Path(rules.__file__).read_text("utf-8")
    assert text.count(old) == 1
    Session()._check_source("<whole>", "whole", text)
    with pytest.raises(CheckError):
        Session()._check_source("<mutant>", "mutant", text.replace(old, new))


# -- the kernel gives the same answers ---------------------------------------

ARITIES = {"tip": 0, "one": 1, "two": 2, "duo": 2}
NAMES = list(ARITIES)
VARIABLES = 4


def kernel_with_trees():
    kernel = Kernel()
    constructors = []
    for name, arity in ARITIES.items():
        type_term = Const("T")
        for _ in range(arity):
            type_term = Pi("_", Const("T"), type_term)
        constructors.append((name, type_term))
    kernel.add_data("T", 0, Sort(0), constructors)
    ctx = Context()
    for term in [Const("T")] * VARIABLES + [Pi("_", Const("T"), Const("T"))]:
        ctx = ctx.extend("x", kernel.machine(ctx).evaluate(term, ctx.env()))
    return kernel, ctx


def a_pattern(chance, depth):
    kind = chance.random()
    if depth == 0 or kind < 0.35:
        return chance.randrange(VARIABLES)
    if kind < 0.45:
        return ("f", (a_pattern(chance, depth - 1),))
    name = chance.choice(NAMES)
    return (name, tuple(a_pattern(chance, depth - 1) for _ in range(ARITIES[name])))


def as_value(machine, p):
    if isinstance(p, int):
        return var(p)
    name, args = p
    values = tuple(as_value(machine, arg) for arg in args)
    return machine.apply(var(VARIABLES), values[0]) if name == "f" else VCon(name, values)


def as_pattern(p):
    if isinstance(p, int):
        return rules.Hole(p)
    name, args = p
    parts = rules.NoParts()
    for arg in reversed(args):
        parts = rules.Part(as_pattern(arg), parts)
    return rules.Other(0, parts) if name == "f" else rules.Made(NAMES.index(name), parts)


def written_out(p, given):
    """``p`` as plain tuples, with the variables in ``given`` replaced."""
    if isinstance(p, rules.Hole):
        return written_out(given[p.x], given) if p.x in given else p.x
    parts, rest = [], p.parts
    while isinstance(rest, rules.Part):
        parts.append(written_out(rest.p, given))
        rest = rest.rest
    return ("f" if isinstance(p, rules.Other) else NAMES[p.c], tuple(parts))


def read_back(machine, value):
    value = machine.force(value)
    if isinstance(value, VCon):
        return (value.name, tuple(read_back(machine, arg) for arg in value.args))
    assert isinstance(value, VNeutral)
    if value.head.level == VARIABLES:
        return ("f", tuple(read_back(machine, arg) for arg in value.spine))
    return value.head.level


@pytest.mark.parametrize("seed", range(4))
def test_the_kernel_answers_the_same(seed):
    chance = random.Random(seed)
    kernel, ctx = kernel_with_trees()
    tree = ctx.types[0]
    seen = {OK: 0, CLASH: 0, STUCK: 0}
    for _ in range(400):
        left, right = a_pattern(chance, 3), a_pattern(chance, 3)
        machine = kernel.machine(ctx)
        status, after = kernel.unify(ctx, as_value(machine, left), as_value(machine, right), tree)
        answer = rules.unify(200, rules.Equation(as_pattern(left), as_pattern(right), rules.NoEquations()))
        seen[status] += 1
        if status == STUCK:
            # The kernel gives up on a cycle that also has a hidden occurrence.
            assert not isinstance(answer, rules.Solved), (left, right)
        elif status == CLASH:
            assert isinstance(answer, rules.Clash), (left, right)
        else:
            assert isinstance(answer, rules.Solved), (left, right)
            given, defs = {}, answer.defs
            while isinstance(defs, rules.Def):
                given[defs.x] = defs.p
                defs = defs.rest
            solved = kernel.machine(after)
            assert [read_back(solved, var(x)) for x in range(VARIABLES)] == [
                written_out(rules.Hole(x), given) for x in range(VARIABLES)
            ]
    assert min(seen.values()) > 10, seen


def test_a_case_is_left_out_only_with_a_proof(monkeypatch, tmp_path):
    source = """
class Fin[n: Nat](Data):
    pass

@dataclass(frozen=True)
class Top[n: Nat](Fin[suc(n)]):
    pass

def none(x: Fin[0]) -> Empty:
    return impossible(x)
"""
    check(tmp_path, source)
    monkeypatch.setattr(rules, "unify", lambda fuel, eqs: rules.Stuck())
    rejects(tmp_path, source, "cannot decide whether|not impossible")


def test_large_numerals_are_told_apart(tmp_path):
    check(tmp_path, """
def apart(e: Eq[100000, 100001]) -> Empty:
    return impossible(e)
""")
