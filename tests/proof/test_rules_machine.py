"""Evaluation steps preserve reduction and yield typed normal forms."""
from __future__ import annotations

from pcc.proof import rules_machine as checked
from pcc.proof.inspection import tower_at
from pcc.proof.kernel import Context
from pcc.proof.prelude import Cons, Nil, No, Yes
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_normal import ground
from pcc.proof.rules_terms import Rec, put_in
from pcc.proof.rules_typing import Empty_, More, OfNum
from pcc.proof.session import Session
from pcc.proof.terms import var
from tests.proof.test_rules import A, L, N, P, S, Su, V, Z, from_core, kernel_with_numbers, to_core

CLAIMS = '''
from pcc.proof.prelude import Dec
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_machine import Reading, Value, apply_closure, convert, evaluate, execute, fresh_body, open_at
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_record import Terms
from pcc.proof.rules_terms import Subst, Term, exts, put_in, subst
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def raw[u: Level](
    ctx: Terms, v: Valid[ctx], d: Nat, t: Term, low: Fn[Nat, Term, Type[u]], tower: Tower[bound(v, t), low],
) -> Dec[Reading[ctx, t]]:
    return execute(ctx, v, d, t, low, tower)


def env(d: Nat, s: Subst, t: Term) -> Value[subst(s, t)]:
    return evaluate(d, s, t)


def closure(d: Nat, s: Subst, b: Term, a: Term) -> Value[put_in(fresh_body(s, b), a)]:
    return apply_closure(d, s, b, a)


def fresh(d: Nat, s: Subst, b: Term) -> Value[subst(lambda i: exts(s, i), b)]:
    return open_at(d, s, b)


def comparison(ctx: Terms, a: Term, b: Term, x: Reading[ctx, a], y: Reading[ctx, b]) -> Dec[Ext[a, b]]:
    return convert(ctx, a, b, x, y)
'''


def test_total_evaluation_claims():
    Session()._check_source("<machine-steps>", "machine_steps", CLAIMS)


def test_actual_machine_forcing_and_neutral_recursion():
    m = kernel_with_numbers().machine(Context())
    ctx, v = Cons(N(), Nil()), More(0, Empty_(), OfNum())
    for t in [
        S(0), N(), Z(), Su(V(0)), A(L(N(), V(0)), V(0)), L(N(), V(1)), P(N(), N()),
        *(Rec(L(N(), N()), Z(), L(N(), L(N(), Su(V(0)))), n) for n in [Z(), Su(Su(Z())), V(0)]),
    ]:
        r = checked.execute(ctx, v, 1, t, None, tower_at([ground()], bound(v, t)))
        assert isinstance(r, Yes)
        live = m.force(m.evaluate(to_core(t), (var(0),)))
        assert r.proof.halted.witness == from_core(m.quote(live, 1))
    bad = A(Z(), Z())
    assert isinstance(checked.execute(ctx, v, 1, bad, None, tower_at([ground()], bound(v, bad))), No)


def test_fresh_and_substituted_arguments_in_a_saved_environment():
    m = kernel_with_numbers().machine(Context())
    def s(_):
        return Su(Z())

    saved = m.evaluate(to_core(s(0)), ())
    v = More(0, Empty_(), OfNum())
    for body in [V(0), V(1), L(N(), V(2)), A(L(N(), V(1)), V(1))]:
        live = m.evaluate(to_core(L(N(), body)), (saved,))
        fresh = checked.fresh_body(s, body)
        opened = checked.opened(Cons(N(), Nil()), v, 0, s, body, None, tower_at([ground()], bound(v, fresh)))
        assert opened.proof.halted.witness == from_core(m.quote(m.apply_closure(live.closure, var(0)), 1))
        t = put_in(fresh, Z())
        result = checked.applied(Nil(), Empty_(), 0, s, body, Z(), None, tower_at([ground()], bound(Empty_(), t)))
        zero = m.evaluate(to_core(Z()), ())
        assert result.proof.halted.witness == from_core(m.quote(m.apply_closure(live.closure, zero), 0))
