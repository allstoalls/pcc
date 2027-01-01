"""Compare the same typed core fields with the running inductive checker."""
from __future__ import annotations

import pytest

from pcc.proof import rules_inductive as ind
from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.prelude import Just, Nil, No, Nothing, Yes
from pcc.proof.recheck import recheck
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_record_declaration import prepare
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.kernel_dsl import A as app, C, L as lam, TYPE, V as var, data, fn
from tests.proof.test_rules import A, L, N, P, S, V, Z
from tests.proof.test_rules_decide_total import tower_at
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_record_declaration import classify as record

CLAIMS = '''
from pcc.proof.prelude import Dec
from pcc.proof.rules_fits import Small
from pcc.proof.rules_inductive import Admitted, PositiveFields, admit, bound, classify
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_decide import Halting
from pcc.proof.rules_record_declaration import Candidate
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Fn, Level, Nat, Type


def from_any_normalization(p: Nat, ts: Terms, runs: Halting(ts)) -> Dec[PositiveFields[p, ts]]:
    return classify(p, ts, runs)


def at_height[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], outer: Terms, ps: Terms, level: Nat, ts: Terms,
    d: Candidate[outer, ps, level, ts], ok: Small[bound(outer, ps, level, ts, d), n],
) -> Dec[Admitted[outer, ps, level, ts]]:
    return admit(n, low, tower, outer, ps, level, ts, d, ok)
'''


def test_positivity_with_no_fuel_after_type_checking():
    Session()._check_source("<inductive>", "inductive", CLAIMS)


def classify(ps, fields):
    d = prepare(5, Nil(), Empty_(), ps, 0, fields)
    assert isinstance(d, Just)
    inputs = Nil(), ps, 0, fields, d.value
    n = ind.bound(*inputs)
    return ind.admit(n, None, tower_at(n), *inputs, small_same(n))


def test_two_non_records_now_give_opposite_inductive_verdicts():
    for t, verdict in [(V(0), Yes), (P(V(0), V(1)), No)]:
        assert isinstance(record(row(), 0, row(t)), No)
        assert isinstance(classify(row(), row(t)), verdict)


def test_telescope_scope_and_normalization_before_positivity():
    for ts in [
        row(), row(N(), V(1)), row(P(N(), V(1))), row(P(A(L(S(0), N()), V(0)), V(1))),
    ]:
        assert isinstance(classify(row(), ts), Yes)
    for ts in [
        row(N(), P(V(1), N())), row(P(P(V(0), N()), N())), row(P(A(L(S(0), V(0)), V(0)), N())),
    ]:
        assert isinstance(classify(row(), ts), No)
    assert prepare(5, Nil(), Empty_(), row(), 0, row(Z())) == Nothing()


@pytest.mark.parametrize("changed", [True, False])
def test_uniform_parameters_after_a_field_and_under_a_function(changed):
    arg = N() if changed else V(2)
    verdict = classify(row(S(0)), row(V(0), P(V(1), A(V(3), arg))))
    assert isinstance(verdict, No if changed else Yes)
    k = Kernel()
    data(k, "N", [], [], [])
    rec = app(C("D"), C("N") if changed else var("A"))
    cs = [("roll", [("x", var("A")), ("f", fn(var("A"), rec))], [])]
    if changed:
        with pytest.raises(KernelError, match="changes a parameter"):
            data(k, "D", [("A", TYPE)], [], cs)
        assert "D" not in k.sig.datas
    else:
        data(k, "D", [("A", TYPE)], [], cs)
        assert not recheck(certificate_lines(k)).checker.families["D"].record


def test_a_higher_order_parameter_may_be_eta_expanded():
    ps = row(P(N(), S(0)))
    assert isinstance(classify(ps, row(A(V(1), L(N(), A(V(1), V(0)))))), Yes)
    assert isinstance(classify(ps, row(A(V(1), L(N(), N())))), No)
    k = Kernel()
    data(k, "N", [], [], [])
    ref = app(C("D"), lam("n", C("N"), app(var("F"), var("n"))))
    data(k, "D", [("F", fn(C("N"), TYPE))], [], [("roll", [("x", ref)], [])])
    assert not recheck(certificate_lines(k)).checker.families["D"].record
