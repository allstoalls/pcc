"""Bounds from paths, including opening at dependent fresh variables."""
from __future__ import annotations

from pcc.proof import rules_run_total as total
from pcc.proof.prelude import Just, Nil, Refl
from pcc.proof.rules_check import infer
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_observe import opened
from pcc.proof.rules_spine import run
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, R, S, Su, V, Z
from tests.proof.test_rules_decide_total import tower_at

CLAIMS = '''
from pcc.proof.prelude import Eq, Exists, Just
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import Halts, Tower
from pcc.proof.rules_observe import opened
from pcc.proof.rules_record import Terms
from pcc.proof.rules_run_total import Bound, opened_bound, required, sufficient
from pcc.proof.rules_spine import run
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type


def eventual(t: Term, h: Halts[t]) -> Exists[Nat, lambda n: Exists[Halts[t], lambda result: Pi[
    Nat, lambda m: Fn[Small[n, m], Eq[run(m, t), Just(result)]]
]]]:
    return sufficient(t, h)


def opened_argument[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: Terms, k: Term, x: Term,
    valid: Valid[ctx], d: Typed[ctx, x, k], ok: Small[required(ctx, k, x, valid, d), n],
) -> Bound[opened(k, x)]:
    return opened_bound(n, low, tower, ctx, k, x, valid, d, ok)
'''


def test_stable_certificate_and_typed_opening():
    Session()._check_source("<total>", "total", CLAIMS)


def stable(t, size):
    n = size.witness
    assert isinstance(run(n, t), Just)
    assert size.proof.witness == run(n, t).value == run(n + 5, t).value
    assert size.proof.proof(n)(small_same(n)) == Refl()


def test_complete_developments_and_stuck_recursion():
    for number in [V(0), Z(), Su(Su(Z()))]:
        t = R(L(N(), N()), Z(), L(N(), L(N(), Su(V(0)))), number)
        stable(t, total.sufficient(t, run(6, t).value))


def test_nested_lambdas_open_with_exact_budget():
    for x in [L(N(), S(0)), L(S(0), L(V(0), V(1))), L(N(), A(L(S(1), V(0)), S(0)))]:
        k = infer(3, Nil(), x, Empty_()).value
        n = total.required(Nil(), k.witness, x, Empty_(), k.proof)
        bound = total.opened_bound(n, None, tower_at(n), Nil(), k.witness, x, Empty_(), k.proof, small_same(n))
        assert bound.witness > 0
        stable(opened(k.witness, x), bound)
