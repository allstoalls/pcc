"""The one-field witness and its ordinary-function control."""
from __future__ import annotations

from pcc.proof import rules_record_gap as gap
from pcc.proof.kernel import Context
from pcc.proof.prelude import No
from pcc.proof.rules_normal import NeApp, NeVar, NfNeutral
from pcc.proof.rules_short_normal import ext_decided
from pcc.proof.session import Session
from pcc.proof.terms import App, Const, Field, Pi, Sort, Var
from tests.proof.test_rules import S, V, Pair, kernel_with_numbers, to_core

CLAIMS = '''
from pcc.proof.prelude import Empty
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_record_gap import CONTEXT, built, subject, unrelated, valid
from pcc.proof.rules_terms import App, Var
from pcc.proof.rules_typing import Typed, Valid


def context() -> Valid[CONTEXT]:
    return valid()


def left() -> Typed[CONTEXT, Var(0), Var(3)]:
    return subject()


def right() -> Typed[CONTEXT, App(Var(1), App(Var(2), Var(0))), Var(3)]:
    return built()


def distinct(e: Ext[Var(0), App(Var(1), App(Var(2), Var(0)))]) -> Empty:
    return unrelated(e)
'''


def test_the_claims_hold():
    Session()._check_source("<opaque>", "opaque", CLAIMS)


def box_context():
    kernel = kernel_with_numbers()
    kernel.add_data("Box", 0, Sort(0), [("box", Pi("x", Const("Nat"), Const("Box")))])
    base = Context()
    return kernel, base.extend("r", kernel.machine(base).evaluate(Const("Box"), ()))


def test_one_field_needs_the_record_rule():
    kernel, ctx = box_context()
    machine = kernel.machine(ctx)
    rebuilt = App(Const("box"), App(Field("box", 0), Var(0)))
    assert machine.quote(kernel.infer(ctx, rebuilt), 1) == machine.quote(kernel.infer(ctx, Var(0)), 1) == Const("Box")
    x, y = machine.evaluate(Var(0), ctx.env()), machine.evaluate(rebuilt, ctx.env())
    assert machine.conv(x, y, 1) and machine.conv(y, x, 1)

    # The old core can type both sides, but has only opaque get and box.
    pair = Pair(S(0), gap.GET, gap.BOX, V(2))
    assert pair.model == gap.CONTEXT
    assert pair.proved_type(V(0)) == pair.proved_type(gap.REBUILT) == V(3)
    v = NfNeutral(NeVar())
    answer = ext_decided(V(0), gap.REBUILT, v, NfNeutral(NeApp(NeVar(), NfNeutral(NeApp(NeVar(), v)))))
    assert isinstance(answer, No)

    # The running kernel also refuses to identify two arbitrary functions as a record.
    opaque = pair.kernel.machine(pair.ctx)
    left, right = (opaque.evaluate(to_core(t), pair.ctx.env()) for t in (V(0), gap.REBUILT))
    assert not opaque.conv(left, right, pair.ctx.size)
