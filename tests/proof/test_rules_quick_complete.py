"""Normal forms and completeness of quick inference."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_quick_complete as quick
from pcc.proof.prelude import Just, Nil, Nothing, Refl
from pcc.proof.rules_decide import Has, HasNone, decide, in_universes
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_quick import type_of
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import CheckError, Session
from tests.proof.test_rules import A, L, N, P, R, S, Su, V, Z, Pair
from tests.proof.test_rules_decide_total import tower_at
from tests.proof.test_rules_quick import member

CLAIMS = '''
from pcc.proof.prelude import Empty, Eq, Exists, Just, List, Nothing, Unit
from pcc.proof.rules_check import settle
from pcc.proof.rules_decide import Answer, Declined, Has, HasNone, Norm, decide, in_universes
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_fits import Fits, Small
from pcc.proof.rules_normal import Normal, Tower
from pcc.proof.rules_quick import does_fit, type_of
from pcc.proof.rules_quick_complete import complete, normal_fits_yes, rounds, settle_enough, tower_complete, yes_fits
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type


def enough_rounds(t: Term, k: Term, run: Pars[t, k], normal: Normal[k], fuel: Nat, ok: Small[rounds(run), fuel]) -> Eq[settle(fuel, t), k]:
    return settle_enough(t, k, run, normal, fuel, ok)


def accepts_normal(k: Term, j: Term, hk: Normal[k], hj: Normal[j], fits: Fits[k, j]) -> Eq[does_fit(k, j), True]:
    return normal_fits_yes(k, j, hk, hj, fits)


def accepts_only_fits(k: Term, j: Term, yes: Eq[does_fit(k, j), True]) -> Fits[k, j]:
    return yes_fits(k, j, yes)


def Result[X: Type](ctx: List[Term], t: Term, refusal: Type, answer: Answer[X, ctx, t]) -> Type:
    match answer:
        case Has(p, _, _):
            return Exists[Nat, lambda n: Pi[Nat, lambda fuel: Fn[Small[n, fuel], Eq[type_of(fuel, ctx, t), Just(p)]]]]
        case HasNone(_):
            return Pi[Nat, lambda fuel: Eq[type_of(fuel, ctx, t), Nothing()]]
        case Declined(_):
            return refusal


def every_decision[X: Type](norm: Norm[X], ctx: List[Term], t: Term, valid: Valid[ctx]) -> Result(ctx, t, Unit, decide(norm, ctx, t, valid)):
    match complete(norm, ctx, t, valid), decide(norm, ctx, t, valid):
        case (witness, Has(_, _, _)):
            return witness
        case (never, HasNone(_)):
            return never
        case (skip, Declined(_)):
            return skip


def every_input_below_the_tower[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, valid: Valid[ctx], ok: Small[bound(valid, t), n],
) -> Result(ctx, t, Empty, decide(in_universes(n, low, tower), ctx, t, valid)):
    match tower_complete(n, low, tower, ctx, t, valid, ok), decide(in_universes(n, low, tower), ctx, t, valid):
        case (witness, Has(_, _, _)):
            return witness
        case (never, HasNone(_)):
            return never
        case (bad, Declined(_)):
            return bad
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_a_parallel_step_cannot_cost_zero_rounds():
    text = Path(quick.__file__).read_text("utf-8")
    old = "return suc(rounds(tail))"
    assert text.count(old) == 1
    with pytest.raises(CheckError, match="impossible|possible|constructor"):
        Session()._check_source("<mutant>", "mutant", text.replace(old, "return rounds(tail)"))


@pytest.mark.parametrize("term", [
    member(2),
    A(L(S(1), V(0)), S(0)),
    R(L(N(), N()), Z(), L(N(), L(N(), Su(V(0)))), Su(Z())),
    A(S(0), S(0)),
    V(0),
])
def test_doubled_rounds_beside_the_decision(term):
    n = bound(Empty_(), term)
    tower = tower_at(n)
    answer = decide(in_universes(n, None, tower), Nil(), term, Empty_())
    result = quick.tower_complete(n, None, tower, Nil(), term, Empty_(), small_same(n))
    if isinstance(answer, HasNone):
        for fuel in (0, 1, 2, 4, 8, 16):
            assert type_of(fuel, Nil(), term) == Nothing()
            assert result(fuel) == Refl()
        return
    assert isinstance(answer, Has)
    fuel = 1
    while fuel < result.witness:
        type_of(fuel, Nil(), term)
        fuel *= 2
    for budget in (result.witness, fuel, 2 * fuel):
        assert type_of(budget, Nil(), term) == Just(answer.type_)
    assert result.proof(result.witness)(small_same(result.witness)) == Refl()


def test_a_small_budget_can_miss_a_type():
    term = member(2)
    assert type_of(2, Nil(), term) == Nothing()
    assert isinstance(type_of(8, Nil(), term), Just)


@pytest.mark.parametrize("index, accepted", [(L(V(2), A(V(1), V(0))), True), (L(V(2), V(0)), False)])
def test_eta_in_the_decision_and_the_quick_answer(index, accepted):
    pair = Pair(S(0), P(P(V(0), V(1)), S(0)), P(V(1), V(2)), A(V(1), index), P(A(V(2), V(1)), V(4)))
    ctx, term = pair.model, A(V(0), V(1))
    n = bound(pair.valid, term)
    tower = tower_at(n)
    answer = decide(in_universes(n, None, tower), ctx, term, pair.valid)
    result = quick.tower_complete(n, None, tower, ctx, term, pair.valid, small_same(n))
    if accepted:
        assert isinstance(answer, Has) and answer.type_ == V(4)
        assert type_of(result.witness, ctx, term) == Just(V(4))
        assert result.proof(result.witness)(small_same(result.witness)) == Refl()
    else:
        assert isinstance(answer, HasNone)
        for fuel in (0, 2, 8):
            assert type_of(fuel, ctx, term) == Nothing()
            assert result(fuel) == Refl()
