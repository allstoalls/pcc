"""Comparison at multiple products, including a type that computes to a product."""
from __future__ import annotations

from pcc.proof import rules_check, rules_eta_compare, rules_eta_results
from pcc.proof.prelude import Just, No, Refl, Yes
from pcc.proof.rules_consistent import height, within_height, within_more
from pcc.proof.rules_normal import valid_height, valid_more, valid_within_height
from pcc.proof.session import Session
from tests.proof.test_rules import A, FUEL, L, N, P, S, V, Z, Pair, to_core
from tests.proof.test_rules_decide_total import tower_at

CLAIMS = '''
from pcc.proof.prelude import And, Dec, Exists, List
from pcc.proof.rules_consistent import Within
from pcc.proof.rules_eta import expand
from pcc.proof.rules_eta_results import AtType, decide_at_type, eta_at_type, observations, rename_at_type, subst_at_type
from pcc.proof.rules_normal import Halts, Normal, Tower, ValidWithin
from pcc.proof.rules_reduction import Alike, Pars
from pcc.proof.rules_terms import Prod, Rename, Subst, Term, rename, subst
from pcc.proof.rules_typing import Fills, Renames, Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def comparison[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    c: Term, f: Term, g: Term, df: Typed[ctx, f, c], dg: Typed[ctx, g, c], one: Within(n, c, df), two: Within(n, c, dg),
) -> Dec[And[Typed[ctx, f, c], And[Typed[ctx, g, c], Exists[Term, lambda k: And[
    Pars[c, k], And[Normal[k], Alike[observations(k, f), observations(k, g)]]
]]]]]:
    return decide_at_type(n, low, tower, ctx, valid, fine, c, f, g, df, dg, one, two)


def expansion(ctx: List[Term], a: Term, b: Term, f: Term, v: Valid[ctx], d: Typed[ctx, f, Prod(a, b)], h: Halts[Prod(a, b)]) -> AtType[
    ctx, Prod(a, b), f, expand(a, f)
]:
    return eta_at_type(ctx, a, b, f, v, d, h)


def lifted(
    ctx: List[Term], new: List[Term], r: Rename, ok: Renames(ctx, new, r), c: Term, f: Term, g: Term,
    h: Halts[rename(r, c)], e: AtType[ctx, c, f, g],
) -> AtType[new, rename(r, c), rename(r, f), rename(r, g)]:
    return rename_at_type(ctx, new, r, ok, c, f, g, h, e)


def replaced(
    ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), c: Term, f: Term, g: Term,
    h: Halts[subst(s, c)], e: AtType[ctx, c, f, g],
) -> AtType[new, subst(s, c), subst(s, f), subst(s, g)]:
    return subst_at_type(ctx, new, s, ok, c, f, g, h, e)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def compare_at(pair, c, f, g):
    ctx, valid = pair.model, pair.valid
    sort = rules_check.as_universe(FUEL, ctx, c, rules_check.infer(FUEL, ctx, c, valid))
    assert isinstance(sort, Just)

    def at(t):
        found = rules_check.infer(FUEL, ctx, t, valid)
        answer = rules_check.has_type(FUEL, ctx, t, c, sort.value.witness, sort.value.proof, found)
        assert isinstance(answer, Just)
        return answer.value

    df, dg = at(f), at(g)
    n = max(valid_height(valid), height(c, df), height(c, dg))
    fine = valid_more(valid_height(valid), n, Refl(), valid, valid_within_height(valid))

    def inside(d):
        return within_more(height(c, d), n, Refl(), c, d, within_height(c, d))

    answer = rules_eta_results.decide_at_type(n, None, tower_at(n), ctx, valid, fine, c, f, g, df, dg, inside(df), inside(dg))
    machine = pair.kernel.machine(pair.ctx)
    same = machine.conv(machine.evaluate(to_core(f), pair.ctx.env()), machine.evaluate(to_core(g), pair.ctx.env()), pair.ctx.size)
    assert same == isinstance(answer, Yes)
    return answer


def test_two_fresh_applications_are_needed():
    c = P(N(), P(N(), N()))
    pair = Pair(c)
    f = V(0)
    g = L(N(), L(N(), A(A(V(2), V(1)), V(0))))
    left = rules_check.infer(FUEL, pair.model, f, pair.valid)
    right = rules_check.infer(FUEL, pair.model, g, pair.valid)
    assert isinstance(left, Just) and isinstance(right, Just)
    assert left.value.witness == right.value.witness == c
    df, dg = left.value.proof, right.value.proof
    n = rules_eta_compare.comparison_height(pair.valid, N(), P(N(), N()), df, dg)
    single = rules_eta_compare.at_height(pair.model, pair.valid, N(), P(N(), N()), f, g, df, dg, None, tower_at(n))
    assert isinstance(single, No)
    assert isinstance(compare_at(pair, c, f, g), Yes)


def test_normalize_the_type_before_observing():
    c = A(L(S(0), V(0)), P(N(), N()))
    pair = Pair(c)
    f = V(0)
    g = L(N(), A(V(1), V(0)))
    answer = compare_at(pair, c, f, g)
    assert isinstance(answer, Yes)
    assert answer.proof.right.right.witness == P(N(), N())


def test_distinct_bodies_at_depth_two():
    c = P(N(), P(N(), N()))
    assert isinstance(compare_at(Pair(), c, L(N(), L(N(), V(1))), L(N(), L(N(), V(0)))), No)
    assert isinstance(compare_at(Pair(), N(), Z(), Z()), Yes)
