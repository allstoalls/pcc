"""Decide comparison equality on normal terms, including open indices."""
from __future__ import annotations

from pcc.proof.prelude import No, Yes
from pcc.proof.rules_normal import NeApp, NeVar, NfLam, NfNeutral, NfNum
from pcc.proof.rules_short import short
from pcc.proof.rules_short_normal import ext_decided
from pcc.proof.rules_terms import App, Lam, Num, Prod, Sort, Var
from pcc.proof.session import Session

CLAIMS = '''
from pcc.proof.prelude import Dec, Eq
from pcc.proof.rules_erasure import Ext, erase
from pcc.proof.rules_extensional import Path
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_short import short, short_path
from pcc.proof.rules_short_normal import Canonical, canonical, ext_decided, one_short
from pcc.proof.rules_terms import Term


def reachable(t: Term) -> Path[erase(t), short(t)]:
    return short_path(t)


def fixed(t: Term, h: Normal[t]) -> Canonical[short(t)]:
    return canonical(t, h)


def necessary(t: Term, u: Term, ht: Normal[t], hu: Normal[u], e: Ext[t, u]) -> Eq[short(t), short(u)]:
    return one_short(t, u, ht, hu, e)


def decide(t: Term, u: Term, ht: Normal[t], hu: Normal[u]) -> Dec[Ext[t, u]]:
    return ext_decided(t, u, ht, hu)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_expansion_in_a_family_and_a_distinct_index():
    q, f = Var(2), Var(1)
    x = Lam(Num(), App(Var(2), Var(0)))
    v = NfNeutral(NeVar())
    hx = NfLam(NfNum(), NfNeutral(NeApp(NeVar(), v)))
    left = NfNeutral(NeApp(NeVar(), hx))
    right = NfNeutral(NeApp(NeVar(), v))
    assert isinstance(ext_decided(App(q, x), App(q, f), left, right), Yes)
    assert isinstance(ext_decided(App(q, x), App(q, Var(0)), left, right), No)


def test_freshness_is_required_even_below_another_binder():
    captured = Lam(Num(), App(App(Var(1), Var(0)), Var(0)))
    assert short(captured) == captured
    twice = Lam(Num(), Lam(Num(), App(App(Var(2), Var(1)), Var(0))))
    assert short(twice) == Var(0)
    assert short(Prod(Sort(3), twice)) == Prod(Sort(3), Var(0))
