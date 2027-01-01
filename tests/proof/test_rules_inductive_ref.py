"""De Bruijn scope, conversion and strictly positive occurrences."""
from __future__ import annotations

from pcc.proof.rules_inductive_ref import reference, view
from pcc.proof.rules_strict import accepts
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, V

CLAIMS = '''
from pcc.proof.prelude import Empty, Eq, Refl
from pcc.proof.rules_inductive_ref import Positive, accepts_field, field, view
from pcc.proof.rules_normal import NeVar, NfNeutral, NfProd, Normal
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_strict import accepts
from pcc.proof.rules_terms import App, Lam, Num, Prod, Term, Var
from pcc.proof.runtime import Nat


def sufficient(p: Nat, i: Nat, t: Term, h: Eq[accepts(view(p, i, t)), True]) -> Positive(p, i, t):
    return field(p, i, t, h)


def necessary(p: Nat, i: Nat, t: Term, nf: Normal[t], h: Positive(p, i, t)) -> Eq[accepts(view(p, i, t)), True]:
    return accepts_field(p, i, t, nf, h)


def roll() -> Positive(0, 0, Var(0)):
    return field(0, 0, Var(0), Refl())


def bad(h: Positive(0, 0, Prod(Var(0), Var(1)))) -> Empty:
    return contradiction(accepts_field(0, 0, Prod(Var(0), Var(1)), NfProd(NfNeutral(NeVar()), NfNeutral(NeVar())), h))


def eta() -> Positive(1, 0, App(Var(1), Lam(Num(), App(Var(1), Var(0))))):
    return field(1, 0, App(Var(1), Lam(Num(), App(Var(1), Var(0)))), Refl())
'''


def test_the_core_criterion_and_examples_are_proved():
    Session()._check_source("<recursive>", "recursive", CLAIMS)


def test_reference_tracks_the_parameter_order_under_more_binders():
    assert reference(3, 2) == A(A(A(V(5), V(4)), V(3)), V(2))
    for p in range(4):
        for i in range(4):
            assert accepts(view(p, i, reference(p, i)))
            assert accepts(view(p, i, P(N(), P(N(), reference(p, i + 2)))))
            assert not accepts(view(p, i, P(reference(p, i), N())))
            assert not accepts(view(p, i, P(P(reference(p, i), N()), N())))


def test_parameter_conversion_accepts_eta_and_rejects_other_arguments():
    assert accepts(view(1, 0, A(V(1), L(N(), A(V(1), V(0))))))
    assert not accepts(view(1, 0, A(V(1), L(N(), N()))))
    assert not accepts(view(2, 0, A(A(V(2), V(0)), V(1))))
    assert not accepts(view(1, 0, V(1)))
