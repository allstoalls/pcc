"""One request decides both inference and the two formation questions."""
from __future__ import annotations

from pcc.proof.prelude import Cons, Nil, No, Yes
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_normal import ground, taller
from pcc.proof.rules_raw_query import IllTyped, Inferred, at_level, query, universe
from pcc.proof.rules_typing import Empty_, More, OfSort
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, S, V, Z

CLAIMS = '''
from pcc.proof.prelude import Dec
from pcc.proof.rules_check import Universe
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_raw_query import Reply, at_level, query, universe
from pcc.proof.rules_record import Terms
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def infer[u: Level](
    ctx: Terms, v: Valid[ctx], t: Term, low: Fn[Nat, Term, Type[u]], tower: Tower[bound(v, t), low],
) -> Reply[ctx, t]:
    return query(ctx, v, t, low, tower)


def any_level(ctx: Terms, v: Valid[ctx], t: Term, answer: Reply[ctx, t]) -> Dec[Universe[ctx, t]]:
    return universe(ctx, v, t, answer)


def specified(ctx: Terms, t: Term, i: Nat, answer: Reply[ctx, t]) -> Dec[Typed[ctx, t, Sort(i)]]:
    return at_level(ctx, t, i, answer)
'''


def test_total_query_interfaces():
    Session()._check_source("<raw-query>", "raw_query", CLAIMS)


def ask(ctx, v, t):
    tower = ground()
    for i in range(bound(v, t)):
        tower = taller(i, None, tower)
    return query(ctx, v, t, None, tower)


def test_ill_typed_and_well_typed_non_type_are_distinct():
    ctx, v = Nil(), Empty_()
    for t in [V(0), A(Z(), Z()), Z()]:
        r = ask(ctx, v, t)
        assert isinstance(r, Inferred if t == Z() else IllTyped)
        assert isinstance(universe(ctx, v, t, r), No)
        assert isinstance(at_level(ctx, t, 4, r), No)


def test_principal_level_and_reduction_in_context():
    ctx, v = Cons(S(3), Nil()), More(4, Empty_(), OfSort())
    t = A(L(S(3), V(0)), V(0))
    r = ask(ctx, v, t)
    assert r.term.witness == V(0)
    assert r.type_form.witness == S(3)
    assert isinstance(universe(ctx, v, t, r), Yes)
    for level in range(6):
        assert isinstance(at_level(ctx, t, level, r), Yes if level >= 3 else No)
    assert isinstance(at_level(ctx, N(), 0, ask(ctx, v, N())), Yes)
