"""Inspecting an occupied slot descends even after opening a long telescope."""
from __future__ import annotations

from pcc.proof import rules_open_depth as depth
from pcc.proof.prelude import Nil
from pcc.proof.rules_check import infer
from pcc.proof.rules_observe import opened
from pcc.proof.rules_record_check import check_scope
from pcc.proof.rules_spine import normal, run
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, V
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Eq, Just
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_open_depth import Opened, cost, open_normal, smaller
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_terms import App, Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Nat, suc


def bounded(ctx: Terms, i: Nat, k: Term, t: Term, nf: Normal[t], valid: Valid[ctx], d: Typed[ctx, t, k]) -> Opened[i, k, t]:
    return open_normal(ctx, i, k, t, nf, valid, d)


def decrease(i: Nat, f: Term, x: Term, rest: Terms, hit: Eq[occurrence(i, Just(x)), True]) -> Small[
    suc(cost(i, x)), cost(i, apply(App(f, x), rest))
]:
    return smaller(i, f, x, rest, hit)
'''


def test_checked_opening_and_strict_decrease():
    Session()._check_source("<depth>", "depth", CLAIMS)


def test_open_neutral_retains_cost_regardless_of_arity():
    for n in range(1, 7):
        kind = S(0)
        for _ in range(n):
            kind = P(N(), kind)
        ctx = row(kind)
        valid = check_scope(3, Nil(), Empty_(), ctx).value
        x = V(0)
        d = infer(3, ctx, x, valid).value
        r = depth.open_normal(ctx, 0, d.witness, x, normal(x).value, valid, d.proof)
        assert r.witness == opened(kind, x)
        assert depth.cost(n, r.witness) == 0 < depth.cost(0, A(V(1), x))


def test_open_two_lambdas_then_visit_the_original_application():
    ctx = row(P(N(), S(0)))
    valid = check_scope(3, Nil(), Empty_(), ctx).value
    x = L(N(), L(N(), A(V(2), V(0))))
    d = infer(3, ctx, x, valid).value
    nf = depth.open_normal(ctx, 0, d.witness, x, normal(x).value, valid, d.proof)
    assert nf.witness == run(4, opened(d.witness, x)).value.witness == A(V(2), V(0))
    assert depth.cost(2, nf.witness) == depth.cost(0, x) < depth.cost(0, A(V(1), x))
