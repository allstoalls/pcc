"""Discharge each finite normalization request by the existing tower proof."""
from __future__ import annotations

from pcc.proof import rules_schedule as schedule
from pcc.proof.prelude import Just, Nil, Nothing, Refl
from pcc.proof.rules_check import infer
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, V, Z
from tests.proof.test_rules_decide_total import tower_at

CLAIMS = '''
from pcc.proof.prelude import Eq, Just
from pcc.proof.rules_fits import Small
from pcc.proof.rules_schedule import Budget, Plan, agreement, bounds, execute
from pcc.proof.runtime import Nat, Type


def sufficient[A: Type](p: Plan[A]) -> Plan[Budget[A, p]]:
    return bounds(p)


def larger_budgets[A: Type](p: Plan[A], b: Budget[A, p], n: Nat, m: Nat, d: Small[b.depth, n], f: Small[b.fuel, m]) -> Eq[
    execute(n, m, p), Just(b.value)
]:
    return b.enough(n)(m)(d)(f)


def unique[A: Type](p: Plan[A], x: Budget[A, p], y: Budget[A, p]) -> Eq[x.value, y.value]:
    return agreement(p, x, y)
'''


def solve(p):
    towers = {}
    while isinstance(p, schedule.Ask):
        inputs = p.ctx, p.term, p.type_, p.valid, p.typed
        n = schedule.request_height(*inputs)
        if n not in towers:
            towers[n] = tower_at(n)
        p = p.more(schedule.answer(n, None, towers[n], *inputs, small_same(n)))
    assert isinstance(p, schedule.Done)
    return p.value


def query(t, more):
    found = infer(4, Nil(), t, Empty_()).value
    return schedule.Ask(Nil(), t, found.witness, Empty_(), found.proof, more)


def test_budget_and_uniqueness():
    Session()._check_source("<requests>", "requests", CLAIMS)


def test_depth_and_fuel_are_independent():
    redex = A(L(N(), V(0)), Z())
    p = query(redex, lambda a: query(a.witness, lambda b: schedule.Done(b.witness)))
    b = solve(schedule.bounds(p))
    assert (b.depth, b.fuel, b.value) == (2, 1, Z())
    assert schedule.execute(1, 10, p) == Nothing()
    assert schedule.execute(3, 0, p) == Nothing()
    assert schedule.execute(2, 1, p) == schedule.execute(5, 4, p) == Just(Z())
    assert b.enough(2)(1)(Refl())(Refl()) == Refl()
    assert schedule.agreement(p, b, b) == Refl()
