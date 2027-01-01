"""Opening generic record fields after substituting actual arguments."""
from __future__ import annotations

from pcc.proof import rules_record_specialize as spec
from pcc.proof.prelude import Just, Nil, Refl
from pcc.proof.rules_record import bind, scope, variables
from pcc.proof.rules_record_check import check_fields, check_scope
from pcc.proof.rules_record_open import args, take
from pcc.proof.rules_terms import ids
from pcc.proof.rules_typing import Empty_, More
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, S, V
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_record_projection import ARGS, PARAMS, TYPES

CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.rules_record import Supplied, Terms, scope
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_open import args, instantiate, result, take
from pcc.proof.rules_record_projection import Projection
from pcc.proof.rules_record_specialize import actual, fresh, instance, lift, opened, projection, raised, rebuild, valid_instance
from pcc.proof.rules_terms import Subst, Term, ids
from pcc.proof.rules_typing import Fills, Typed, Valid
from pcc.proof.runtime import Nat


def all_parameters(s: Subst, ps: Terms, ts: Terms, xs: Terms, n: Eq[width(xs), width(ps)]) -> Eq[
    args(ps, ts, lambda i: instance(s, xs, ts, i)), raised(ts, xs)
]:
    return actual(s, ps, ts, xs, n)


def no_capture(s: Subst, ts: Terms) -> Eq[take(ts, lambda i: lift(s, ts, i)), take(ts, ids)]:
    return fresh(s, ts)


def context(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ps: Terms, ts: Terms, xs: Terms, dp: Supplied(ctx, s, ps, xs),
    valid: Valid[scope(scope(outer, ps), ts)], h: Valid[ctx],
) -> Valid[opened(ctx, s, xs, ts)]:
    return valid_instance(outer, ctx, s, ok, ps, ts, xs, dp, valid, h)


def project(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ps: Terms, ts: Terms, xs: Terms, dp: Supplied(ctx, s, ps, xs),
    i: Nat, inside: Eq[i < width(ts), True],
) -> Projection[
    opened(ctx, s, xs, ts), take(ts, lambda j: instance(s, xs, ts, j)), i, result(ps, ts, lambda j: instance(s, xs, ts, j), i)
]:
    return projection(outer, ctx, s, ok, ps, ts, xs, dp, i, inside)


def eta(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), ps: Terms, ts: Terms, xs: Terms, dp: Supplied(ctx, s, ps, xs),
    t: Term, a: Term, d: Typed[scope(scope(outer, ps), ts), t, a],
) -> Typed[
    opened(ctx, s, xs, ts), instantiate(ps, ts, lambda j: instance(s, xs, ts, j), t),
    instantiate(ps, ts, lambda j: instance(s, xs, ts, j), a)
]:
    return rebuild(outer, ctx, s, ok, ps, ts, xs, dp, t, a, d)
'''


def test_the_claims_hold():
    Session()._check_source("<specialization>", "specialization", CLAIMS)


def test_derive_the_open_context_without_reader_functions():
    checked = check_scope(2, Nil(), Empty_(), PARAMS)
    assert isinstance(checked, Just)
    valid = check_scope(2, scope(Nil(), PARAMS), checked.value, TYPES)
    dp = check_fields(2, Nil(), Empty_(), ids, PARAMS, ARGS)
    assert isinstance(valid, Just) and isinstance(dp, Just)
    inputs = Nil(), Nil(), ids, variables(Nil()), PARAMS, TYPES, ARGS, dp.value
    assert isinstance(spec.valid_instance(*inputs, valid.value, Empty_()), More)
    assert spec.specialize(lambda i: bind(ids, ARGS, i), TYPES) == row(N(), A(L(N(), N()), V(0)), S(0), V(0))
    expected = (N(), A(L(N(), N()), V(3)), S(0), V(1))
    for i, ty in enumerate(expected):
        proof = spec.projection(*inputs, i, Refl())
        assert proof.witness == V(3 - i)
        assert proof.proof.right.witness == ty


def test_free_parameters_move_past_fields_and_local_binders():
    actuals = row(V(1), L(V(1), A(V(1), V(0))))
    def env(i):
        return spec.instance(ids, actuals, TYPES, i)

    assert args(PARAMS, TYPES, env) == row(V(5), L(V(5), A(V(5), V(0))))
    assert take(TYPES, env) == row(V(3), V(2), V(1), V(0))
    assert spec.actual(ids, PARAMS, TYPES, actuals, Refl()) == Refl()
    assert spec.fresh(lambda i: bind(ids, actuals, i), TYPES) == Refl()
