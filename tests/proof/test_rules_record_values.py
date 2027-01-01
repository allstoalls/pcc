"""Compare fresh and constructed records through the declaration interface."""
from __future__ import annotations

import pytest

from pcc.proof import rules_record_declaration as decl, rules_record_values as values
from pcc.proof.kernel import Context, KernelError
from pcc.proof.prelude import Just, Nil, No, Nothing, Refl, Yes
from pcc.proof.rules_fits import small_same
from pcc.proof.session import Session
from pcc.proof.terms import App, Const, Field, NatLit, Var, apps
from tests.proof.test_rules import A, L, N, V, Z, to_core
from tests.proof.test_rules_decide_total import tower_at
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_record_declaration import classify
from tests.proof.test_rules_record_prefix import dependent_record
from tests.proof.test_rules_record_projection import ARGS, PARAMS, TYPES

CLAIMS = '''
from pcc.proof.prelude import Dec, Eq, Maybe
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_record import Terms, bind
from pcc.proof.rules_record_declaration import Instance, environment
from pcc.proof.rules_record_equal import Agree, width
from pcc.proof.rules_record_open import take
from pcc.proof.rules_record_projection import Projection
from pcc.proof.rules_record_values import Row, bound, construct, decide, domain, eta, fresh, initial, project, subject
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Fn, Level, Nat, Type


def variable(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs],
) -> Row[outer, ps, level, ts, xs, fresh(ts, xs)]:
    return subject(outer, ps, level, ts, xs, d)


def constructor(
    fuel: Nat, outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs], ys: Terms,
) -> Maybe[Row[outer, ps, level, ts, xs, ys]]:
    return construct(fuel, outer, ps, level, ts, xs, d, ys)


def get(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs], ys: Terms,
    dy: Row[outer, ps, level, ts, xs, ys], i: Nat, inside: Eq[i < width(ts), True],
) -> Projection[environment(outer, ps, level, ts, xs), ys, i, domain(ps, ts, xs, ys, i)]:
    return project(outer, ps, level, ts, xs, d, ys, dy, i, inside)


def rebuild(outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, ys: Terms, dy: Row[outer, ps, level, ts, xs, ys]) -> Eq[
    take(ts, lambda j: bind(lambda i: initial(ps, ts, xs, i), ys, j)), ys
]:
    return eta(outer, ps, level, ts, xs, ys, dy)


def compare[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low],
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs], ys: Terms, zs: Terms,
    dy: Row[outer, ps, level, ts, xs, ys], dz: Row[outer, ps, level, ts, xs, zs],
    ok: Small[bound(outer, ps, level, ts, xs, d, ys, zs, dy, dz), n],
) -> Dec[Agree(ys, zs)]:
    return decide(n, low, tower, outer, ps, level, ts, xs, d, ys, zs, dy, dz, ok)
'''


def test_the_claims_hold():
    Session()._check_source("<record values>", "record_values", CLAIMS)


@pytest.fixture(scope="module")
def instance():
    params = Nil(), PARAMS, 1, TYPES
    admitted = classify(PARAMS, 1, TYPES)
    applied = decl.specialize_at(3, *params, admitted.proof, ARGS)
    return (*params, ARGS, applied.value)


def kernel_view():
    kernel = dependent_record()
    args = (Const("Nat"), to_core(L(N(), N())))
    carrier = apps(Const("R", (0,)), args)
    outer = Context()
    ctx = outer.extend("r", kernel.machine(outer).evaluate(carrier, ()))
    return kernel, ctx, carrier, apps(Const("pack", (0,)), args)


@pytest.mark.parametrize("order, expected", [
    ((0, 1, 2, 3), Yes), ((1, 0, 2, 3), No), ((0, 0, 2, 3), No), ((0, None, 2, 3), No),
])
def test_compare_well_typed_constructors_at_the_input_bound(instance, order, expected):
    kernel, ctx, carrier, constructor = kernel_view()
    machine = kernel.machine(ctx)
    args = [App(Field("pack", i), Var(0)) if i is not None else NatLit(0) for i in order]
    packed = apps(constructor, args)
    assert machine.quote(kernel.infer(ctx, packed), 1) == carrier
    x, y = (machine.evaluate(t, ctx.env()) for t in (Var(0), packed))
    assert machine.conv(x, y, 1) == machine.conv(y, x, 1) == (expected is Yes)

    ys = values.fresh(TYPES, ARGS)
    zs = row(*(V(3 - i) if i is not None else Z() for i in order))
    dy = values.subject(*instance)
    made = values.construct(2, *instance, zs)
    assert isinstance(made, Just)
    assert values.eta(*instance[:-1], zs, made.value) == Refl()
    args = *instance, ys, zs, dy, made.value
    n = values.bound(*args)
    assert isinstance(values.decide(n, None, tower_at(n), *args, small_same(n)), expected)


def test_a_constructor_recomputes_the_next_projection_type(instance):
    zs = row(Z(), Z(), N(), Z())
    made = values.construct(2, *instance, zs)
    assert isinstance(made, Just)
    second = values.project(*instance, zs, made.value, 1, Refl())
    last = values.project(*instance, zs, made.value, 3, Refl())
    assert second.proof.right.witness == A(L(N(), N()), Z())
    assert last.proof.right.witness == N()
    assert last.witness == Z()


def test_refuse_bad_arity_and_a_value_of_the_previous_carrier(instance):
    for zs in (row(V(3), V(2), V(1)), row(V(3), V(2), V(1), V(0), Z()), row(V(3), V(2), N(), V(0))):
        assert values.construct(2, *instance, zs) == Nothing()
    kernel, ctx, _, constructor = kernel_view()
    x, y, _, v = (App(Field("pack", i), Var(0)) for i in range(4))
    with pytest.raises(KernelError):
        kernel.infer(ctx, apps(constructor, (x, y, Const("Nat"), v)))
