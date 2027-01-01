"""The proved field decision at its computed universe height."""
from __future__ import annotations

from pcc.proof import rules_record_decide as decision, rules_record_gap as opaque
from pcc.proof.prelude import Just, No, Yes
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_record import Pack, Subject, rebuild
from pcc.proof.rules_record_check import check_value, declaration
from pcc.proof.session import Session
from pcc.proof.terms import App, Const, Field, NatLit, Var
from tests.proof.test_rules import A, L, N, P, S, V, Z, Pair
from tests.proof.test_rules_decide_total import tower_at
from tests.proof.test_rules_record_check import READERS, TYPES, dependent, row
from tests.proof.test_rules_record_gap import box_context

CLAIMS = '''
from pcc.proof.prelude import Dec
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_record import Declaration, Member, Terms, Value
from pcc.proof.rules_record_decide import bound, decide
from pcc.proof.rules_record_equal import Equal
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def record_decision[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: Terms, valid: Valid[ctx],
    a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dv: Member(ctx, a, types, v), dw: Member(ctx, a, types, w),
    ok: Small[bound(ctx, valid, a, types, readers, decl, v, w, dv, dw), n],
) -> Dec[Equal[readers, v, w]]:
    return decide(n, low, tower, ctx, valid, a, types, readers, decl, v, w, dv, dw, ok)
'''


def test_the_claims_hold():
    Session()._check_source("<decision>", "decision", CLAIMS)


def compare(ctx, valid, a, types, readers, v, w):
    inputs = ctx, valid, a, types, readers
    result = declaration(2, *inputs)
    assert isinstance(result, Just)
    left, right = (check_value(2, *inputs, result.value, value) for value in (v, w))
    assert isinstance(left, Just) and isinstance(right, Just)
    args = *inputs, result.value, v, w, left.value, right.value
    n = decision.bound(*args)
    return decision.decide(n, None, tower_at(n), *args, small_same(n))


def test_the_original_box_witness_now_agrees_in_both_directions():
    kernel, ctx = box_context()
    machine = kernel.machine(ctx)
    subject = machine.evaluate(Var(0), ctx.env())
    inputs = opaque.CONTEXT, opaque.valid(), V(3), row(N()), row(A(V(3), V(0)))
    for field, value, expected in ((App(Field("box", 0), Var(0)), A(V(2), V(0)), True), (NatLit(0), Z(), False)):
        term = App(Const("box"), field)
        assert machine.quote(kernel.infer(ctx, term), 1) == Const("Box")
        built = machine.evaluate(term, ctx.env())
        assert machine.conv(subject, built, 1) == machine.conv(built, subject, 1) == expected
        v, w = Subject(V(0)), Pack(row(value))
        for left, right in ((v, w), (w, v)):
            answer = compare(*inputs, left, right)
            assert isinstance(answer, Yes if expected else No)


def test_compare_dependent_fields_after_reconstruction():
    p = dependent()
    v = Subject(V(0))
    assert isinstance(compare(p.model, p.valid, V(3), TYPES, READERS, v, rebuild(READERS, v)), Yes)


def test_check_every_field_without_permuting_or_discarding_duplicates():
    p = Pair(S(0), P(V(0), N()), P(V(1), N()), V(2))
    x, y = A(V(2), V(0)), A(V(1), V(0))
    args = p.model, p.valid, V(3), row(N(), N()), READERS, Subject(V(0))
    assert isinstance(compare(*args, Pack(row(x, y))), Yes)
    for wrong in (row(y, x), row(x, x), row(y, y), row(x, Z())):
        assert isinstance(compare(*args, Pack(wrong)), No)


def test_function_eta_and_beta_inside_the_second_field():
    fn = P(N(), N())
    p = Pair(S(1), P(V(0), S(0)), P(V(1), A(V(1), V(0))), fn)
    args = p.model, p.valid, V(3), TYPES, READERS, Pack(row(fn, V(0)))
    for equal in (L(N(), A(V(1), V(0))), A(L(fn, V(0)), V(0))):
        assert isinstance(compare(*args, Pack(row(fn, equal))), Yes)
    assert isinstance(compare(*args, Pack(row(fn, L(N(), V(0))))), No)
