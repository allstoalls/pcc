"""Derive projections directly from a declaration in a variable context."""
from __future__ import annotations

from pcc.proof import rules_record_open as opened
from pcc.proof.prelude import Just, Nil, Nothing, Refl
from pcc.proof.rules_terms import ids
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, V
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_record_projection import PARAMS, TYPES

CLAIMS = '''
from pcc.proof.prelude import Both, Cons, Eq, Just, Nil, Pair, Refl
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_open import instantiate, neutral, project_open, rebuilt_typed, reconstruct, result, take
from pcc.proof.rules_record_projection import Projection
from pcc.proof.rules_terms import Sort, Subst, Term, Var, ids, subst
from pcc.proof.rules_typing import Fills, Typed
from pcc.proof.runtime import Nat


def under_parameters(outer: Terms, ps: Terms, ts: Terms, i: Nat, lt: Eq[i < width(ts), True]) -> Projection[
    scope(scope(outer, ps), ts), take(ts, ids), i, result(ps, ts, ids, i)
]:
    return neutral(outer, ps, ts, i, lt)


def after_substitution(
    outer: Terms, ctx: Terms, ps: Terms, ts: Terms, s: Subst, ok: Fills(scope(scope(outer, ps), ts), ctx, s),
    i: Nat, lt: Eq[i < width(ts), True],
) -> Projection[ctx, take(ts, s), i, result(ps, ts, s, i)]:
    return project_open(outer, ctx, ps, ts, s, ok, i, lt)


def uses(ps: Terms, ts: Terms, s: Subst, t: Term) -> Eq[instantiate(ps, ts, s, t), subst(s, t)]:
    return reconstruct(ps, ts, s, t)


def typed_use(
    outer: Terms, ctx: Terms, ps: Terms, ts: Terms, s: Subst, ok: Fills(scope(scope(outer, ps), ts), ctx, s),
    t: Term, a: Term, d: Typed[scope(scope(outer, ps), ts), t, a],
) -> Typed[ctx, instantiate(ps, ts, s, t), instantiate(ps, ts, s, a)]:
    return rebuilt_typed(outer, ctx, ps, ts, s, ok, t, a, d)


SIGMA: Terms = Cons(Sort(0), Cons(Var(0), Nil()))


def dependent_domain() -> Eq[result(Nil(), SIGMA, ids, 1), Just(Var(1))]:
    return Refl()


def second() -> Typed[scope(Nil(), SIGMA), Var(0), Var(1)]:
    match neutral(Nil(), Nil(), SIGMA, 1, Refl()):
        case Pair(_, Both(Refl(), Pair(_, Both(Refl(), d)))):
            return d
'''


def test_the_claims_hold():
    Session()._check_source("<open>", "open_fields", CLAIMS)


def test_all_parameters_and_fields_are_separate_in_the_fresh_context():
    assert opened.args(PARAMS, TYPES, ids) == row(V(5), V(4))
    assert opened.take(TYPES, ids) == row(V(3), V(2), V(1), V(0))
    for i, expected in enumerate((V(5), A(V(4), V(3)), S(0), V(1))):
        assert opened.result(PARAMS, TYPES, ids, i) == Just(expected)
        result = opened.neutral(Nil(), PARAMS, TYPES, i, Refl())
        assert result.witness == V(3 - i)
        assert result.proof.right.witness == expected
    assert opened.result(PARAMS, TYPES, ids, 4) == Nothing()


def test_reconstruction_keeps_free_variables_under_further_binders():
    body = L(N(), P(A(V(5), V(4)), V(8)))
    assert opened.instantiate(PARAMS, TYPES, ids, body) == body
    assert opened.reconstruct(PARAMS, TYPES, ids, body) == Refl()
