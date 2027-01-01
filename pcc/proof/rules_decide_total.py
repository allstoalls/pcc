"""Deciding typing with a tower chosen from the input.

A derivation within the tower passes the height test of the normalizer.
Reducing the type of a type to a universe tells us that the next universe
is still in the tower. This is the extra room used when checking a domain.
"""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Inl, Inr, List, No, Or, Pair, Refl, Tt, Unit, Yes
from pcc.proof.rules_consistent import Less, Within, height
from pcc.proof.rules_decide import Norm, in_universes
from pcc.proof.rules_fits import Small, larger, small_both
from pcc.proof.rules_normal import Halts, Tower, ValidWithin, valid_height
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_terms import App, Num, Prod, Sort, Term, Zero, step_type
from pcc.proof.rules_total import SortWithin, pars_within
from pcc.proof.rules_typing import (
    Convert, Empty_, HasSort, More, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, Typed, Valid, typed_pars,
)
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type, impossible, suc
from pcc.proof.terminate import same_number


def sort_low[ctx: List[Term]](n: Nat, i: Nat, a: Term, d: Typed[ctx, Sort(i), a], ok: Within(n, a, d)) -> Less[suc(i), n]:
    """Even through conversion the derivation contains the axiom for this universe."""
    match d, ok:
        case (OfSort(), _):
            return ok
        case (Convert(old, _, d1, _, _), Both(one, _)):
            return sort_low(n, i, old, d1, one)


def reduces_to_sort[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    p: Term, i: Nat, r: Pars[p, Sort(i)], found: HasSort[ctx, p], ok: SortWithin(n, found),
) -> Less[suc(i), n]:
    match found:
        case Pair(k, d):
            return sort_low(n, i, Sort(k), typed_pars(ctx, p, Sort(k), valid, d, r), pars_within(
                n, low, tower, ctx, p, Sort(k), valid, fine, d, ok, r
            ))


def height_within[ctx: List[Term], t: Term](n: Nat, a: Term, d: Typed[ctx, t, a], ok: Within(n, a, d)) -> Small[height(a, d), n]:
    match d, ok:
        case (OfVar(_), _):
            return Refl()
        case (OfSort(), _):
            return ok
        case (OfProd(i, j, da, db, _), Both(less, Both(one, two))):
            return small_both(suc(j), larger(height(Sort(i), da), height(Sort(j), db)), n, less, small_both(
                height(Sort(i), da), height(Sort(j), db), n, height_within(n, Sort(i), da, one), height_within(n, Sort(j), db, two)
            ))
        case (OfLam(c, i, j, da, dc, db, _), Both(one, Both(two, three))):
            return small_both(
                height(Sort(i), da), larger(height(Sort(j), dc), height(c, db)), n, height_within(n, Sort(i), da, one),
                small_both(height(Sort(j), dc), height(c, db), n, height_within(n, Sort(j), dc, two), height_within(n, c, db, three)),
            )
        case (OfApp(b, c, df, dm, _), Both(one, two)):
            return small_both(height(Prod(b, c), df), height(b, dm), n, height_within(n, Prod(b, c), df, one), height_within(n, b, dm, two))
        case (Convert(old, i, d1, _, ds), Both(one, two)):
            return small_both(height(old, d1), height(Sort(i), ds), n, height_within(n, old, d1, one), height_within(n, Sort(i), ds, two))
        case (OfNum(), _):
            return ok
        case (OfZero(), _):
            return Refl()
        case (OfSucc(dm), _):
            return height_within(n, Num(), dm, ok)
        case (OfRec(i, p, dp, dz, ds, dm, _, _), Both(one, Both(two, Both(three, four)))):
            return small_both(
                height(Prod(Num(), Sort(i)), dp), larger(height(App(p, Zero()), dz), larger(height(step_type(p), ds), height(Num(), dm))),
                n, height_within(n, Prod(Num(), Sort(i)), dp, one), small_both(
                    height(App(p, Zero()), dz), larger(height(step_type(p), ds), height(Num(), dm)), n, height_within(n, App(p, Zero()), dz, two),
                    small_both(height(step_type(p), ds), height(Num(), dm), n, height_within(n, step_type(p), ds, three), height_within(n, Num(), dm, four)),
                ),
            )


def context_within[ctx: List[Term]](n: Nat, valid: Valid[ctx], fine: ValidWithin(n, valid)) -> Small[valid_height(valid), n]:
    match valid, fine:
        case (Empty_(), _):
            return Refl()
        case (More(i, outer, d), Both(one, two)):
            return small_both(height(Sort(i), d), valid_height(outer), n, height_within(n, Sort(i), d, one), context_within(n, outer, two))


def Answered[X: Type, t: Term, a: Term](answer: Or[And[Halts[t], Halts[a]], X]) -> Type:
    match answer:
        case Inl(_):
            return Unit
        case Inr(_):
            return Empty


def Reliable[X: Type](n: Nat, norm: Norm[X]) -> Type:
    return Pi[List[Term], lambda ctx: Pi[Term, lambda t: Pi[Term, lambda a: Pi[Valid[ctx], lambda valid: Pi[Typed[ctx, t, a], lambda d:
        Fn[ValidWithin(n, valid), Within(n, a, d), Answered(norm(ctx)(t)(a)(valid)(d))]
    ]]]]]


def normalizer_answers[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, a: Term, valid: Valid[ctx], d: Typed[ctx, t, a],
    fine: ValidWithin(n, valid), ok: Within(n, a, d),
) -> Answered(in_universes(n, low, tower)(ctx)(t)(a)(valid)(d)):
    match same_number(larger(larger(valid_height(valid), height(a, d)), n), n):
        case Yes(_):
            return Tt()
        case No(apart):
            bad = apart(small_both(valid_height(valid), height(a, d), n, context_within(n, valid, fine), height_within(n, a, d, ok)))
            return impossible(bad)


def reliable[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low]) -> Reliable(n, in_universes(n, low, tower)):
    return lambda ctx: lambda t: lambda a: lambda valid: lambda d: lambda fine: lambda ok: normalizer_answers(
        n, low, tower, ctx, t, a, valid, d, fine, ok
    )
