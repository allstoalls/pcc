"""Function eta at a known product and the obstruction to untyped contraction."""
from __future__ import annotations

from pcc.proof import rules_check, rules_eta
from pcc.proof.prelude import Just
from pcc.proof.rules_reduction import develop
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, V, Pair, to_core

CLAIMS = '''
from pcc.proof.prelude import Empty, Eq, List
from pcc.proof.rules_eta import (
    AtProduct, annotation_peak, apply_expansion, eta, expand, expand_typed, instantiate, no_common_reduct, rename_expand, subst_expand,
)
from pcc.proof.rules_reduction import Alike, Par
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rename, Sort, Subst, Term, Var, rename, subst
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import suc


def typed(ctx: List[Term], a: Term, b: Term, f: Term, v: Valid[ctx], d: Typed[ctx, f, Prod(a, b)]) -> Typed[
    ctx, Lam(a, App(rename(lambda x: suc(x), f), Var(0))), Prod(a, b)
]:
    return expand_typed(ctx, a, b, f, v, d)


def renamed(r: Rename, a: Term, f: Term) -> Eq[rename(r, expand(a, f)), expand(rename(r, a), rename(r, f))]:
    return rename_expand(r, a, f)


def replaced(s: Subst, a: Term, f: Term) -> Eq[subst(s, expand(a, f)), expand(subst(s, a), subst(s, f))]:
    return subst_expand(s, a, f)


def applied(a: Term, f: Term, m: Term) -> Alike[App(expand(a, f), m), App(f, m)]:
    return apply_expansion(a, f, m)


def observed(ctx: List[Term], a: Term, b: Term, f: Term, v: Valid[ctx], d: Typed[ctx, f, Prod(a, b)]) -> AtProduct[ctx, a, b, f, expand(a, f)]:
    return eta(ctx, a, b, f, v, d)


def at_any_argument[ctx: List[Term], a: Term, b: Term](f: Term, g: Term, m: Term, e: AtProduct[ctx, a, b, f, g]) -> Alike[App(f, m), App(g, m)]:
    return instantiate(f, g, m, e)


def beta_under_the_binder() -> Par[expand(Num(), Lam(Sort(0), Var(0))), Lam(Num(), Var(0))]:
    return annotation_peak()


def distinct(e: Alike[Lam(Num(), Var(0)), Lam(Sort(0), Var(0))]) -> Empty:
    return no_common_reduct(e)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_result_type_depends_on_the_fresh_argument():
    pair = Pair(P(S(0), P(V(0), V(1))))
    f = V(0)
    expanded = rules_eta.expand(S(0), f)
    fn = rules_check.infer(2, pair.model, f, pair.valid)
    assert isinstance(fn, Just)
    expected = P(S(0), P(V(0), V(1)))
    assert pair.proved_type(expanded) == pair.kernel_type(expanded) == expected
    observed = rules_eta.eta(pair.model, S(0), P(V(0), V(1)), f, pair.valid, fn.value.proof)
    rules_eta.instantiate(f, expanded, N(), observed)
    machine = pair.kernel.machine(pair.ctx)
    assert machine.conv(machine.evaluate(to_core(f), pair.ctx.env()), machine.evaluate(to_core(expanded), pair.ctx.env()), pair.ctx.size)


def test_unrestricted_contraction_would_forget_the_annotation():
    identity = L(S(0), V(0))
    peak = rules_eta.expand(N(), identity)
    assert peak == L(N(), A(identity, V(0)))
    assert develop(peak) == L(N(), V(0)) != identity
    pair = Pair()
    assert pair.proved_type(peak) is None and pair.kernel_type(peak) is None
