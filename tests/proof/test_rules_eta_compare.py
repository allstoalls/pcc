"""Checked comparison at one product, exercised at the computed height."""
from __future__ import annotations

from pcc.proof import rules_check, rules_eta_compare
from pcc.proof.prelude import Just, No, Yes
from pcc.proof.rules_eta import expand, instantiate
from pcc.proof.session import Session
from tests.proof.test_rules import FUEL, L, N, P, S, V, Z, Pair, to_core
from tests.proof.test_rules_decide_total import tower_at

CLAIMS = '''
from pcc.proof.prelude import Dec, List
from pcc.proof.rules_consistent import Within
from pcc.proof.rules_eta import AtProduct
from pcc.proof.rules_eta_compare import at_height, compare, comparison_height, reflexive, renamed, substituted, symmetric, transitive
from pcc.proof.rules_normal import Tower, ValidWithin
from pcc.proof.rules_terms import Prod, Rename, Subst, Term, ext, exts, rename, subst
from pcc.proof.rules_typing import Fills, Renames, Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def self_related(ctx: List[Term], a: Term, b: Term, f: Term, d: Typed[ctx, f, Prod(a, b)]) -> AtProduct[ctx, a, b, f, f]:
    return reflexive(f, d)


def reversed[ctx: List[Term], a: Term, b: Term, f: Term, g: Term](e: AtProduct[ctx, a, b, f, g]) -> AtProduct[ctx, a, b, g, f]:
    return symmetric(e)


def joined[ctx: List[Term], a: Term, b: Term, f: Term, h: Term](
    g: Term, one: AtProduct[ctx, a, b, f, g], two: AtProduct[ctx, a, b, g, h],
) -> AtProduct[ctx, a, b, f, h]:
    return transitive(g, one, two)


def lifted(
    ctx: List[Term], new: List[Term], r: Rename, ok: Renames(ctx, new, r), a: Term, b: Term, f: Term, g: Term, e: AtProduct[ctx, a, b, f, g],
) -> AtProduct[new, rename(r, a), rename(lambda x: ext(r, x), b), rename(r, f), rename(r, g)]:
    return renamed(ctx, new, r, ok, a, b, f, g, e)


def replaced(
    ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), a: Term, b: Term, f: Term, g: Term, e: AtProduct[ctx, a, b, f, g],
) -> AtProduct[new, subst(s, a), subst(lambda x: exts(s, x), b), subst(s, f), subst(s, g)]:
    return substituted(ctx, new, s, ok, a, b, f, g, e)


def decided[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    a: Term, b: Term, f: Term, g: Term, df: Typed[ctx, f, Prod(a, b)], dg: Typed[ctx, g, Prod(a, b)],
    one: Within(n, Prod(a, b), df), two: Within(n, Prod(a, b), dg),
) -> Dec[AtProduct[ctx, a, b, f, g]]:
    return compare(n, low, tower, ctx, valid, fine, a, b, f, g, df, dg, one, two)


def no_extra_universe[u: Level](
    ctx: List[Term], valid: Valid[ctx], a: Term, b: Term, f: Term, g: Term, df: Typed[ctx, f, Prod(a, b)], dg: Typed[ctx, g, Prod(a, b)],
    low: Fn[Nat, Term, Type[u]], tower: Tower[comparison_height(valid, a, b, df, dg), low],
) -> Dec[AtProduct[ctx, a, b, f, g]]:
    return at_height(ctx, valid, a, b, f, g, df, dg, low, tower)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def compare(pair, a, b, f, g):
    def derivation(t):
        found = rules_check.infer(FUEL, pair.model, t, pair.valid)
        assert isinstance(found, Just) and found.value.witness == P(a, b)
        return found.value.proof

    df, dg = derivation(f), derivation(g)
    n = rules_eta_compare.comparison_height(pair.valid, a, b, df, dg)
    answer = rules_eta_compare.at_height(pair.model, pair.valid, a, b, f, g, df, dg, None, tower_at(n))
    machine = pair.kernel.machine(pair.ctx)
    same = machine.conv(machine.evaluate(to_core(f), pair.ctx.env()), machine.evaluate(to_core(g), pair.ctx.env()), pair.ctx.size)
    assert same == isinstance(answer, Yes)
    return answer


def test_the_arguments_of_the_neutral_family_in_the_kernel_example():
    # In B, Q, f compare the two arguments of Q before forming the final application.
    pair = Pair(S(0), P(P(V(0), V(1)), S(0)), P(V(1), V(2)))
    f, g = V(0), expand(V(2), V(0))
    assert isinstance(compare(pair, V(2), V(3), f, g), Yes)


def test_dependent_codomain_and_instantiation():
    pair = Pair(P(S(0), P(V(0), V(1))))
    f, g = V(0), expand(S(0), V(0))
    answer = compare(pair, S(0), P(V(0), V(1)), f, g)
    assert isinstance(answer, Yes)
    instantiate(f, g, N(), answer.proof)


def test_a_constant_is_not_the_identity():
    answer = compare(Pair(), N(), N(), L(N(), Z()), L(N(), V(0)))
    assert isinstance(answer, No) and callable(answer.refutation)
