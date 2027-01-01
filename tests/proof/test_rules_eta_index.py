"""The neutral family case and the boundary that arbitrary substitution crosses."""
from __future__ import annotations

from pcc.proof import rules_check, rules_eta_index as index
from pcc.proof.prelude import Just, No, Refl, Yes
from pcc.proof.rules_consistent import height, within_height, within_more
from pcc.proof.rules_eta import expand
from pcc.proof.rules_normal import stuck_var, valid_height, valid_more, valid_within_height
from pcc.proof.rules_terms import put_in
from pcc.proof.session import Session
from tests.proof.test_rules import A, FUEL, L, N, P, S, V, Z, Pair, to_core
from tests.proof.test_rules_decide_total import tower_at

CLAIMS = '''
from pcc.proof.prelude import And, Dec, Empty, List, Nil
from pcc.proof.rules_consistent import Within
from pcc.proof.rules_eta import expand
from pcc.proof.rules_eta_index import (
    CONSTANT, CONTEXT, FAMILY, FUN, IndexAgreement, apply_at_expansion, beta_fitting_fails, endpoints,
    expanded_fits, expanded_index, indices, replacement_computes,
    replacement_typed, transport,
)
from pcc.proof.rules_fits import Fits
from pcc.proof.rules_reduction import Alike
from pcc.proof.rules_normal import Halts, Means, NfNum, Stuck, Tower, ValidWithin
from pcc.proof.rules_terms import App, Lam, Num, Prod, Sort, Term, Var, put_in
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def decide_indices[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    q: Term, c: Term, i: Nat, dq: Typed[ctx, q, Prod(c, Sort(i))], stuck: Stuck[q], f: Term, g: Term,
    df: Typed[ctx, f, c], dg: Typed[ctx, g, c], one: Within(n, c, df), two: Within(n, c, dg),
) -> Dec[IndexAgreement[ctx, q, c, i, f, g]]:
    return indices(n, low, tower, ctx, valid, fine, q, c, i, dq, stuck, f, g, df, dg, one, two)


def in_the_model[u: Level, ctx: List[Term], c: Term, i: Nat](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], q: Term, f: Term, g: Term, e: IndexAgreement[ctx, q, c, i, f, g],
    hf: Halts[f], P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], r: Means[n, low, App(q, f), P], s: Means[n, low, App(q, g), Q],
    t: Term, m: P(t),
) -> Q(t):
    return transport(n, low, tower, q, f, g, e, hf, P, Q, r, s, t, m)


def both_are_types() -> And[
    Typed[CONTEXT, App(Var(1), Var(0)), Sort(0)], Typed[CONTEXT, App(Var(1), expand(Num(), Var(0))), Sort(0)]
]:
    return endpoints(FUN, 0, expanded_index())


def beta_alone_does_not_suffice(e: Alike[App(Var(1), expand(Num(), Var(0))), App(Var(1), Var(0))]) -> Empty:
    return beta_fitting_fails(1, 0, Num(), NfNum(), e)


def now_they_fit() -> Fits[App(Var(1), expand(Num(), Var(0))), App(Var(1), Var(0))]:
    return expanded_fits(Var(1), Num(), Var(0))


def apply_to_the_original_argument(
    ctx: List[Term], valid: Valid[ctx], q: Term, a: Term, f: Term, g: Term, m: Term, b: Term,
    dg: Typed[ctx, g, Prod(App(q, f), b)], dm: Typed[ctx, m, App(q, expand(a, f))],
) -> Typed[ctx, App(g, m), put_in(b, m)]:
    return apply_at_expansion(ctx, valid, q, a, f, g, m, b, dg, dm)


def legal_replacement() -> Typed[Nil(), CONSTANT, FAMILY]:
    return replacement_typed()


def no_longer_neutral(h: Stuck[put_in(App(Var(0), Lam(Num(), Var(0))), CONSTANT)]) -> Empty:
    return replacement_computes(h)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def compare(pair, q, c, f, g):
    def typed(t, expected):
        found = rules_check.infer(FUEL, pair.model, t, pair.valid)
        assert isinstance(found, Just) and found.value.witness == expected
        return found.value.proof

    dq, df, dg = typed(q, P(c, S(0))), typed(f, c), typed(g, c)
    n = max(valid_height(pair.valid), height(c, df), height(c, dg))
    fine = valid_more(valid_height(pair.valid), n, Refl(), pair.valid, valid_within_height(pair.valid))

    def inside(d):
        return within_more(height(c, d), n, Refl(), c, d, within_height(c, d))

    answer = index.indices(n, None, tower_at(n), pair.model, pair.valid, fine, q, c, 0, dq, stuck_var(q.index), f, g, df, dg, inside(df), inside(dg))
    machine = pair.kernel.machine(pair.ctx)
    left, right = A(q, f), A(q, g)
    same = machine.conv(machine.evaluate(to_core(left), pair.ctx.env()), machine.evaluate(to_core(right), pair.ctx.env()), pair.ctx.size)
    assert same == isinstance(answer, Yes)
    return answer


def test_the_two_types_in_the_original_context():
    pair = Pair(S(0), P(P(V(0), V(1)), S(0)), P(V(1), V(2)))
    answer = compare(pair, V(1), P(V(2), V(3)), V(0), expand(V(2), V(0)))
    assert isinstance(answer, Yes)


def test_distinct_indices_remain_distinct_even_though_both_types_are_neutral():
    c = P(N(), N())
    pair = Pair(P(c, S(0)))
    assert isinstance(compare(pair, V(0), c, L(N(), V(0)), L(N(), Z())), No)


def test_substituting_for_a_variable_can_destroy_neutrality():
    target = A(V(0), L(N(), V(0)))
    assert rules_check.settle(1, target) == target
    assert rules_check.settle(1, put_in(target, index.CONSTANT)) == N()
