"""Closed terms reduce to values, and falsity has no proof, from normal forms."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_canonical, rules_decide
from pcc.proof.prelude import Inl, Nil
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import CheckError, Session
from tests.proof.test_decide import halting
from tests.proof.test_rules import A, L, P, S, V, terms_of_size


def climb(count):
    """A program that builds ``count`` universes and states the claims for them."""
    lines = [
        "from pcc.proof.prelude import Empty, Nil",
        "from pcc.proof.runtime import Fn, Level, Nat, Type",
        "from pcc.proof.rules_canonical import ClosedType, Function, function_so_high, nothing_proves_falsity, type_so_high",
        "from pcc.proof.rules_consistent import height, holds_nothing",
        "from pcc.proof.rules_fits import Small, larger",
        "from pcc.proof.rules_normal import Tower, ground, grown, taller, valid_height",
        "from pcc.proof.rules_terms import Prod, Sort, Term, Var",
        "from pcc.proof.rules_typing import Empty_, Typed",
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
        "def no_proof(",
        "    t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))],",
        f"    small: Small[larger(valid_height(Empty_()), height(Prod(Sort(0), Var(0)), d)), {count}],",
        ") -> Empty:",
        f"    return nothing_proves_falsity({count}, lambda k: lambda c: low_{count}(k, c), built_{count}(), t, d, small)",
        "def a_function(",
        "    t: Term, a: Term, b: Term, d: Typed[Nil(), t, Prod(a, b)],",
        f"    small: Small[larger(valid_height(Empty_()), height(Prod(a, b), d)), {count}],",
        ") -> Function[t]:",
        f"    return function_so_high({count}, lambda k: lambda c: low_{count}(k, c), built_{count}(), t, a, b, d, small)",
        "def a_type(",
        "    t: Term, n: Nat, d: Typed[Nil(), t, Sort(n)],",
        f"    small: Small[larger(valid_height(Empty_()), height(Sort(n), d)), {count}],",
        ") -> ClosedType[t]:",
        f"    return type_so_high({count}, lambda k: lambda c: low_{count}(k, c), built_{count}(), t, n, d, small)",
    ]
    return "\n".join(lines) + "\n"


def test_the_claims_hold_in_four_universes():
    Session()._check_source("<claims>", "claims", climb(4))


MUTANTS = {
    "a function type is a function": ("        case (Prod(_, _), NfProd(_, _)):\n            return ProdValue()", "        case (Prod(_, _), NfProd(_, _)):\n            return LamValue()"),
    "a function is a type": ("            return absurd(lam_no_type(x, y, n, d))", "            return ToUniverse(n, run)"),
    "a type with a member has none": (
        "def no_proof_that_halts(t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))], h: Halts[t]) -> Empty:",
        "def no_proof_that_halts(t: Term, d: Typed[Nil(), t, Prod(Sort(0), Sort(0))], h: Halts[t]) -> Empty:",
    ),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_claim_is_refused(name):
    old, new = MUTANTS[name]
    text = Path(rules_canonical.__file__).read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<mutant>", "mutant", text.replace(old, new))


# -- the proofs as programs --------------------------------------------------


def typed_closed(norm, term):
    """The least type of a closed term with its derivation and the proofs that both halt, or ``None``."""
    answer = rules_decide.decide(norm, Nil(), term, Empty_())
    if not isinstance(answer, rules_decide.Has):
        assert isinstance(answer, rules_decide.HasNone), f"{term}: {answer}"
        return None
    halts = norm(Nil())(term)(answer.type_)(Empty_())(answer.typed)
    assert isinstance(halts, Inl), f"{term}: {halts}"
    return answer, halts.left.left, halts.left.right.witness


def test_a_closed_function_is_found():
    """``(f : Sort(0) -> Sort(0)) -> f`` applied to the identity reduces to the identity."""
    term = A(L(P(S(0), S(0)), V(0)), L(S(0), V(0)))
    answer, halts, _ = typed_closed(halting(6), term)
    reduced = rules_canonical.canonical(term, answer.type_, answer.typed, halts)
    assert reduced.value == L(S(0), V(0)) and isinstance(reduced.is_, rules_canonical.LamValue)
    found = rules_canonical.closed_function(term, S(0), S(0), answer.typed, halts)
    assert (found.domain, found.body) == (S(0), V(0))


def test_every_small_closed_term_reduces_to_the_value_its_type_asks_for():
    norm, known = halting(6), {}
    functions = types = 0
    for size in (1, 3, 5):
        for term in terms_of_size(size, [S(0), S(1)], known):
            found = typed_closed(norm, term)
            if found is None:
                continue
            answer, halts, type_form = found
            value = rules_canonical.canonical(term, answer.type_, answer.typed, halts)
            if isinstance(type_form, type(P(S(0), S(0)))):
                assert isinstance(value.is_, rules_canonical.LamValue), term
                assert isinstance(rules_canonical.closed_function(term, type_form.domain, type_form.codomain, answer.typed, halts), rules_canonical.ToFunction)
                functions += 1
            else:
                assert isinstance(type_form, type(S(0))), term
                assert isinstance(value.is_, (rules_canonical.SortValue, rules_canonical.ProdValue)), term
                assert isinstance(rules_canonical.closed_type(term, type_form.level, answer.typed, halts), rules_canonical.ClosedType)
                types += 1
    assert functions > 10 and types > 10
