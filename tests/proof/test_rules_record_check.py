"""Observe a record with a type field and a value of that very type."""
from __future__ import annotations

import pytest

from pcc.proof import rules_record as records, rules_record_check as checker
from pcc.proof.prelude import Cons, Just, Nil, Nothing, Refl
from pcc.proof.rules_record import Pack, Subject, fields, project, rebuild, use
from pcc.proof.rules_terms import ids
from pcc.proof.session import Session
from tests.proof.test_rules import A, N, P, S, V, Z, Pair

CLAIMS = '''
from pcc.proof.prelude import And, Both, Eq, Exists, Just, Maybe
from pcc.proof.rules_check import Found
from pcc.proof.rules_record import (
    Declaration, Member, Pack, Terms, Value, eta_at, field_type, fields, item, project, project_pack, project_typed,
    rebuild, rebuild_typed, scope, use, use_typed,
)
from pcc.proof.rules_record_check import infer_use
from pcc.proof.rules_terms import Term, ids
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Nat


def beta(readers: Terms, xs: Terms, i: Nat) -> Eq[project(readers, Pack(xs), i), item(xs, i)]:
    return project_pack(readers, xs, i)


def typed_field(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers], v: Value,
    d: Member(ctx, a, types, v), i: Nat, x: Term, e: Eq[project(readers, v, i), Just(x)],
) -> Exists[Term, lambda b: And[Eq[field_type(ids, types, fields(readers, v), i), Just(b)], Typed[ctx, x, b]]]:
    return project_typed(ctx, a, types, readers, decl, v, d, i, x, e)


def eta(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers], v: Value,
    d: Member(ctx, a, types, v), t: Term, b: Term, dt: Typed[scope(ctx, types), t, b],
) -> And[Typed[ctx, use(readers, rebuild(readers, v), t), use(readers, v, b)], Eq[use(readers, rebuild(readers, v), t), use(readers, v, t)]]:
    return Both(use_typed(ctx, a, types, readers, decl, rebuild(readers, v), rebuild_typed(ctx, a, types, readers, decl, v, d), t, b, dt),
                eta_at(readers, v, t))


def checked_use(fuel: Nat, ctx: Terms, valid: Valid[ctx], a: Term, types: Terms, readers: Terms, v: Value, t: Term) -> Maybe[
    Found[ctx, use(readers, v, t)]
]:
    return infer_use(fuel, ctx, valid, a, types, readers, v, t)
'''


def test_the_claims_hold():
    Session()._check_source("<fields>", "fields", CLAIMS)


def row(*args):
    xs = Nil()
    for arg in reversed(args):
        xs = Cons(arg, xs)
    return xs


# R : Sort 1, tag : R -> Sort 0, value : (r : R) -> tag r, r : R.
TYPES = row(S(0), V(0))
READERS = row(A(V(3), V(0)), A(V(2), V(0)))


def dependent():
    return Pair(S(1), P(V(0), S(0)), P(V(1), A(V(1), V(0))), V(2))


def test_read_a_dependent_field_before_and_after_rebuilding():
    p = dependent()
    args = (2, p.model, p.valid, V(3), TYPES, READERS)
    decl = checker.declaration(*args)
    assert isinstance(decl, Just)
    x = Subject(V(0))
    for v in (x, rebuild(READERS, x)):
        assert fields(READERS, v) == row(A(V(2), V(0)), A(V(1), V(0)))
        d = checker.check_value(*args, decl.value, v)
        assert isinstance(d, Just)
        val = A(V(1), V(0))
        assert project(READERS, v, 1) == Just(val)
        found = records.project_typed(p.model, V(3), TYPES, READERS, decl.value, v, d.value, 1, val, Refl())
        assert found.witness == p.proved_type(val) == p.kernel_type(val) == A(V(2), V(0))
        assert use(READERS, v, V(0)) == val
        assert checker.infer_use(*args, v, V(0)).value.witness == found.witness
        assert project(READERS, v, 2) == Nothing()


def test_constructor_instantiates_the_next_type():
    p = dependent()
    v = Pack(row(N(), Z()))
    assert records.field_type(ids, TYPES, v.args, 1) == Just(N())
    assert project(READERS, v, 1) == Just(Z())
    assert checker.infer_use(0, p.model, p.valid, V(3), TYPES, READERS, v, V(0)).value.witness == N()


@pytest.mark.parametrize("v", [
    Subject(Z()), Pack(row()), Pack(row(N())), Pack(row(N(), N())), Pack(row(Z(), N())), Pack(row(N(), Z(), Z())),
])
def test_refuse_wrong_subject_type_width_order_or_dependent_value(v):
    p = dependent()
    assert checker.infer_use(2, p.model, p.valid, V(3), TYPES, READERS, v, V(0)) == Nothing()


def test_refuse_invalid_fields_before_the_consumer_runs():
    p = dependent()
    for types, readers in ((Nil(), Nil()), (TYPES, row(V(0))), (TYPES, row(A(V(2), V(0)), A(V(3), V(0))))):
        assert checker.declaration(2, p.model, p.valid, V(3), types, readers) == Nothing()
