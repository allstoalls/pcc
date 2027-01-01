"""Use checked live results in the raw and typed inspection programs."""
from __future__ import annotations

import pytest

from pcc.proof import terms as core
from pcc.proof.inspection import decide_formation, inspect_auto
from pcc.proof.kernel import Kernel
from pcc.proof.live_inspection import Boundary, Disagreement, image
from pcc.proof.machine import Machine
from pcc.proof.prelude import Nil, No, Nothing, Refl, Yes
from pcc.proof.rules_extraction_examples import BAD, FAM, INDEXED, NEG, ROLL, TREE
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_locations import Named
from pcc.proof.rules_machine_quote import Literal, Reference, decode
from pcc.proof.rules_mutual import Build, Mutual
from pcc.proof.rules_terms import Rec
from pcc.proof.rules_typed_group import inspect
from pcc.proof.rules_typing import Empty_, More, OfNum, OfProd
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, Su, V, Z, kernel_with_numbers
from tests.proof.test_rules_extraction import BOX, DEPENDENT, PLAIN, declare, nested
from tests.proof.test_rules_raw_formation import BETA, ITERATED
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_typed_group import PARAMS, permissions

CLAIMS = '''
from pcc.proof.rules_live_request import descent, raw_descent, step, step_raw
from pcc.proof.rules_machine_certificate import Report
from pcc.proof.rules_machine_quote import Image
from pcc.proof.rules_normal import Halts
from pcc.proof.rules_plan_progress import Next
from pcc.proof.rules_raw_formation import Next as RawNext, Request, Search
from pcc.proof.rules_raw_query import Reply
from pcc.proof.rules_record import Terms
from pcc.proof.rules_schedule import Ask, Plan
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Fn, Nat, Type


def formation[P: Type](
    ctx: Terms, v: Valid[ctx], t: Term, more: Fn[Reply[ctx, t], Search[P]], r: Reply[ctx, t],
    d: Nat, q: Image, ok: Report[ctx, t, d, q],
) -> RawNext(step_raw(ctx, t, more, r, d, q, ok), Request(ctx, v, t, more)):
    return raw_descent(ctx, v, t, more, r, d, q, ok)


def inspection[A: Type](
    ctx: Terms, t: Term, a: Term, v: Valid[ctx], dt: Typed[ctx, t, a], more: Fn[Halts[t], Plan[A]],
    d: Nat, q: Image, ok: Report[ctx, t, d, q],
) -> Next(step(ctx, t, more, d, q, ok), Ask(ctx, t, a, v, dt, more)):
    return descent(ctx, t, a, v, dt, more, d, q, ok)
'''


def test_checked_live_moves():
    Session()._check_source("<live-request>", "live_request", CLAIMS)


@pytest.mark.parametrize("history,group,expected", [
    ([], BETA, True), ([], ITERATED, True), ([], INDEXED, True), ([], PARAMS, True),
    ([], ROLL, True), ([], BAD, False), ([BETA], ROLL, True),
    ([FAM], TREE, True), ([FAM], NEG, False), ([FAM, BOX], TREE, True),
    ([DEPENDENT], nested(A(A(V(1), N()), L(N(), V(1)))), True),
])
def test_checked_inspection_retains_verdict_permissions_and_limits(history, group, expected):
    gs = row(*history)
    live = inspect_auto(gs, group, live=kernel_with_numbers()).value
    independent = inspect_auto(gs, group).value
    d = live.value
    assert isinstance(d.decision, Yes if expected else No)
    assert (live.depth, live.fuel) == (independent.depth, independent.fuel)
    assert permissions(d, group) == permissions(independent.value, group)
    repeated = inspect(live.depth, live.fuel, gs, d.state, group, d.typed).value
    assert type(repeated.decision) is type(d.decision)
    assert permissions(repeated, group) == permissions(d, group)
    assert live.enough(live.depth)(live.fuel)(small_same(live.depth))(small_same(live.fuel)) == Refl()


def test_live_named_slots_and_minimal_literal():
    k = kernel_with_numbers()
    names = declare(k, [], BETA, 0)
    typed = decide_formation(Nil(), Empty_(), BETA).proof
    named = Boundary(k, row(S(0)), names)
    assert named.evaluate(typed.left.names, V(0)).image == Reference(Named(0))
    assert Boundary(k, Nil()).evaluate(Empty_(), Z()).image == Literal(0)
    assert image(core.Const("zero"), 0, {}) == image(core.NatLit(0), 0, {})
    assert decode(0, image(core.NatLit(2), 0, {})) == Su(Su(Z()))
    assert named.compare(typed.left.names, A(L(S(0), V(0)), V(0)), V(0))


def test_conversion_of_a_fresh_eta_expansion_and_a_stuck_recursor():
    k = kernel_with_numbers()
    v = More(0, Empty_(), OfProd(0, 0, OfNum(), OfNum(), Refl()))
    fn = Boundary(k, row(P(N(), N())))
    assert fn.compare(v, V(0), L(N(), A(V(1), V(0))))
    assert not fn.compare(v, V(0), L(N(), V(0)))
    m = Boundary(k, row(N()))
    rec = Rec(L(N(), N()), Z(), L(N(), L(N(), Su(V(0)))), V(0))
    assert decode(1, m.evaluate(More(0, Empty_(), OfNum()), rec).image) == rec


def test_refuse_wrong_machine_quote(monkeypatch):
    k = kernel_with_numbers()
    monkeypatch.setattr(Machine, "quote", lambda *args: core.Sort(7))
    with pytest.raises(Disagreement, match="quotation"):
        inspect_auto(row(), BETA, live=k)


def test_refuse_wrong_occurrence_and_parameter_match(monkeypatch):
    k = kernel_with_numbers()
    original = Kernel._mentions
    with monkeypatch.context() as patch:
        patch.setattr(Kernel, "_mentions", lambda *args: not original(*args))
        with pytest.raises(Disagreement, match="occurrence"):
            inspect_auto(row(), BOX, live=k)
    monkeypatch.setattr(Machine, "conv", lambda *args: False)
    with pytest.raises(Disagreement, match="parameter conversion"):
        inspect_auto(row(), BOX, live=k)


@pytest.mark.parametrize("other,lie", [(Z(), False), (Su(Z()), True)])
def test_refuse_both_changed_conversion_bits(monkeypatch, other, lie):
    k = kernel_with_numbers()
    monkeypatch.setattr(Machine, "conv", lambda *args: lie)
    with pytest.raises(Disagreement, match="rejected machine conversion"):
        Boundary(k, Nil()).compare(Empty_(), Z(), other)


def test_outside_fragment_and_ill_typed_rejection():
    k = kernel_with_numbers()
    with pytest.raises(Disagreement, match="distinct"):
        Boundary(k, row(S(0), S(0)), ("D", "D"))
    for t in (core.Var(0), core.Meta(0), core.Const("D", (1,)), core.NatLit(-1)):
        with pytest.raises(Disagreement):
            image(t, 0, {"D": 0})
    bad = Mutual(row(), row(PLAIN), row(Build(0, row(), V(1))))
    assert inspect_auto(row(), bad, live=k) == Nothing()
