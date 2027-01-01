"""The same declaration yields record eta and projection typing at every legal application."""
from __future__ import annotations

import pytest

from pcc.proof import rules_check, rules_record_declaration as decl
from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Context
from pcc.proof.prelude import Just, Nil, No, Nothing, Refl, Yes
from pcc.proof.recheck import recheck
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_record import scope
from pcc.proof.rules_typing import Empty_, More
from pcc.proof.session import Session
from pcc.proof.terms import App, Const, Field, Leaf, Pi, Var, apps
from tests.proof.test_rules import A, L, N, P, S, V, Z, to_core
from tests.proof.test_rules_decide_total import tower_at
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_record_prefix import dependent_record
from tests.proof.test_rules_record_projection import PARAMS, TYPES

CLAIMS = '''
from pcc.proof.prelude import And, Dec, Eq, Maybe
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_record_declaration import (
    Admitted, Candidate, Instance, admit, bound, context, environment, eta, parameters, prepare, project, specialize_at, valid_open,
)
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_open import instantiate, result, take
from pcc.proof.rules_record_projection import Projection
from pcc.proof.rules_record_specialize import instance
from pcc.proof.rules_terms import Term, ids, subst
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def declaration(fuel: Nat, outer: Terms, h: Valid[outer], ps: Terms, level: Nat, ts: Terms) -> Maybe[Candidate[outer, ps, level, ts]]:
    return prepare(fuel, outer, h, ps, level, ts)


def eligible[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], outer: Terms, ps: Terms, level: Nat, ts: Terms,
    d: Candidate[outer, ps, level, ts], ok: Small[bound(outer, ps, level, ts, d), n],
) -> Dec[Admitted[outer, ps, level, ts]]:
    return admit(n, low, tower, outer, ps, level, ts, d, ok)


def at_arguments(
    fuel: Nat, outer: Terms, ps: Terms, level: Nat, ts: Terms, d: Admitted[outer, ps, level, ts], xs: Terms,
) -> Maybe[Instance[outer, ps, level, ts, xs]]:
    return specialize_at(fuel, outer, ps, level, ts, d, xs)


def opened(outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs]) -> Valid[
    environment(outer, ps, level, ts, xs)
]:
    return valid_open(outer, ps, level, ts, xs, d)


def projection(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs],
    i: Nat, lt: Eq[i < width(ts), True],
) -> Projection[
    environment(outer, ps, level, ts, xs), take(ts, lambda j: instance(ids, xs, ts, j)), i,
    result(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), i)
]:
    return project(outer, ps, level, ts, xs, d, i, lt)


def reconstruct(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs],
    t: Term, a: Term, dt: Typed[scope(context(outer, ps, level), ts), t, a],
) -> And[
    Typed[
        environment(outer, ps, level, ts, xs), instantiate(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), t),
        instantiate(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), a)
    ],
    Eq[instantiate(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), t), subst(lambda j: instance(ids, xs, ts, j), t)]
]:
    return eta(outer, ps, level, ts, xs, d, t, a, dt)
'''


def test_the_claims_hold():
    Session()._check_source("<record declaration>", "record_declaration", CLAIMS)


def classify(ps, level, ts):
    candidate = decl.prepare(3, Nil(), Empty_(), ps, level, ts)
    assert isinstance(candidate, Just)
    inputs = Nil(), ps, level, ts, candidate.value
    n = decl.bound(*inputs)
    return decl.admit(n, None, tower_at(n), *inputs, small_same(n))


def test_recursive_identity_view_is_not_a_record_declaration():
    assert isinstance(classify(row(), 0, row(V(0))), No)
    assert isinstance(classify(row(), 0, row()), No)
    assert isinstance(classify(row(S(0)), 0, row(A(V(1), V(0)))), No)
    assert isinstance(classify(row(), 0, row(A(L(S(0), N()), V(0)))), Yes)


def test_bad_universes_and_ill_typed_fields_are_refused_before_qualification():
    for ts in (row(S(0)), row(Z()), row(V(1))):
        assert decl.prepare(2, Nil(), Empty_(), row(), 0, ts) == Nothing()


def test_one_family_at_two_types_and_at_invalid_arguments():
    ps, ts = row(S(0)), row(V(0))
    admitted = classify(ps, 0, ts)
    assert isinstance(admitted, Yes)
    for ty in (N(), P(N(), N())):
        xs = row(ty)
        applied = decl.specialize_at(2, Nil(), ps, 0, ts, admitted.proof, xs)
        assert isinstance(applied, Just)
        field = decl.project(Nil(), ps, 0, ts, xs, applied.value, 0, Refl())
        assert field.witness == V(0) and field.proof.right.witness == ty
    for wrong in (Nil(), row(N(), N()), row(Z()), row(S(0))):
        assert decl.specialize_at(2, Nil(), ps, 0, ts, admitted.proof, wrong) == Nothing()


@pytest.mark.parametrize("ty", [N(), P(N(), N())])
def test_specialized_types_match_the_kernel_and_rebuilt_terms_are_typed(ty):
    kernel = dependent_record()
    family, xs = L(N(), ty), row(N(), L(N(), ty))
    applied = apps(Const("R", (0,)), (Const("Nat"), to_core(family)))
    outer = Context()
    ctx = outer.extend("r", kernel.machine(outer).evaluate(applied, ()))
    inputs = Nil(), PARAMS, 1, TYPES
    answer = classify(PARAMS, 1, TYPES)
    assert isinstance(answer, Yes)
    inst = decl.specialize_at(3, *inputs, answer.proof, xs)
    assert isinstance(inst, Just)
    assert isinstance(decl.valid_open(*inputs, xs, inst.value), More)
    general = decl.full(*inputs, answer.proof.left)
    terms = [App(Field("pack", i), Var(0)) for i in range(4)]
    for i, term in enumerate(terms):
        result = decl.project(*inputs, xs, inst.value, i, Refl())
        actual = kernel.machine(ctx).quote(kernel.infer(ctx, term), 1)
        core_type = rules_check.settle(2, result.proof.right.witness)
        expected = terms[2] if core_type == V(1) else to_core(core_type)
        assert expected == actual
        kernel.add_function(f"projection{i}", Pi("r", applied, actual), 1, Leaf(term))
        t = V(3 - i)
        found = rules_check.infer(1, scope(decl.context(*inputs[:3]), TYPES), t, general).value
        assert decl.eta(*inputs, xs, inst.value, t, found.witness, found.proof).right == Refl()
    assert recheck(certificate_lines(kernel)).checker.families["R"].record
