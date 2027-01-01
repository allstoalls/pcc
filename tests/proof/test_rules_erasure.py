"""Beta simulation, substitution, product inversion and head separation."""
from __future__ import annotations

from pcc.proof import rules_erasure as erasure
from pcc.proof.prelude import Refl
from pcc.proof.rules_eta import expand
from pcc.proof.rules_extensional import EEta
from pcc.proof.rules_reduction import ParBeta, par_same
from pcc.proof.rules_terms import App, Lam, Num, Prod, Sort, Var
from pcc.proof.session import Session

CLAIMS = '''
from pcc.proof.prelude import And, Empty, Eq
from pcc.proof.rules_erasure import (
    Blocked, Ext, apart_num_prod, apart_num_sort, apart_sort_prod, beta, blocked_prod, erase, ext_products, ext_sorts, ext_subst, reflect,
)
from pcc.proof.rules_reduction import Alike
from pcc.proof.rules_terms import App, Num, Prod, Sort, Subst, Term, Var, shift, subst
from pcc.proof.runtime import Nat


def simulated(t: Term, u: Term, e: Alike[t, u]) -> Ext[t, u]:
    return beta(t, u, e)


def substituted(s: Subst, t: Term, u: Term, e: Ext[t, u]) -> Ext[subst(s, t), subst(s, u)]:
    return ext_subst(s, t, u, e)


def fresh(f: Term, g: Term, e: Ext[App(shift(f), Var(0)), App(shift(g), Var(0))]) -> Ext[f, g]:
    return reflect(f, g, e)


def inverted(a: Term, b: Term, c: Term, d: Term, e: Ext[Prod(a, b), Prod(c, d)]) -> And[Ext[a, c], Ext[b, d]]:
    return ext_products(a, b, c, d, e)


def same_level(i: Nat, j: Nat, e: Ext[Sort(i), Sort(j)]) -> Eq[Sort(i), Sort(j)]:
    return ext_sorts(i, j, e)


def apart(i: Nat, a: Term, b: Term, e: Ext[Sort(i), Prod(a, b)]) -> Empty:
    return apart_sort_prod(i, a, b, e)


def stuck(t: Term, a: Term, b: Term, h: Blocked(erase(t)), e: Ext[t, Prod(a, b)]) -> Empty:
    return blocked_prod(t, a, b, h, e)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_only_the_lambda_annotation_disappears():
    a, b = Prod(Sort(1), Num()), Prod(Num(), Sort(1))
    assert erasure.erase(Lam(a, b)) == Lam(Num(), b)
    assert erasure.erase(Prod(a, b)) == Prod(a, b)
    f = Lam(Sort(1), Var(0))
    assert erasure.contract(f) == EEta(erasure.erase(f), Refl(), erasure.still(erasure.erase(f)))
    assert erasure.erase(expand(Num(), f)) == expand(Num(), erasure.erase(f))


def test_beta_uses_the_erased_argument():
    value = Lam(Sort(0), Var(0))
    redex = App(Lam(Sort(1), Var(0)), value)
    step = erasure.embed(redex, value, ParBeta(par_same(Var(0)), par_same(value)))
    assert step.arg == Lam(Num(), Var(0))
    assert step.body == Var(0)
