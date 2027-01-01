"""Check the live traversal at core substitutions, including both ends of the field list."""
from __future__ import annotations

from pcc.proof import rules_record_projection as project
from pcc.proof.prelude import Just, Nil, Nothing, Refl
from pcc.proof.rules_record import bind
from pcc.proof.rules_record_check import check_fields
from pcc.proof.rules_terms import ids
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, V, Z
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import And, Eq, Exists, Just, Nothing
from pcc.proof.rules_record import Supplied, Terms, bind, field_type, item
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_projection import agrees, out_of_range, selected_type, typed
from pcc.proof.rules_terms import Subst, Term
from pcc.proof.rules_typing import Typed
from pcc.proof.runtime import Nat


def parameters_first(
    s: Subst, ps: Terms, ts: Terms, args: Terms, xs: Terms, p: Eq[width(args), width(ps)], n: Eq[width(xs), width(ts)], i: Nat,
) -> Eq[selected_type(s, ps, ts, args, xs, i), field_type(lambda j: bind(s, args, j), ts, xs, i)]:
    return agrees(s, ps, ts, args, xs, p, n, i)


def valid_index(
    ctx: Terms, s: Subst, ps: Terms, ts: Terms, args: Terms, xs: Terms,
    dp: Supplied(ctx, s, ps, args), dx: Supplied(ctx, lambda j: bind(s, args, j), ts, xs), i: Nat, h: Eq[i < width(ts), True],
) -> Exists[Term, lambda x: And[Eq[item(xs, i), Just(x)], Exists[Term, lambda b: And[
    Eq[selected_type(s, ps, ts, args, xs, i), Just(b)], Typed[ctx, x, b]
]]]]:
    return typed(ctx, s, ps, ts, args, xs, dp, dx, i, h)


def invalid_index(
    ctx: Terms, s: Subst, ps: Terms, ts: Terms, args: Terms, xs: Terms,
    dp: Supplied(ctx, s, ps, args), dx: Supplied(ctx, lambda j: bind(s, args, j), ts, xs), i: Nat, h: Eq[i < width(ts), False],
) -> Eq[selected_type(s, ps, ts, args, xs, i), Nothing()]:
    return out_of_range(ctx, s, ps, ts, args, xs, dp, dx, i, h)
'''


def test_the_claims_hold():
    Session()._check_source("<core projection>", "core_projection", CLAIMS)


PARAMS = row(S(0), P(V(0), S(0)))
TYPES = row(V(1), A(V(1), V(0)), S(0), V(0))
ARGS = row(N(), L(N(), N()))
VALUES = row(Z(), Z(), N(), Z())


def test_the_selected_type_is_the_instantiated_domain_before_reduction():
    dp = check_fields(2, Nil(), Empty_(), ids, PARAMS, ARGS)
    dx = check_fields(2, Nil(), Empty_(), lambda i: bind(ids, ARGS, i), TYPES, VALUES)
    assert isinstance(dp, Just) and isinstance(dx, Just)
    inputs = Nil(), ids, PARAMS, TYPES, ARGS, VALUES, dp.value, dx.value
    for i, expected in enumerate((N(), A(L(N(), N()), Z()), S(0), N())):
        assert project.selected_type(ids, PARAMS, TYPES, ARGS, VALUES, i) == Just(expected)
        result = project.typed(*inputs, i, Refl())
        assert result.proof.right.witness == expected
    for i in (4, 8):
        assert project.selected_type(ids, PARAMS, TYPES, ARGS, VALUES, i) == Nothing()
        assert project.out_of_range(*inputs, i, Refl()) == Refl()


def test_the_requested_value_and_later_values_need_not_be_read():
    assert project.selected_type(ids, PARAMS, TYPES, ARGS, Nil(), 0) == Just(N())
    assert project.selected_type(ids, PARAMS, TYPES, ARGS, row(Z()), 1) == Just(A(L(N(), N()), Z()))
    assert project.selected_type(ids, PARAMS, TYPES, ARGS, Nil(), 1) == Nothing()
    assert project.selected_type(ids, PARAMS, TYPES, row(N()), VALUES, 0) == Nothing()
