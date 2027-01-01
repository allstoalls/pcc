"""Compare the same record-indexed application in the core and the live kernel."""
from __future__ import annotations

import pytest

from pcc.proof import rules_check, rules_record_application as example, rules_record_gap as gap
from pcc.proof.kernel import KernelError
from pcc.proof.prelude import Just, Nothing
from pcc.proof.rules_decide import Has, HasNone, decide, in_universes
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_quick import kind, type_of
from pcc.proof.rules_record import Pack
from pcc.proof.rules_terms import shift
from pcc.proof.rules_typing import OfApp
from pcc.proof.session import Session
from pcc.proof.terms import App, Const, Field, NatLit, Pi, Sort, Var
from tests.proof.test_rules import A, N, P, S, V, Pair, to_core
from tests.proof.test_rules_decide_total import tower_at
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_record_gap import box_context

CLAIMS = '''
from pcc.proof.prelude import Eq, Just, Nothing
from pcc.proof.rules_quick import kind
from pcc.proof.rules_record import Declaration, Member, Terms, Value, scope, use
from pcc.proof.rules_record_application import (
    BASE, BODY, CALL, CARRIER, EXAMPLE, ORIGINAL, OTHER, READERS, REBUILT, TYPES, accepted, application, apply_equal, base,
    example, infer_call, one_field, refused,
)
from pcc.proof.rules_record_equal import Equal
from pcc.proof.rules_terms import App, Num, Prod, Sort, Term, put_in
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Nat


def general(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dw: Member(ctx, a, types, w), e: Equal[readers, v, w],
    b: Term, i: Nat, db: Typed[scope(ctx, types), b, Sort(i)], g: Term, q: Term, result: Term,
    dg: Typed[ctx, g, Prod(use(readers, w, b), result)], dq: Typed[ctx, q, use(readers, v, b)],
) -> Typed[ctx, App(g, q), put_in(result, q)]:
    return apply_equal(ctx, a, types, readers, decl, v, w, dw, e, b, i, db, g, q, result, dg, dq)


def same_record() -> Equal[READERS, ORIGINAL, REBUILT]:
    return one_field()


def context() -> Valid[EXAMPLE]:
    return example()


def typing() -> Typed[EXAMPLE, CALL, Num()]:
    return application()


def yes() -> Eq[kind(infer_call(0, BASE, base(), CARRIER, TYPES, READERS, ORIGINAL, REBUILT, BODY, Num())), Just(Num())]:
    return accepted()


def no() -> Eq[kind(infer_call(0, BASE, base(), CARRIER, TYPES, READERS, ORIGINAL, OTHER, BODY, Num())), Nothing()]:
    return refused()
'''


def test_the_claims_hold():
    Session()._check_source("<application>", "application", CLAIMS)


def kernel_call(field):
    kernel, ctx = box_context()

    def add(ctx, name, a):
        kernel.sort_of(ctx, a)
        return ctx.extend(name, kernel.machine(ctx).evaluate(a, ctx.env()))

    ctx = add(ctx, "Q", Pi("b", Const("Box"), Sort(0)))
    ctx = add(ctx, "q", App(Var(0), Var(1)))
    rebuilt = App(Const("box"), field)
    ctx = add(ctx, "g", Pi("z", App(Var(1), rebuilt), Const("Nat")))
    return kernel.machine(ctx).quote(kernel.infer(ctx, to_core(example.CALL)), ctx.size)


def checked_call(index, body=example.BODY, result=N()):
    return example.infer_call(
        0, example.BASE, example.base(), example.CARRIER, example.TYPES, example.READERS, example.ORIGINAL, index, body, result,
    )


def test_opaque_functions_do_not_gain_record_equations():
    source = A(V(0), V(1))
    target = A(V(0), A(V(2), A(V(3), V(1))))
    pair = Pair(S(0), gap.GET, gap.BOX, V(2), example.FAMILY, source, shift(P(target, N())))
    assert not pair.compare(example.CALL)


@pytest.mark.parametrize("good", [True, False])
def test_g_q_with_a_record_index(good):
    if good:
        assert kernel_call(App(Field("box", 0), Var(2))) == Const("Nat")
        ctx, h, index, expected = example.EXAMPLE, example.example(), example.REBUILT, Just(N())
        assert isinstance(example.application(), OfApp)
    else:
        with pytest.raises(KernelError):
            kernel_call(NatLit(0))
        ctx, h, index, expected = example.CONTROL, example.control(), example.OTHER, Nothing()
    assert kind(checked_call(index)) == expected
    assert kind(rules_check.infer(0, ctx, example.CALL, h)) == type_of(0, ctx, example.CALL) == expected
    n = bound(h, example.CALL)
    answer = decide(in_universes(n, None, tower_at(n)), ctx, example.CALL, h)
    assert isinstance(answer, Has if good else HasNone)
    if good:
        assert answer.type_ == N()


def test_check_the_index_even_if_the_family_ignores_it_and_preserve_a_dependent_result():
    # g : (x : Sort 0) -> x. Applying g to q therefore gives a member of q.
    assert kind(checked_call(example.REBUILT, S(0), V(0))) == Just(V(1))
    assert checked_call(Pack(row()), S(0), V(0)) == Nothing()
    assert checked_call(Pack(row(N())), S(0), V(0)) == Nothing()
