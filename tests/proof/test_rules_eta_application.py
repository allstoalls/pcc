"""Application of a function expecting an unexpanded family index."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_check, rules_eta_application as example, rules_quick
from pcc.proof.prelude import Inl, Just, Nothing, Refl
from pcc.proof.rules_decide import Has, HasNone, decide, in_universes
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_typing import OfApp
from pcc.proof.session import CheckError, Session
from tests.proof.test_rules import A, L, N, P, S, V, Pair
from tests.proof.test_rules_decide_total import tower_at


def test_checked_example_and_control():
    for ctx, valid, expected in (
        (example.CONTEXT, example.context(), Just(V(4))),
        (example.CONTROL, example.control(), Nothing()),
    ):
        result = rules_check.infer(0, ctx, example.TERM, valid)
        assert rules_quick.kind(result) == rules_quick.type_of(0, ctx, example.TERM) == expected
    assert isinstance(example.application(), OfApp)
    assert example.inferred() == example.different_index() == Refl()


def test_changing_the_claimed_expansion_to_identity_is_refused():
    text = Path(example.__file__).read_text()
    expansion = "Lam(Var(2), App(Var(1), Var(0)))"
    assert text.count(expansion) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong index>", "wrong_index", text.replace(expansion, "Lam(Var(2), Var(0))"))


@pytest.mark.parametrize("i, j, accepted", [(0, 0, True), (0, 1, True), (1, 0, False)])
def test_eta_in_the_product_domain_with_universe_growth_only_in_the_result(i, j, accepted):
    # Q : (Num -> Num) -> Sort 0, f : Num -> Num, q : Q f -> Sort i,
    # g : (Q (lambda x: f x) -> Sort j) -> Num.
    domain = A(V(2), L(N(), A(V(2), V(0))))
    pair = Pair(P(P(N(), N()), S(0)), P(N(), N()), P(A(V(1), V(0)), S(i)), P(P(domain, S(j)), N()))
    term = A(V(0), V(1))
    assert pair.compare(term) == accepted
    assert rules_quick.type_of(0, pair.model, term) == (Just(N()) if accepted else Nothing())
    n = bound(pair.valid, term)
    norm = in_universes(n, None, tower_at(n))
    answer = decide(norm, pair.model, term, pair.valid)
    if accepted:
        assert isinstance(answer, Has) and answer.type_ == N()
        halting = norm(pair.model)(term)(N())(pair.valid)(answer.typed)
        assert isinstance(halting, Inl) and halting.left.left.witness == term
    else:
        assert isinstance(answer, HasNone)
