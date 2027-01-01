"""Every typed term of the kernel's core has a normal form."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_normal as rules
from pcc.proof.session import CheckError, Session
from tests.proof.support import normal_form


def climb(count):
    """A program that builds ``count`` universes and gives a normal form to each typed term in them."""
    lines = [
        "from pcc.proof.prelude import And, Cons, List, Nil, Pair, Refl",
        "from pcc.proof.runtime import Fn, Level, Nat, Type",
        "from pcc.proof.rules_consistent import height, holds_nothing",
        "from pcc.proof.rules_fits import Small, larger",
        "from pcc.proof.rules_normal import Halts, Tower, first_part, ground, grown, halts_so_high, taller, valid_height",
        "from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, step_type",
        "from pcc.proof.rules_typing import (",
        "    Empty_, Here, More, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, There, Typed, Valid, step_typed,",
        ")",
        "def low_0(i: Nat, a: Term) -> Type:",
        "    return holds_nothing(i, a)",
        "def built_0() -> Tower[0, lambda i: lambda a: low_0(i, a)]:",
        "    return ground()",
    ]
    for n in range(count):
        lines += [
            f"def low_{n + 1}(i: Nat, a: Term) -> Type[{n + 1}]:",
            f"    return grown({n}, lambda k: lambda t: low_{n}(k, t), i, a)",
            f"def built_{n + 1}() -> Tower[{n + 1}, lambda i: lambda a: low_{n + 1}(i, a)]:",
            f"    return taller({n}, lambda k: lambda t: low_{n}(k, t), built_{n}())",
        ]
    lines += [
        "def halts(",
        "    ctx: List[Term], t: Term, a: Term, valid: Valid[ctx], d: Typed[ctx, t, a],",
        f"    small: Small[larger(valid_height(valid), height(a, d)), {count}],",
        ") -> And[Halts[t], Halts[a]]:",
        f"    return halts_so_high({count}, lambda k: lambda c: low_{count}(k, c), built_{count}(), ctx, t, a, valid, d, small)",
        "def form[t: Term](h: Halts[t]) -> Term:",
        "    match h:",
        "        case Pair(k, _):",
        "            return k",
    ]
    return "\n".join(lines) + "\n"


# A function applied to a type, alone and under a variable, a function whose
# written domain has a redex of its own, a function applied to a number, and a
# recursion over the number one under F : Num -> Sort 0, b : F zero and
# g : (m : Num) -> F m -> F (succ m).
TERMS = """
def applied() -> Typed[Nil(), App(Lam(Sort(1), Var(0)), Sort(0)), Sort(1)]:
    return OfApp(Sort(1), Sort(1), OfLam(Sort(1), 2, 2, OfSort(), OfSort(), OfVar(Here(Refl())), Refl()), OfSort(), Refl())
def found() -> Term:
    return form(first_part(halts(Nil(), App(Lam(Sort(1), Var(0)), Sort(0)), Sort(1), Empty_(), applied(), Refl())))
def under() -> Typed[Cons(Sort(0), Nil()), App(Lam(Sort(0), Var(0)), Var(0)), Sort(0)]:
    return OfApp(Sort(0), Sort(0), OfLam(Sort(0), 1, 1, OfSort(), OfSort(), OfVar(Here(Refl())), Refl()), OfVar(Here(Refl())), Refl())
def found_under() -> Term:
    return form(first_part(halts(
        Cons(Sort(0), Nil()), App(Lam(Sort(0), Var(0)), Var(0)), Sort(0), More(1, Empty_(), OfSort()), under(), Refl()
    )))
def domain() -> Typed[Nil(), Lam(App(Lam(Sort(1), Var(0)), Sort(0)), Var(0)), Prod(App(Lam(Sort(1), Var(0)), Sort(0)), App(Lam(Sort(1), Var(0)), Sort(0)))]:
    return OfLam(
        App(Lam(Sort(1), Var(0)), Sort(0)), 1, 1, applied(),
        OfApp(Sort(1), Sort(1), OfLam(Sort(1), 2, 2, OfSort(), OfSort(), OfVar(Here(Refl())), Refl()), OfSort(), Refl()),
        OfVar(Here(Refl())), Refl(),
    )
def found_domain() -> Term:
    return form(first_part(halts(
        Nil(), Lam(App(Lam(Sort(1), Var(0)), Sort(0)), Var(0)),
        Prod(App(Lam(Sort(1), Var(0)), Sort(0)), App(Lam(Sort(1), Var(0)), Sort(0))), Empty_(), domain(), Refl()
    )))
def found_type() -> Term:
    return form(second_part(halts(
        Nil(), Lam(App(Lam(Sort(1), Var(0)), Sort(0)), Var(0)),
        Prod(App(Lam(Sort(1), Var(0)), Sort(0)), App(Lam(Sort(1), Var(0)), Sort(0))), Empty_(), domain(), Refl()
    )))
def counted() -> Typed[Nil(), App(Lam(Num(), Succ(Var(0))), Succ(Zero())), Num()]:
    return OfApp(Num(), Num(), OfLam(Num(), 0, 0, OfNum(), OfNum(), OfSucc(OfVar(Here(Refl()))), Refl()), OfSucc(OfZero()), Refl())
def found_number() -> Term:
    return form(first_part(halts(Nil(), App(Lam(Num(), Succ(Var(0))), Succ(Zero())), Num(), Empty_(), counted(), Refl())))
def scope() -> List[Term]:
    return Cons(step_type(Var(1)), Cons(App(Var(0), Zero()), Cons(Prod(Num(), Sort(0)), Nil())))
def scoped() -> Valid[scope()]:
    return More(
        0, More(0, More(1, Empty_(), OfProd(0, 1, OfNum(), OfSort(), Refl())), OfApp(Num(), Sort(0), OfVar(Here(Refl())), OfZero(), Refl())),
        step_typed(
            Cons(App(Var(0), Zero()), Cons(Prod(Num(), Sort(0)), Nil())), Var(1), 0, OfVar(There(Prod(Num(), Sort(0)), Here(Refl()), Refl()))
        ),
    )
def recursion() -> Typed[scope(), Rec(Var(2), Var(1), Var(0), Succ(Zero())), App(Var(2), Succ(Zero()))]:
    return OfRec(
        0, Var(2), OfVar(There(Prod(Num(), Sort(0)), There(Prod(Num(), Sort(0)), Here(Refl()), Refl()), Refl())),
        OfVar(There(App(Var(1), Zero()), Here(Refl()), Refl())), OfVar(Here(Refl())), OfSucc(OfZero()), Refl(), Refl(),
    )
def found_recursion() -> Term:
    return form(first_part(halts(scope(), Rec(Var(2), Var(1), Var(0), Succ(Zero())), App(Var(2), Succ(Zero())), scoped(), recursion(), Refl())))
"""


def test_every_typed_term_halts_in_five_universes():
    Session()._check_source("<claims>", "claims", climb(5))


def test_the_proof_finds_the_normal_form():
    session = Session()
    text = climb(3).replace("from pcc.proof.rules_consistent import height, ", "from pcc.proof.rules_consistent import second_part, height, ")
    session._check_source("<claims>", "claims", text + TERMS)
    assert normal_form(session, "claims", "found") == "Sort(0)"
    assert normal_form(session, "claims", "found_under") == "Var(0)"
    assert normal_form(session, "claims", "found_domain") == "Lam(Sort(0), Var(0))"
    assert normal_form(session, "claims", "found_type") == "Prod(Sort(0), Sort(0))"
    assert normal_form(session, "claims", "found_number") == "Succ(Succ(Zero))"
    # the recursion over one is the step applied to zero and to the first case
    assert normal_form(session, "claims", "found_recursion") == "App(App(Var(0), Zero), Var(1))"


def test_a_universe_needs_a_larger_one_to_be_read():
    text = climb(2).replace("Type[2]", "Type[1]")
    with pytest.raises(CheckError):
        Session()._check_source("<claims>", "claims", text)


def test_a_term_higher_than_the_universes_is_not_covered():
    text = climb(2) + TERMS.split("def found_under")[0]
    with pytest.raises(CheckError):
        Session()._check_source("<claims>", "claims", text)


MUTANTS = {
    "an applied function is neutral": ("    fn: Neutral[f]", "    fn: Normal[f]"),
    "the members of a neutral type need not halt": (
        "    there: Pi[Term, lambda t: Fn[P(t), Stuck[t]]]", "    there: Pi[Term, lambda t: Fn[P(t), Unit]]",
    ),
    "a universe holds itself": ("sort: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Less[i, j], ", "sort: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Small[i, j], "),
    "a type in a universe need not halt": (
        "    halts: Pi[Nat, lambda i: Fn[Less[i, n], Pi[Term, lambda a: Fn[low(i)(a), Halts[a]]]]]",
        "    halts: Pi[Nat, lambda i: Fn[Less[i, n], Pi[Term, lambda a: Fn[low(i)(a), Unit]]]]",
    ),
    "the members of the type of numbers need not halt": (
        "    is_: Alike[a, Num()]\n    there: Pi[Term, lambda t: Fn[P(t), Counts[t]]]",
        "    is_: Alike[a, Num()]\n    there: Pi[Term, lambda t: Fn[P(t), Unit]]",
    ),
    "what follows anything is a number": ("    counts: Counts[before]", "    counts: Unit"),
    "a recursion over a numeral waits": ("    number: Neutral[n]", "    number: Normal[n]"),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_reading_is_refused(name):
    old, new = MUTANTS[name]
    text = Path(rules.__file__).read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<mutant>", "mutant", text.replace(old, new))
