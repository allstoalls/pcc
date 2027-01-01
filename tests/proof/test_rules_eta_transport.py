"""Actual membership after a filled substitution, including a computing family."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_check, rules_eta_index as index, rules_eta_transport as transport, rules_normal as model
from pcc.proof.prelude import Both, Just, Nil, Pair, Refl
from pcc.proof.rules_consistent import height, within_height, within_more
from pcc.proof.rules_eta import expand
from pcc.proof.rules_reduction import alike_reduct, alike_same
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Var, Zero, ids, subst
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import CheckError, Session
from tests.proof.test_rules_decide_total import tower_at

CLAIMS = '''
from pcc.proof.prelude import List
from pcc.proof.rules_consistent import Within
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_eta_index import IndexAgreement
from pcc.proof.rules_eta_transport import applications, transport
from pcc.proof.rules_normal import ext_meaning
from pcc.proof.rules_normal import Belongs, Filled, Means, Tower
from pcc.proof.rules_terms import App, Sort, Subst, Term, subst
from pcc.proof.rules_typing import Typed
from pcc.proof.runtime import Fn, Level, Nat, Type


def any_head[ctx: List[Term], c: Term, i: Nat](
    q: Term, f: Term, g: Term, e: IndexAgreement[ctx, q, c, i, f, g], s: Subst,
) -> Ext[subst(s, App(q, f)), subst(s, App(q, g))]:
    return applications(q, f, g, e, s)


def arbitrary_readings[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, b: Term, P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], e: Ext[a, b], r: Means[n, low, a, P],
    s: Means[n, low, b, Q], t: Term, m: P(t),
) -> Q(t):
    return ext_meaning(n, low, a, b, P, Q, e, r, s, t, m)


def after_substitution[u: Level, c: Term](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], s: Subst, filled: Filled[n, low, ctx, s],
    q: Term, f: Term, g: Term, i: Nat, e: IndexAgreement[ctx, q, c, i, f, g],
    d: Typed[ctx, App(q, g), Sort(i)], ok: Within(n, Sort(i), d), t: Term, member: Belongs[n, low, subst(s, App(q, f)), t],
) -> Belongs[n, low, subst(s, App(q, g)), t]:
    return transport(n, low, tower, ctx, s, filled, q, f, g, i, e, d, ok, t, member)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_unrelated_readings_are_refused():
    text = Path(model.__file__).read_text()
    old = "e: Ext[a, a1], r: Means"
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<unrelated>", "unrelated", text.replace(old, "e: Ext[a, a], r: Means"))


def family():
    """At f use Num for f(0) = 0, and a product for a successor."""
    return Lam(index.FUN, Rec(
        Lam(Num(), Sort(0)), Num(), Lam(Num(), Lam(Sort(0), index.FUN)), App(Var(0), Zero()),
    ))


def test_the_result_really_depends_on_the_index():
    assert rules_check.settle(5, App(family(), Lam(Num(), Zero()))) == Num()
    assert rules_check.settle(5, App(family(), Lam(Num(), Succ(Zero())))) == Prod(Num(), Num())


@pytest.mark.parametrize("head", [index.CONSTANT, family()])
def test_a_member_survives_substitution_of_a_computing_head(head):
    n = 4
    tower = tower_at(n)

    def within(a, d):
        assert height(a, d) <= n
        return within_more(height(a, d), n, Refl(), a, d, within_height(a, d))

    def closed(term, a):
        found = rules_check.infer(8, Nil(), term, Empty_())
        assert isinstance(found, Just) and rules_check.settle(8, found.value.witness) == a
        kind = rules_check.as_universe(8, Nil(), a, rules_check.infer(8, Nil(), a, Empty_()))
        assert isinstance(kind, Just)
        typed = rules_check.has_type(8, Nil(), term, a, kind.value.witness, kind.value.proof, found)
        assert isinstance(typed, Just)
        return model.belongs(n, None, tower, Nil(), term, a, typed.value, within(a, typed.value), ids, lambda x: None)

    values = (Lam(Num(), Var(0)), head)
    fillings = (closed(values[0], index.FUN), closed(values[1], index.FAMILY))
    sigma = lambda x: values[x]
    filled = lambda x: lambda a: lambda at: fillings[x]
    f, g, q = Var(0), expand(Num(), Var(0)), Var(1)
    source, target = subst(sigma, App(q, f)), subst(sigma, App(q, g))
    assert rules_check.settle(8, source) == rules_check.settle(8, target) == Num()
    source_reading = model.MeansNum(alike_reduct(source, rules_check.settles(8, source)), lambda t: lambda x: x, lambda t: lambda x: x)
    member = Pair(lambda t: model.Counts[t], Both(source_reading, model.CountsZero(alike_same(Zero()))))
    evidence = index.expanded_index()
    d = index.endpoints(index.FUN, 0, evidence).right
    result = transport.transport(
        n, None, tower, index.CONTEXT, sigma, filled, q, f, g, 0, evidence, d, within(Sort(0), d), Zero(), member,
    )
    assert isinstance(result.proof.left, model.MeansNum)
    assert isinstance(result.proof.left.there(Zero())(result.proof.right), model.CountsZero)
