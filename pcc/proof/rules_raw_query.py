"""A single tower request for a raw term, including both normal forms.

The tower height depends only on syntax and the valid input context.
The answer retains principality so a refusal at a particular universe
excludes every derivation at that universe, including conversions.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Both, Dec, Inl, Inr, No, Pair, Yes
from pcc.proof.rules_check import Least, Universe, in_universe
from pcc.proof.rules_decide import (
    Declined, Has, HasNone, Untyped, decide, fits_decided, in_universes, not_sort, sort_form,
)
from pcc.proof.rules_consistent import height
from pcc.proof.rules_decide_total import bound, height_within, total, universes
from pcc.proof.rules_fits import larger, small_both, small_left, small_right, small_same, small_then
from pcc.proof.rules_normal import Halts, NfSort, Tower, first_part, halts_so_high, valid_height
from pcc.proof.rules_record import Terms
from pcc.proof.rules_reduction import Stay
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typing import Convert, OfSort, Typed, Valid
from pcc.proof.runtime import Data, Fn, Level, Nat, Type, impossible, suc


class Reply[ctx: Terms, t: Term](Data):
    pass


@dataclass(frozen=True)
class Inferred[ctx: Terms, t: Term](Reply[ctx, t]):
    principal: Term
    typed: Typed[ctx, t, principal]
    least: Least[ctx, t, principal]
    term: Halts[t]
    type_form: Halts[principal]


@dataclass(frozen=True)
class IllTyped[ctx: Terms, t: Term](Reply[ctx, t]):
    reject: Untyped[ctx, t]


def query[u: Level](
    ctx: Terms, v: Valid[ctx], t: Term, low: Fn[Nat, Term, Type[u]], tower: Tower[bound(v, t), low],
) -> Reply[ctx, t]:
    n = bound(v, t)
    match total(n, low, tower, ctx, t, v, small_same(n)), decide(in_universes(n, low, tower), ctx, t, v):
        case (facts, Has(a, d, least)):
            i = valid_height(v)
            j = universes(t)
            fine = small_then(i, larger(i, j), n, small_left(i, j), small_right(2, larger(i, j)))
            match halts_so_high(n, low, tower, ctx, t, a, v, d, small_both(
                i, height(a, d), n, fine, height_within(n, a, d, first_part(facts))
            )):
                case Both(ht, ha):
                    return Inferred(a, d, least, ht, ha)
        case (_, HasNone(none)):
            return IllTyped(none)
        case (bad, Declined(_)):
            return impossible(bad)


def universe(ctx: Terms, v: Valid[ctx], t: Term, r: Reply[ctx, t]) -> Dec[Universe[ctx, t]]:
    match r:
        case IllTyped(none):
            return No(lambda x: none(Sort(x.witness))(x.proof))
        case Inferred(a, d, least, _, Pair(k, Both(run, normal))):
            match sort_form(a, k, run, normal):
                case Inl(Pair(i, path)):
                    return Yes(Pair(i, in_universe(ctx, t, a, i, d, path)))
                case Inr(refute):
                    return No(lambda x: not_sort(ctx, t, a, v, d, least, refute, x.witness, x.proof))


def at_level(ctx: Terms, t: Term, i: Nat, r: Reply[ctx, t]) -> Dec[Typed[ctx, t, Sort(i)]]:
    match r:
        case IllTyped(none):
            return No(none(Sort(i)))
        case Inferred(a, d, least, _, ha):
            match fits_decided(a, Sort(i), ha, Pair(Sort(i), Both(Stay(), NfSort()))):
                case Yes(ok):
                    return Yes(Convert(a, suc(i), d, ok, OfSort()))
                case No(apart):
                    return No(lambda dt: apart(least(Sort(i))(dt)))
