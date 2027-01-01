"""Lift a comparison path to ordinary computation on annotated syntax."""
from __future__ import annotations

from pcc.proof import rules_check, rules_erasure, rules_eta_lift as lift
from pcc.proof.prelude import Just, Nil, Refl
from pcc.proof.rules_extensional import EApp, EBeta, EEta, EVar, EZero, Next, Stop
from pcc.proof.rules_reduction import Go, ParBeta, Stay, par_same
from pcc.proof.rules_terms import App, Lam, Num, Prod, Sort, Var, Zero
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session

CLAIMS = '''
from pcc.proof.prelude import And, Exists, List
from pcc.proof.rules_erasure import Ext, erase
from pcc.proof.rules_eta_lift import Short, erased, lift_path, reaches_num, reaches_product, reaches_sort
from pcc.proof.rules_extensional import Path
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_terms import Num, Prod, Sort, Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Nat


def lifted(ctx: List[Term], valid: Valid[ctx], t: Term, a: Term, d: Typed[ctx, t, a], k: Term, run: Path[erase(t), k]) -> Exists[
    Term, lambda u: And[Pars[t, u], Short[u, k]]
]:
    return lift_path(ctx, valid, t, a, d, erase(t), k, erased(t), run)


def universe(ctx: List[Term], valid: Valid[ctx], a: Term, i: Nat, d: Typed[ctx, a, Sort(i)], j: Nat, e: Ext[a, Sort(j)]) -> Pars[a, Sort(j)]:
    return reaches_sort(ctx, valid, a, i, d, j, e)


def numbers(ctx: List[Term], valid: Valid[ctx], a: Term, i: Nat, d: Typed[ctx, a, Sort(i)], e: Ext[a, Num()]) -> Pars[a, Num()]:
    return reaches_num(ctx, valid, a, i, d, e)


def product(ctx: List[Term], valid: Valid[ctx], a: Term, i: Nat, d: Typed[ctx, a, Sort(i)], b: Term, c: Term, e: Ext[a, Prod(b, c)]) -> Exists[
    Term, lambda p: Exists[Term, lambda q: Pars[a, Prod(p, q)]]
]:
    return reaches_product(ctx, valid, a, i, d, b, c, e)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_eta_then_beta_lifts_even_when_the_head_was_expanded():
    identity = Lam(Num(), Var(0))
    fn = Lam(Num(), App(identity, Var(0)))
    term = App(fn, Zero())
    found = rules_check.infer(3, Nil(), term, Empty_())
    assert isinstance(found, Just) and found.value.witness == Num()
    x = EApp(EEta(identity, Refl(), rules_erasure.still(identity)), EZero())
    y = EBeta(Var(0), Zero(), EVar(), EZero(), Refl())
    run = Next(App(identity, Zero()), x, Next(Zero(), y, Stop()))
    lifted = lift.lift_path(Nil(), Empty_(), term, Num(), found.value.proof, term, Zero(), lift.erased(term), run)
    assert lifted.witness == Zero()
    assert isinstance(lifted.proof.left, Go)


def test_lifting_restores_the_original_product_domain():
    domain = App(Lam(Sort(0), Var(0)), Num())
    value = Prod(domain, Num())
    term = App(Lam(Sort(0), Var(0)), value)
    found = rules_check.infer(3, Nil(), term, Empty_())
    assert isinstance(found, Just) and found.value.witness == Sort(0)
    path = Go(ParBeta(par_same(Var(0)), par_same(value)), Stay())
    comparison = rules_erasure.embed_path(term, value, path)
    lifted = lift.lift_path(Nil(), Empty_(), term, Sort(0), found.value.proof, rules_erasure.erase(term),
                            rules_erasure.erase(value), lift.erased(term), comparison)
    assert lifted.witness == value
    assert lifted.witness != rules_erasure.erase(value)
